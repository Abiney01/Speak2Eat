"""Voice agent session wiring and LiveKit worker entrypoint."""

import asyncio
import inspect
import json
import logging
import os
import ssl
from collections.abc import AsyncIterable, Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx
import openai as openai_sdk
from dotenv import load_dotenv
from pydantic import ValidationError
from livekit import rtc
from livekit.agents import (
    Agent,
    AgentSession,
    JobContext,
    ModelSettings,
    TurnHandlingOptions,
    WorkerOptions,
    cli,
    function_tool,
    metrics,
    tokenize,
    tts,
)
from livekit.plugins import openai, silero

from gate import (
    CheckoutState,
    ConfirmToken,
    place_order as gate_place_order,
    render_cart_summary,
    summary_hash,
)
from guard import verify_spoken_reply
from latency import TurnLatencyTracker, configure_logging
from limits import (
    AgentLimitsConfig,
    SessionLimitsController,
    monitor_session_timeouts,
)
from memory import StructuredMemory, format_memory_for_prompt
from prompts import SYSTEM_PROMPT, build_prompt
from publishing import (
    TOPIC_CANCEL,
    TOPIC_CONFIRM,
    TOPIC_REQUEST_CHECKOUT,
    TOPIC_SCENARIO,
    RoomDataPublisher,
    get_ordering_mode,
    is_dev_build,
)
from tools import FoodProvider, MockFoodProvider, ToolDispatcher, get_provider

logger = logging.getLogger("speak2eat.agent")
AGENT_NAME = "speak2eat-agent"
_WORKER_SSL_CONTEXT = ssl.create_default_context()

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
configure_logging()

INITIAL_DISH_KEYWORDS = [
    "paneer",
    "parotta",
    "biryani",
    "dosa",
    "tikka",
    "masala",
    "thali",
    "idli",
    "vada",
    "naan",
    "tandoori",
    "korma",
]


