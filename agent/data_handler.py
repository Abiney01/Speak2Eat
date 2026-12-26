"""LiveKit data-channel packet validation and dispatch metadata parsing."""

import asyncio
import copy
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from backend_client import (
    ORDER_PERSIST_FAILED_SPEECH,
    _persist_placed_order,
    derive_post_order_favorites,
)
from gate import CheckoutState, find_cart_conflicts, render_cart_summary
from gate import place_order as gate_place_order
from publishing import (
    TOPIC_CANCEL,
    TOPIC_CHAT,
    TOPIC_CONFIRM,
    TOPIC_MODE,
    TOPIC_REMOVE_ITEM,
    TOPIC_REQUEST_CHECKOUT,
    TOPIC_SCENARIO,
    RoomDataPublisher,
    is_dev_build,
)
from tools import DisabledFoodProvider, FoodProvider, OrderingDisabledError

logger = logging.getLogger("speak2eat.agent")


@dataclass
class SessionPersistState:
    """Per-session order persistence deduplication state (outside gate.py)."""

    persisted_keys: set[str] = field(default_factory=set)
    memory_updated_keys: set[str] = field(default_factory=set)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    mood_tag: str | None = None
    checkout_only: bool = False
    placing_order: bool = False
    checkout_only_expired: bool = False


def _parse_dispatch_metadata(raw: str) -> tuple[str, str, str]:
    """Extract authenticated user_id, session_id, and room from job dispatch metadata."""
    if not raw:
        return "", "", ""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return "", "", ""
    if not isinstance(data, dict):
        return "", "", ""
    user_id = data.get("user_id")
    session_id = data.get("session_id")
    room = data.get("room")
    return (
        user_id if isinstance(user_id, str) else "",
        session_id if isinstance(session_id, str) else "",
        room if isinstance(room, str) else "",
    )


def should_accept_data_message(
    sender_identity: str | None,
    expected_user_id: str,
) -> bool:
    """Return True only when a data message comes from the authenticated user."""
    return bool(expected_user_id and sender_identity and sender_identity == expected_user_id)


