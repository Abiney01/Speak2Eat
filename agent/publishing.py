"""LiveKit data-channel payload builders and publisher for s2e.cart and s2e.status."""

from __future__ import annotations

import json
import logging
import time
from typing import Any

from env import OrderingMode
from gate import ConfirmToken, summary_hash
from settings import get_agent_settings

try:
    from livekit.rtc.participant import PublishDataError as _PublishDataError
except ImportError:  # pragma: no cover
    _PublishDataError = None  # type: ignore[assignment]

_PUBLISH_ERROR_TYPES: tuple[type[BaseException], ...] = (
    (_PublishDataError, RuntimeError) if _PublishDataError is not None else (RuntimeError,)
)

logger = logging.getLogger("speak2eat.publishing")

TOPIC_CART = "s2e.cart"
TOPIC_STATUS = "s2e.status"
TOPIC_CHECKOUT = "s2e.checkout"
TOPIC_CONFIRM = "s2e.confirm"
TOPIC_CANCEL = "s2e.cancel"
TOPIC_ORDER_RESULT = "s2e.order_result"
TOPIC_SCENARIO = "s2e.scenario"
TOPIC_REQUEST_CHECKOUT = "s2e.request_checkout"
TOPIC_REMOVE_ITEM = "s2e.remove_item"
TOPIC_CHAT = "s2e.chat"
TOPIC_CHAT_REPLY = "s2e.chat_reply"
TOPIC_MODE = "s2e.mode"


def get_ordering_mode() -> OrderingMode:
    """Return the parsed ordering mode from agent settings."""
    return get_agent_settings().ordering_mode


def is_dev_build() -> bool:
    """Return True when running in the development profile."""
    return get_agent_settings().is_dev


def _to_paise(rupees: Any) -> int:
    """Convert an integer rupee amount to integer paise (never floats)."""
    if isinstance(rupees, bool) or not isinstance(rupees, int):
        raise TypeError("money amount must be an integer")
    return rupees * 100


def _extract_paise(mapping: dict[str, Any], paise_key: str, legacy_key: str) -> int:
    """Extract an integer paise field, falling back to legacy integer-rupee conversion."""
    if paise_key in mapping:
        val = mapping[paise_key]
        if isinstance(val, bool) or not isinstance(val, int):
            raise TypeError("money amount must be an integer")
        return val
    return _to_paise(mapping.get(legacy_key, 0))


def build_cart_payload(
    cart: dict[str, Any],
    *,
    version: int,
    last_heard_summary_hash: str | None,
) -> dict[str, Any]:
    """Build an s2e.cart payload strictly from the provider cart dict."""
    current_hash = summary_hash(cart)
    changed_since_heard = (
        last_heard_summary_hash is not None and current_hash != last_heard_summary_hash
    )
    items_out: list[dict[str, Any]] = []
    for item in cart.get("items", []):
        qty = item.get("quantity", item.get("qty", 1))
        if isinstance(qty, bool) or not isinstance(qty, int):
            raise TypeError("item quantity must be an integer")
        items_out.append(
            {
                "id": str(item.get("id", "")),
                "name": str(item.get("name", "")),
                "qty": qty,
                "price": _extract_paise(item, "price_paise", "price"),
            }
        )

    return {
        "version": int(version),
        "provider": str(cart.get("provider", "mock")),
        "items": items_out,
        "subtotal": _extract_paise(cart, "subtotal_paise", "subtotal"),
        "fees": _extract_paise(cart, "fees_paise", "fees"),
        "total": _extract_paise(cart, "total_paise", "total"),
        "summary_hash": current_hash,
        "changed_since_heard": changed_since_heard,
    }


def build_status_payload(
    *,
    ordering_mode: str,
    agent_state: str,
    scenario: str | None = None,
    message: str | None = None,
    checkout_only_expires_at: int | None = None,
) -> dict[str, Any]:
    """Build an s2e.status payload (includes scenario in dev builds only)."""
    payload: dict[str, Any] = {
        "ordering_mode": str(ordering_mode),
        "agent_state": str(agent_state),
    }
    if scenario is not None and is_dev_build():
        payload["scenario"] = str(scenario)
    if message is not None and message.strip():
        payload["message"] = message.strip()
    if checkout_only_expires_at is not None:
        payload["checkout_only_expires_at"] = int(checkout_only_expires_at)
    return payload


def build_checkout_payload(
    token_obj: ConfirmToken,
    *,
    summary_text: str,
    now_monotonic: float | None = None,
    now_epoch: float | None = None,
) -> dict[str, Any]:
    """Build an s2e.checkout payload from an issued ConfirmToken and deterministic summary."""
    mono = time.monotonic() if now_monotonic is None else now_monotonic
    epoch = time.time() if now_epoch is None else now_epoch
    remaining = max(0.0, token_obj.expires_at - mono)
    expires_at_ms = int((epoch + remaining) * 1000)
    return {
        "confirm_token": token_obj.token,
        "session_id": token_obj.session_id,
        "expires_at": expires_at_ms,
        "summary_hash": token_obj.cart_summary_hash,
        "summary_text": summary_text,
    }