class Speak2EatAgent(Agent):
    """Voice agent with a fetched-cart reply verification hook."""

    def __init__(
        self,
        *,
        instructions: str,
        cart: dict[str, Any] | None = None,
        provider: FoodProvider | None = None,
        checkout_state: CheckoutState | None = None,
        on_cart_changed: Callable[[dict[str, Any], str], Awaitable[None] | None] | None = None,
        on_checkout_requested: Callable[[ConfirmToken, str], Awaitable[None] | None] | None = None,
    ) -> None:
        super().__init__(instructions=instructions)
        self._provider: FoodProvider = provider or MockFoodProvider()
        self._checkout_state = checkout_state or CheckoutState(user_id="", session_id="")
        self._dispatcher = ToolDispatcher(self._provider, self._checkout_state)
        self._on_cart_changed = on_cart_changed
        self._on_checkout_requested = on_checkout_requested
        self._fetched_cart: dict[str, Any] = (
            cart
            if cart is not None
            else {
                "provider": getattr(self._provider, "provider_name", "mock"),
                "items": [],
                "subtotal_paise": 0,
                "fees_paise": 0,
                "total_paise": 0,
            }
        )
        self._latest_summary_hash: str = summary_hash(self._fetched_cart)

    def reset_turn(self) -> None:
        """Reset per-turn tool call cap."""
        self._dispatcher.reset_turn()

    def set_fetched_cart(self, cart: dict[str, Any]) -> None:
        """Update the latest fetched cart used to verify spoken replies."""
        self._fetched_cart = cart
        self._latest_summary_hash = summary_hash(cart)

    async def _sync_cart_from_provider(self, *, mark_heard: bool = False) -> None:
        """Re-read the cart from the provider, compute summary_hash, and notify."""
        fresh_cart = await self._provider.get_cart()
        self.set_fetched_cart(fresh_cart)
        if mark_heard:
            self._checkout_state.last_heard_summary_hash = self._latest_summary_hash
        if self._on_cart_changed is not None:
            try:
                maybe_coro = self._on_cart_changed(fresh_cart, self._latest_summary_hash)
                if inspect.isawaitable(maybe_coro):
                    await maybe_coro
            except Exception as exc:  # noqa: BLE001
                logger.warning("Cart change callback failed: %s", type(exc).__name__)

    async def _call_tool(
        self,
        tool_name: str,
        raw_args: dict[str, Any] | None = None,
        *,
        cart_mutated: bool = False,
        mark_heard: bool = False,
        publish_checkout: bool = False,
    ) -> str:
        try:
            result = await self._dispatcher.call(tool_name, raw_args)
        except ValidationError as exc:
            errors = exc.errors(include_url=False)
            if errors:
                first = errors[0]
                loc = ".".join(str(p) for p in first.get("loc", ()))
                msg = str(first.get("msg", "invalid input")).removeprefix("Value error, ").strip()
                detail = f"{loc}: {msg}" if loc else msg
                return f"Tool error: {detail}"
            return "Tool error: invalid arguments"
        except (TypeError, ValueError, KeyError) as exc:
            first_line = str(exc).splitlines()[0].strip() if str(exc) else type(exc).__name__
            return f"Tool error: {first_line}"
        if cart_mutated or mark_heard:
            await self._sync_cart_from_provider(mark_heard=mark_heard)
        if publish_checkout and self._on_checkout_requested is not None:
            token_obj = self._checkout_state.active_token
            if token_obj is not None:
                summary_text = render_cart_summary(self._fetched_cart)
                try:
                    maybe_coro = self._on_checkout_requested(token_obj, summary_text)
                    if inspect.isawaitable(maybe_coro):
                        await maybe_coro
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Checkout callback failed: %s", type(exc).__name__)
        return result

    @function_tool
    async def search_restaurants(self, query: str, cuisine: str | None = None) -> str:
        """Search restaurants by name, dish, or optional cuisine."""
        return await self._call_tool("search_restaurants", {"query": query, "cuisine": cuisine})

    @function_tool
    async def get_menu(self, restaurant_id: str) -> str:
        """Get menu items for a restaurant. For restaurant_id, use the id from the tool results, never the name."""
        return await self._call_tool("get_menu", {"restaurant_id": restaurant_id})

    @function_tool
    async def add_to_cart(self, item_id: str, quantity: int | None = 1) -> str:
        """Add an item to the cart (defaults quantity to 1). For item_id, use the id from the tool results, never the name."""
        return await self._call_tool(
            "add_to_cart", {"item_id": item_id, "quantity": quantity}, cart_mutated=True
        )

    @function_tool
    async def remove_from_cart(self, item_id: str) -> str:
        """Remove an item from the cart. For item_id, use the id from the tool results, never the name."""
        return await self._call_tool("remove_from_cart", {"item_id": item_id}, cart_mutated=True)

    @function_tool
    async def set_cart_item_quantity(self, item_id: str, quantity: int | None = 1) -> str:
        """Set the exact quantity of an item in the cart. For item_id, use the id from the tool results, never the name."""
        return await self._call_tool(
            "set_cart_item_quantity", {"item_id": item_id, "quantity": quantity}, cart_mutated=True
        )

    @function_tool
    async def get_cart(self) -> str:
        """Get the current cart contents and total."""
        return await self._call_tool("get_cart", {}, mark_heard=True)

    @function_tool
    async def request_checkout(self) -> str:
        """Prepare checkout summary and ask the user to tap Confirm in the app."""
        return await self._call_tool(
            "request_checkout", {}, mark_heard=True, publish_checkout=True
        )

    @function_tool
    async def save_preferences(
        self,
        cuisines: list[str] | None = None,
        spice_level: str | None = None,
        diet: str | None = None,
        budget: int | None = None,
        dislikes: list[str] | None = None,
    ) -> str:
        """Save the user's food likes, dislikes, cuisines, spice level, diet, or budget."""
        user_id = self._checkout_state.user_id
        if not user_id.isdigit():
            return "Preferences noted for this session."
        try:
            validated = StructuredMemory.model_validate(
                {
                    "cuisines": [c.lower().strip() for c in cuisines] if cuisines is not None else [],
                    "spice_level": spice_level.lower().strip() if isinstance(spice_level, str) else None,
                    "diet": diet.lower().strip() if isinstance(diet, str) else None,
                    "dislikes": [d.lower().strip() for d in dislikes] if dislikes is not None else [],
                }
            )
        except Exception as exc:  # noqa: BLE001
            return f"Could not validate preferences: {exc}"

        payload: dict[str, Any] = {}
        if cuisines is not None:
            payload["cuisines"] = validated.cuisines
        if spice_level is not None:
            payload["spice_level"] = validated.spice_level
        if diet is not None:
            payload["diet"] = validated.diet
        if budget is not None:
            payload["budget"] = max(0, int(budget))
        if dislikes is not None:
            payload["dislikes"] = validated.dislikes
        if not payload:
            return "No preference changes to save."

        limits_cfg = AgentLimitsConfig.from_env()
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.put(
                    f"{limits_cfg.backend_url}/api/internal/preferences/{int(user_id)}",
                    json=payload,
                    headers={"X-Agent-Secret": limits_cfg.agent_secret},
                )
                if resp.status_code >= 400:
                    logger.warning("Failed to save preferences status=%d", resp.status_code)
                    return "Preferences could not be saved right now."
        except Exception as exc:  # noqa: BLE001
            logger.warning("Preference save request failed: %s", type(exc).__name__)
            return "Preferences could not be saved right now."
        return "Saved your food preferences."

    def verify_reply(self, reply_text: str) -> str:
        """Verify reply text against the latest fetched cart."""
        return verify_spoken_reply(reply_text, self._fetched_cart)

    async def tts_node(
        self, text: AsyncIterable[str], model_settings: ModelSettings
    ) -> AsyncIterable[rtc.AudioFrame]:
        """Buffer short reply text, verify against fetched cart, then synthesize."""
        chunks = [chunk async for chunk in text]
        full_text = "".join(chunks)
        verified = self.verify_reply(full_text) if full_text.strip() else full_text

        async def _verified_stream() -> AsyncIterable[str]:
            if verified:
                yield verified

        async for frame in Agent.default.tts_node(self, _verified_stream(), model_settings):
            yield frame


