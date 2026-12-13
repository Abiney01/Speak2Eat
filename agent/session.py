"""Speak2EatAgent tool definitions and LiveKit AgentSession wiring."""

import inspect
import logging
import ssl
from collections.abc import AsyncIterable, Awaitable, Callable
from typing import Any

import httpx
import openai as openai_sdk
from livekit import rtc
from livekit.agents import (
    Agent,
    AgentSession,
    ChatContext,
    ModelSettings,
    TurnHandlingOptions,
    function_tool,
    tokenize,
    tts,
)
from livekit.plugins import openai, silero
from pydantic import ValidationError

from gate import (
    CheckoutState,
    ConfirmToken,
    render_cart_summary,
    summary_hash,
)
from guard import verify_spoken_reply
from limits import AgentLimitsConfig
from memory import StructuredMemory
from settings import get_agent_settings
from tools import FoodProvider, MockFoodProvider, ToolDispatcher

logger = logging.getLogger("speak2eat.agent")
_WORKER_SSL_CONTEXT = ssl.create_default_context()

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

    async def reset_after_order(self) -> None:
        """Clear checkout state, re-fetch and publish cart, and reset chat_ctx to system-only."""
        self._checkout_state.active_token = None
        self._checkout_state.awaiting_confirm = False
        self._checkout_state.last_heard_summary_hash = None
        await self._sync_cart_from_provider()
        chat_ctx = getattr(self, "chat_ctx", None)
        update_fn = getattr(self, "update_chat_ctx", None)
        if chat_ctx is not None and callable(update_fn):
            items = getattr(chat_ctx, "items", None)
            system_items = (
                [item for item in items if getattr(item, "role", None) == "system"]
                if isinstance(items, list)
                else []
            )
            maybe_coro = update_fn(ChatContext(system_items))
            if inspect.isawaitable(maybe_coro):
                await maybe_coro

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
    agent_cfg = get_agent_settings()
    api_key = agent_cfg.openai_api_key.get_secret_value()
    chat_model = agent_cfg.openai_chat_model
    stt_model = agent_cfg.openai_stt_model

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

    tts_base_url = agent_cfg.kokoro_base_url
    kokoro_tts = openai.TTS(
        model="kokoro",
        voice=agent_cfg.kokoro_voice,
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