async def handle_user_data_packet(
    packet: object,
    *,
    provider: FoodProvider,
    checkout_state: CheckoutState,
    publisher: RoomDataPublisher,
    persist_state: SessionPersistState | None = None,
    ordering_mode: str = "disabled",
    chat_controller: object | None = None,
    agent: object | None = None,
    speak_fn: Callable[[str], Any] | None = None,
    on_checkout_only_done: Callable[[], Any] | None = None,
) -> str | None:
    """Validate sender and process s2e.confirm / s2e.cancel / s2e.chat / s2e.mode / dev s2e.scenario data packets."""
    if persist_state is None:
        persist_state = SessionPersistState()
    participant = getattr(packet, "participant", None)
    sender_identity = getattr(participant, "identity", None)
    if not should_accept_data_message(sender_identity, checkout_state.user_id):
        logger.warning(
            "Ignored data message from unauthorized participant=%r",
            sender_identity,
        )
        return None

    topic = getattr(packet, "topic", "")
    if topic not in (
        TOPIC_CONFIRM,
        TOPIC_CANCEL,
        TOPIC_SCENARIO,
        TOPIC_REQUEST_CHECKOUT,
        TOPIC_REMOVE_ITEM,
        TOPIC_CHAT,
        TOPIC_MODE,
    ):
        return None
    if persist_state.checkout_only and topic not in (
        TOPIC_REQUEST_CHECKOUT,
        TOPIC_REMOVE_ITEM,
        TOPIC_CONFIRM,
        TOPIC_CANCEL,
    ):
        logger.info("Ignored topic=%s while in checkout_only mode", topic)
        return "rejected:checkout_only"

    raw_data = getattr(packet, "data", b"")
    try:
        decoded = raw_data.decode("utf-8") if isinstance(raw_data, (bytes, bytearray)) else str(raw_data)
        payload = json.loads(decoded)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None

    if topic == TOPIC_SCENARIO:
        if not is_dev_build():
            return None
        scenario = payload.get("scenario")
        if isinstance(scenario, str) and hasattr(provider, "set_scenario"):
            try:
                updated_scenario = provider.set_scenario(scenario)  # type: ignore[attr-defined]
            except ValueError:
                return None
            await publisher.publish_status(
                ordering_mode=ordering_mode,
                agent_state="listening",
                scenario=updated_scenario,
                force=True,
            )
            return f"scenario:{updated_scenario}"
        return None

    if topic == TOPIC_CONFIRM:
        if payload.get("type") != "confirm":
            return None
        token = payload.get("confirm_token")
        msg_session_id = payload.get("session_id")
        if not isinstance(token, str) or not token or (
            msg_session_id is not None and not isinstance(msg_session_id, str)
        ):
            await publisher.publish_order_result(
                status="rejected",
                message="Invalid, expired, or unauthorized confirmation.",
            )
            return "rejected"
        raw_idem = payload.get("idempotency_key")
        idem_key = (
            raw_idem
            if isinstance(raw_idem, str) and raw_idem.strip()
            else f"{checkout_state.session_id}:{token}"
        )
        persist_state.placing_order = True
        gate_result: Any = None
        try:
            taste_profile = None
            profile_loaded = True
            if agent is not None:
                refresh_fn = getattr(agent, "refresh_profile", None)
                if callable(refresh_fn):
                    try:
                        maybe_coro = refresh_fn()
                        if asyncio.iscoroutine(maybe_coro):
                            await maybe_coro
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("Profile refresh on confirm failed: %s", type(exc).__name__)
                dispatcher = getattr(agent, "_dispatcher", None)
                if dispatcher is not None:
                    taste_profile = getattr(dispatcher, "taste_profile", None)
                    profile_loaded = bool(getattr(dispatcher, "profile_loaded", True))
            gate_result = await gate_place_order(
                checkout_state,
                confirm_token=token,
                sender_identity=sender_identity,
                idempotency_key=idem_key,
                provider=provider,
                ordering_mode=ordering_mode,
                session_id=msg_session_id,
                taste_profile=taste_profile,
                profile_loaded=profile_loaded,
            )
            if gate_result.status == "cart_changed" and gate_result.updated_cart is not None:
                await publisher.publish_cart(
                    gate_result.updated_cart,
                    last_heard_summary_hash=checkout_state.last_heard_summary_hash,
                )
                if gate_result.new_confirm_token is not None:
                    await publisher.publish_checkout(
                        gate_result.new_confirm_token,
                        summary_text=render_cart_summary(gate_result.updated_cart),
                    )
                await publisher.publish_order_result(
                    status="cart_changed",
                    message=gate_result.message,
                )
                return "cart_changed"

            history_saved: bool | None = None
            persisted_order_ids: list[int] = []
            if (
                gate_result.status == "placed"
                and ordering_mode == "simulated"
                and not isinstance(provider, DisabledFoodProvider)
            ):
                verified_order_snapshot = (
                    copy.deepcopy(gate_result.placed_cart)
                    if gate_result.placed_cart is not None
                    else None
                )
                async with persist_state.lock:
                    if idem_key in persist_state.persisted_keys:
                        history_saved = True
                    else:
                        try:
                            history_saved = await _persist_placed_order(
                                user_id=checkout_state.user_id,
                                ordering_mode=ordering_mode,
                                idempotency_key=idem_key,
                                gate_result=gate_result,
                                placed_cart_snapshot=verified_order_snapshot,
                                mood_tag=persist_state.mood_tag,
                                out_order_id=persisted_order_ids,
                            )
                        except Exception as exc:  # noqa: BLE001
                            logger.warning(
                                "Order persist unexpected_error=%s order_ref=%s",
                                type(exc).__name__,
                                gate_result.order_ref,
                            )
                            history_saved = False
                        if history_saved:
                            persist_state.persisted_keys.add(idem_key)
                            if persisted_order_ids and idem_key not in persist_state.memory_updated_keys:
                                persist_state.memory_updated_keys.add(idem_key)
                                asyncio.create_task(
                                    derive_post_order_favorites(
                                        user_id=checkout_state.user_id,
                                        order_id=persisted_order_ids[0],
                                    )
                                )

            await publisher.publish_order_result(
                status=gate_result.status,
                message=gate_result.message,
                order_ref=gate_result.order_ref,
                history_saved=history_saved,
                conflicts=gate_result.conflicts or None,
            )
            if gate_result.status == "placed":
                try:
                    if agent is not None and hasattr(agent, "record_placed_order") and gate_result.placed_cart is not None:
                        agent.record_placed_order(  # type: ignore[attr-defined]
                            gate_result.placed_cart,
                            total_paise=gate_result.total_paise,
                            placed_at=gate_result.placed_at,
                            status="SIMULATED" if ordering_mode == "simulated" else "PLACED",
                        )
                    checkout_state.active_token = None
                    checkout_state.awaiting_confirm = False
                    checkout_state.last_heard_summary_hash = None
                    if chat_controller is not None and hasattr(chat_controller, "reset_after_order"):
                        await chat_controller.reset_after_order()  # type: ignore[attr-defined]
                    elif agent is not None and hasattr(agent, "reset_after_order"):
                        await agent.reset_after_order()  # type: ignore[attr-defined]
                    else:
                        fresh_cart = await provider.get_cart()
                        await publisher.publish_cart(
                            fresh_cart,
                            last_heard_summary_hash=checkout_state.last_heard_summary_hash,
                        )
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Post-order reset failed: %s", type(exc).__name__)
            if gate_result.status == "placed" and history_saved is False and speak_fn is not None and not persist_state.checkout_only:
                try:
                    speak_fn(ORDER_PERSIST_FAILED_SPEECH)
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "Order persist failure speech failed=%s order_ref=%s",
                        type(exc).__name__,
                        gate_result.order_ref,
                    )
            return gate_result.status
        finally:
            persist_state.placing_order = False
            should_close = persist_state.checkout_only and on_checkout_only_done is not None and (
                (gate_result is not None and gate_result.status == "placed")
                or persist_state.checkout_only_expired
            )
            if should_close and on_checkout_only_done is not None:
                try:
                    maybe_coro = on_checkout_only_done()
                    if asyncio.iscoroutine(maybe_coro):
                        await maybe_coro
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Checkout-only close callback failed: %s", type(exc).__name__)

    if topic == TOPIC_REMOVE_ITEM:
        if payload.get("type") != "remove_item":
            return None
        item_id = payload.get("item_id")
        if not isinstance(item_id, str) or not item_id.strip():
            return None
        try:
            updated_cart = await provider.remove_from_cart(item_id.strip())
        except OrderingDisabledError:
            return None
        checkout_state.invalidate_on_cart_change(updated_cart)
        if agent is not None and hasattr(agent, "set_fetched_cart"):
            agent.set_fetched_cart(updated_cart)  # type: ignore[attr-defined]
        await publisher.publish_cart(
            updated_cart,
            last_heard_summary_hash=checkout_state.last_heard_summary_hash,
        )
        return "item_removed"

    if topic == TOPIC_REQUEST_CHECKOUT:
        if payload.get("type") != "request_checkout":
            return None
        try:
            cart = await provider.get_cart()
        except OrderingDisabledError:
            return None
        if not cart.get("items"):
            return None
        if agent is not None:
            refresh_fn = getattr(agent, "refresh_profile", None)
            if callable(refresh_fn):
                try:
                    maybe_coro = refresh_fn()
                    if asyncio.iscoroutine(maybe_coro):
                        await maybe_coro
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Profile refresh on request_checkout failed: %s", type(exc).__name__)
            dispatcher = getattr(agent, "_dispatcher", None)
            if dispatcher is not None:
                taste_profile = getattr(dispatcher, "taste_profile", None)
                profile_loaded = bool(getattr(dispatcher, "profile_loaded", True))
                if taste_profile is not None or not profile_loaded:
                    cart, conflicts, conflict_msg = await find_cart_conflicts(
                        provider,
                        taste_profile,
                        profile_loaded=profile_loaded,
                    )
                    if conflict_msg is not None:
                        checkout_state.active_token = None
                        checkout_state.awaiting_confirm = False
                        await publisher.publish_cart(
                            cart,
                            last_heard_summary_hash=checkout_state.last_heard_summary_hash,
                        )
                        await publisher.publish_order_result(
                            status="rejected",
                            message=conflict_msg,
                            conflicts=conflicts or None,
                        )
                        return "rejected"
        checkout_state.issue_confirm_token(cart)
        await publisher.publish_cart(
            cart,
            last_heard_summary_hash=checkout_state.last_heard_summary_hash,
        )
        if checkout_state.active_token is not None:
            await publisher.publish_checkout(
                checkout_state.active_token,
                summary_text=render_cart_summary(cart),
            )
        return "checkout_requested"

    if topic == TOPIC_MODE:
        if chat_controller is not None and hasattr(chat_controller, "handle_mode"):
            return await chat_controller.handle_mode(payload)  # type: ignore[no-any-return]
        return None

    if topic == TOPIC_CHAT:
        if chat_controller is not None and hasattr(chat_controller, "handle_chat"):
            return await chat_controller.handle_chat(payload)  # type: ignore[no-any-return]
        return None

    # TOPIC_CANCEL
    if payload.get("type") != "cancel":
        return None
    msg_session_id = payload.get("session_id")
    if msg_session_id is not None and msg_session_id != checkout_state.session_id:
        return None

    checkout_state.active_token = None
    checkout_state.awaiting_confirm = False
    checkout_state.last_heard_summary_hash = None
    await publisher.publish_order_result(
        status="cancelled",
        message="Checkout cancelled.",
    )
    return "cancelled"