def create_session(limits_config: AgentLimitsConfig | None = None) -> AgentSession:
    """Create and configure the LiveKit AgentSession."""
    cfg = limits_config or AgentLimitsConfig.from_env()
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    chat_model = os.getenv("OPENAI_CHAT_MODEL", "").strip()
    stt_model = os.getenv("OPENAI_STT_MODEL", "gpt-transcribe").strip()

    stt = (
        openai.STT(
            model=stt_model,
            language="en",
            keywords=INITIAL_DISH_KEYWORDS,
        )
        if api_key
        else None
    )
    llm = (
        openai.LLM(
            model=chat_model,
            max_retries=0,
            max_completion_tokens=cfg.llm_max_output_tokens,
        )
        if (api_key and chat_model)
        else None
    )

    tts_base_url = os.getenv("KOKORO_BASE_URL", "http://localhost:8880/v1")
    kokoro_tts = openai.TTS(
        model="kokoro",
        voice=os.getenv("KOKORO_VOICE", "af_alloy"),
        api_key="not-needed",
        base_url=tts_base_url,
        client=openai_sdk.AsyncClient(
            api_key="not-needed",
            base_url=tts_base_url,
            http_client=httpx.AsyncClient(verify=_WORKER_SSL_CONTEXT),
        ),
        response_format="wav",
    )

    return AgentSession(
        vad=silero.VAD.load(),
        stt=stt,
        llm=llm,
        tts=tts.StreamAdapter(
            tts=kokoro_tts,
            sentence_tokenizer=tokenize.basic.SentenceTokenizer(),
        ),
        turn_handling=TurnHandlingOptions(
            interruption={
                "enabled": True,
                "mode": "vad",
                "min_duration": 0.4,
                "min_words": 0,
                "resume_false_interruption": True,
                "false_interruption_timeout": 1.5,
            },
        ),
        aec_warmup_duration=0.5,
    )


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