def build_order_result_payload(
    *,
    status: str,
    message: str,
    order_ref: str | None = None,
    history_saved: bool | None = None,
    conflicts: list[dict[str, str]] | tuple[dict[str, str], ...] | None = None,
) -> dict[str, Any]:
    """Build an s2e.order_result payload."""
    payload: dict[str, Any] = {
        "status": status,
        "message": message,
        "order_ref": order_ref,
    }
    if history_saved is not None:
        payload["history_saved"] = history_saved
    if conflicts:
        payload["conflicts"] = [
            {
                "item_id": str(c.get("item_id", "")),
                "name": str(c.get("name", "")),
                "reason": str(c.get("reason", "")),
            }
            for c in conflicts
        ]
    return payload


def build_chat_reply_payload(
    *,
    session_id: str,
    in_reply_to: str,
    message_id: str,
    text: str,
    final: bool,
) -> dict[str, Any]:
    """Build an s2e.chat_reply payload."""
    return {
        "session_id": session_id,
        "in_reply_to": in_reply_to,
        "message_id": message_id,
        "text": text,
        "final": bool(final),
    }


class RoomDataPublisher:
    """Publishes reliable LiveKit data messages to the authenticated user participant only."""

    def __init__(self, room: Any, target_identity: str) -> None:
        self._room = room
        self._target_identity = target_identity
        self._cart_version = 0
        self._last_status: tuple[str, str, str | None] | None = None

    async def publish_cart(
        self,
        cart: dict[str, Any],
        *,
        last_heard_summary_hash: str | None,
    ) -> dict[str, Any] | None:
        """Increment version, build s2e.cart from provider cart, and publish reliably."""
        self._cart_version += 1
        payload = build_cart_payload(
            cart,
            version=self._cart_version,
            last_heard_summary_hash=last_heard_summary_hash,
        )
        sent = await self._publish(TOPIC_CART, payload)
        return payload if sent else None

    async def publish_status(
        self,
        *,
        ordering_mode: str,
        agent_state: str,
        scenario: str | None = None,
        message: str | None = None,
        checkout_only_expires_at: int | None = None,
        force: bool = False,
    ) -> dict[str, Any] | None:
        """Publish s2e.status on join or when (ordering_mode, agent_state, scenario) changes."""
        effective_scenario = str(scenario) if (scenario is not None and is_dev_build()) else None
        key = (str(ordering_mode), str(agent_state), effective_scenario)
        if not force and key == self._last_status:
            return None
        self._last_status = key
        payload = build_status_payload(
            ordering_mode=key[0],
            agent_state=key[1],
            scenario=key[2],
            message=message,
            checkout_only_expires_at=checkout_only_expires_at,
        )
        sent = await self._publish(TOPIC_STATUS, payload)
        return payload if sent else None

    async def publish_checkout(
        self,
        token_obj: ConfirmToken,
        *,
        summary_text: str,
    ) -> dict[str, Any] | None:
        """Publish s2e.checkout reliably to the authenticated user participant only."""
        payload = build_checkout_payload(token_obj, summary_text=summary_text)
        sent = await self._publish(TOPIC_CHECKOUT, payload)
        return payload if sent else None

    async def publish_order_result(
        self,
        *,
        status: str,
        message: str,
        order_ref: str | None = None,
        history_saved: bool | None = None,
        conflicts: list[dict[str, str]] | tuple[dict[str, str], ...] | None = None,
    ) -> dict[str, Any] | None:
        """Publish s2e.order_result reliably to the authenticated user participant only."""
        payload = build_order_result_payload(
            status=status,
            message=message,
            order_ref=order_ref,
            history_saved=history_saved,
            conflicts=conflicts,
        )
        sent = await self._publish(TOPIC_ORDER_RESULT, payload)
        return payload if sent else None

    async def publish_chat_reply(
        self,
        *,
        session_id: str,
        in_reply_to: str,
        text: str,
        final: bool = True,
        message_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Publish s2e.chat_reply reliably to the authenticated user participant only."""
        import uuid

        reply_id = message_id or str(uuid.uuid4())
        payload = build_chat_reply_payload(
            session_id=session_id,
            in_reply_to=in_reply_to,
            message_id=reply_id,
            text=text,
            final=final,
        )
        sent = await self._publish(TOPIC_CHAT_REPLY, payload)
        return payload if sent else None

    async def _publish(self, topic: str, payload: dict[str, Any]) -> bool:
        if not self._target_identity:
            logger.warning("Skipping %s publish: missing target user identity", topic)
            return False
        is_connected = getattr(self._room, "isconnected", None)
        if callable(is_connected) and not is_connected():
            logger.info("Skipping %s publish: room is disconnected", topic)
            return False
        local_participant = getattr(self._room, "local_participant", None)
        if local_participant is None:
            return False
        encoded = json.dumps(payload, separators=(",", ":"))
        try:
            await local_participant.publish_data(
                encoded,
                reliable=True,
                destination_identities=[self._target_identity],
                topic=topic,
            )
        except _PUBLISH_ERROR_TYPES as exc:
            msg = str(exc).lower()
            if "closed" in msg or "disconnect" in msg:
                logger.info("Skipping %s publish: room closed (%s)", topic, type(exc).__name__)
                return False
            if _PublishDataError is not None and isinstance(exc, _PublishDataError):
                logger.warning("Failed to publish %s: %s", topic, exc)
                return False
            raise
        return True