async def _persist_placed_order(
    *,
    user_id: str,
    ordering_mode: str,
    idempotency_key: str,
    gate_result: Any,
) -> None:
    """Persist a placed/simulated order to POST /api/internal/orders (never logs secrets)."""
    if not user_id.isdigit():
        return
    cart = gate_result.placed_cart or {}
    items = [
        {
            "name": str(item.get("name", "")),
            "quantity": int(item.get("quantity", item.get("qty", 1))),
            "price_paise": int(item.get("price_paise", 0)),
        }
        for item in cart.get("items", [])
    ]
    if not items or not gate_result.order_ref or gate_result.total_paise is None:
        return
    limits_cfg = AgentLimitsConfig.from_env()
    payload = {
        "user_id": int(user_id),
        "provider": "SWIGGY",
        "provider_order_ref": gate_result.order_ref,
        "idempotency_key": idempotency_key,
        "status": "SIMULATED" if ordering_mode == "simulated" else "PLACED",
        "total_paise": int(gate_result.total_paise),
        "fees_paise": int(cart.get("fees_paise", 0)),
        "placed_at": gate_result.placed_at,
        "items": items,
    }
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(
                f"{limits_cfg.backend_url}/api/internal/orders",
                json=payload,
                headers={"X-Agent-Secret": limits_cfg.agent_secret},
            )
            if resp.status_code >= 400:
                logger.warning("Failed to persist order status=%d", resp.status_code)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Order persistence request failed: %s", type(exc).__name__)


async def handle_user_data_packet(
    packet: object,
    *,
    provider: FoodProvider,
    checkout_state: CheckoutState,
    publisher: RoomDataPublisher,
    ordering_mode: str = "disabled",
) -> str | None:
    """Validate sender and process s2e.confirm / s2e.cancel / dev s2e.scenario data packets."""
    participant = getattr(packet, "participant", None)
    sender_identity = getattr(participant, "identity", None)
    if not should_accept_data_message(sender_identity, checkout_state.user_id):
        logger.warning(
            "Ignored data message from unauthorized participant=%r",
            sender_identity,
        )
        return None

    topic = getattr(packet, "topic", "")
    if topic not in (TOPIC_CONFIRM, TOPIC_CANCEL, TOPIC_SCENARIO, TOPIC_REQUEST_CHECKOUT):
        return None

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
        gate_result = await gate_place_order(
            checkout_state,
            confirm_token=token,
            sender_identity=sender_identity,
            idempotency_key=idem_key,
            provider=provider,
            ordering_mode=ordering_mode,
            session_id=msg_session_id,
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

        if gate_result.status == "placed":
            await _persist_placed_order(
                user_id=checkout_state.user_id,
                ordering_mode=ordering_mode,
                idempotency_key=idem_key,
                gate_result=gate_result,
            )

        await publisher.publish_order_result(
            status=gate_result.status,
            message=gate_result.message,
            order_ref=gate_result.order_ref,
        )
        return gate_result.status

    if topic == TOPIC_REQUEST_CHECKOUT:
        if payload.get("type") != "request_checkout":
            return None
        cart = await provider.get_cart()
        if not cart.get("items"):
            return None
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


async def _load_user_preferences_context(
    user_id: str,
    limits_config: AgentLimitsConfig,
) -> str | None:
    """Fetch saved user preferences from the backend and format safely for the prompt."""
    if not user_id.isdigit():
        return None
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(
                f"{limits_config.backend_url}/api/internal/preferences/{int(user_id)}",
                headers={"X-Agent-Secret": limits_config.agent_secret},
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(data, dict):
        return None
    try:
        mem = StructuredMemory.model_validate(
            {
                "cuisines": data.get("cuisines") or [],
                "spice_level": data.get("spice_level"),
                "diet": data.get("diet"),
                "dislikes": data.get("dislikes") or [],
            }
        )
    except Exception:  # noqa: BLE001
        return None
    formatted = format_memory_for_prompt(mem)
    return formatted or None


async def entrypoint(ctx: JobContext) -> None:
    """Join a LiveKit room, speak a short greeting via Kokoro, and enforce session limits."""
    await ctx.connect()
    expected_user_id, session_id, room_name = _parse_dispatch_metadata(ctx.job.metadata)
    room_name = room_name or getattr(ctx.room, "name", "") or ""
    checkout_state = CheckoutState(user_id=expected_user_id, session_id=session_id)
    ordering_mode = get_ordering_mode()
    provider = get_provider("SWIGGY", ordering_mode, None)
    publisher = RoomDataPublisher(ctx.room, expected_user_id)

    async def _publish_cart(cart: dict[str, Any], _cart_hash: str) -> None:
        await publisher.publish_cart(
            cart,
            last_heard_summary_hash=checkout_state.last_heard_summary_hash,
        )

    async def _publish_checkout(token_obj: ConfirmToken, summary_text: str) -> None:
        await publisher.publish_checkout(token_obj, summary_text=summary_text)

    limits_config = AgentLimitsConfig.from_env()
    pref_context = await _load_user_preferences_context(expected_user_id, limits_config)
    instructions = build_prompt(pref_context, ordering_mode=ordering_mode)

    agent = Speak2EatAgent(
        instructions=instructions,
        provider=provider,
        checkout_state=checkout_state,
        on_cart_changed=_publish_cart,
        on_checkout_requested=_publish_checkout,
    )
    await publisher.publish_status(
        ordering_mode=ordering_mode,
        agent_state="initializing",
        scenario=getattr(provider, "scenario", None),
        force=True,
    )
    limits = SessionLimitsController(
        limits_config,
        user_id=expected_user_id,
        session_id=session_id,
        room=room_name,
    )

    def _on_data_received(packet: object) -> None:
        asyncio.create_task(
            handle_user_data_packet(
                packet,
                provider=provider,
                checkout_state=checkout_state,
                publisher=publisher,
                ordering_mode=ordering_mode,
            )
        )

    ctx.room.on("data_received", _on_data_received)

    session = create_session(limits_config)

    async def _end_with_line(closing_line: str) -> None:
        if limits.ended:
            return
        limits.ended = True
        try:
            await session.say(closing_line, allow_interruptions=False)
        except (RuntimeError, OSError) as exc:
            logger.warning("Failed to speak closing line: %s", type(exc).__name__)
        await limits.release_slot()
        await ctx.room.disconnect()

    def _on_user_input(event: object) -> None:
        if getattr(event, "is_final", False) and not limits.ended:
            agent.reset_turn()
            closing = limits.record_turn()
            if closing is not None:
                asyncio.create_task(_end_with_line(closing))

    def _on_metrics(event: object) -> None:
        metric = getattr(event, "metrics", event)
        if isinstance(metric, metrics.LLMMetrics) and not metric.cancelled:
            tokens = int(getattr(metric, "total_tokens", 0) or 0)
            closing = limits.record_llm_tokens(tokens)
            if closing is not None:
                asyncio.create_task(_end_with_line(closing))
            elif tokens > 0:
                async def _check_daily() -> None:
                    daily_closing = await limits.report_daily_tokens(tokens)
                    if daily_closing is not None:
                        await _end_with_line(daily_closing)
                asyncio.create_task(_check_daily())

    def _on_agent_state_changed(event: object) -> None:
        new_state = getattr(event, "new_state", None)
        if isinstance(new_state, str) and new_state and not limits.ended:
            asyncio.create_task(
                publisher.publish_status(
                    ordering_mode=ordering_mode,
                    agent_state=new_state,
                    scenario=getattr(provider, "scenario", None),
                )
            )

    def _on_disconnected(*_args: object) -> None:
        if not limits.ended:
            limits.ended = True
            asyncio.create_task(limits.release_slot())

    session.on("user_input_transcribed", _on_user_input)
    session.on("metrics_collected", _on_metrics)
    session.on("agent_state_changed", _on_agent_state_changed)
    ctx.room.on("disconnected", _on_disconnected)
    ctx.room.on("participant_disconnected", _on_disconnected)

    latency_tracker = TurnLatencyTracker(session)
    latency_tracker.attach()
    timeout_task = asyncio.create_task(monitor_session_timeouts(limits, _end_with_line))
    try:
        await session.start(
            agent=agent,
            room=ctx.room,
        )
        await session.say(
            "Hi! What would you like to eat today?",
            allow_interruptions=True,
        )
    finally:
        timeout_task.cancel()
        await latency_tracker.aclose()
        if not limits.ended:
            limits.ended = True
            await limits.release_slot()
        await limits.aclose()


if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint, agent_name=AGENT_NAME))
