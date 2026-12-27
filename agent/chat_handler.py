"""LiveKit s2e.chat and s2e.mode handlers for text-only chat ordering."""

from __future__ import annotations

import inspect
import logging
import re
import time
import uuid
from collections import deque
from typing import Any, Literal

from gate import CheckoutState
from guard import check_domain_guard, looks_like_deferred_action
from limits import SessionLimitsController
from publishing import RoomDataPublisher
from settings import get_agent_settings
from untrusted import _strip_control_and_invisible

logger = logging.getLogger("speak2eat.chat")

MAX_CHAT_TEXT_LENGTH = 500
_SEEN_IDS_MAX = 512

CHAT_WAIT_REPLY = "Please wait a moment."
CHAT_CHECKOUT_REPLY = "Your order summary is ready. Review it and tap Confirm order."
CHAT_INVALID_SESSION_REPLY = "Invalid session."
CHAT_INVALID_TEXT_REPLY = "Message must be between 1 and 500 characters."
CHAT_ERROR_REPLY = "I could not process that right now. Please try again."
CHAT_PROFILE_UNAVAILABLE_REPLY = (
    "I couldn't load your saved dietary preferences and allergies right now (profile lookup failed), "
    "so I won't recommend or add dishes yet. Would you like me to try again?"
)
CHAT_STALLED_RETRY_REPLY = (
    "I couldn't finish checking that right now. Would you like me to try again?"
)


def _has_tool_call(chat_items: list[Any]) -> bool:
    """Return True if chat_items contains any tool call or tool output from this turn."""
    for item in chat_items:
        item_type = str(getattr(item, "type", "") or "").lower()
        role = str(getattr(item, "role", "") or "").lower()
        if item_type in {"function_call", "function_call_output"} or role == "tool":
            return True
    return False


def clean_chat_text(raw: Any) -> str | None:
    """Strip control/invisible characters, trim, and enforce 1..500 length."""
    if not isinstance(raw, str):
        return None
    cleaned = _strip_control_and_invisible(raw)
    if not cleaned or len(cleaned) > MAX_CHAT_TEXT_LENGTH:
        return None
    return cleaned


_TOOL_PRICE_RE = re.compile(
    r"(?:price=|total_rupees=|total=|total\s+rupees\s+|rs\.?\s*|rupees\s+|inr\s*|₹\s*)(\d+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)


def _extract_assistant_text(chat_items: list[Any]) -> str:
    """Extract the last non-empty assistant message text from SpeechHandle.chat_items."""
    for item in reversed(chat_items):
        if getattr(item, "role", None) == "assistant":
            text_content = getattr(item, "text_content", None)
            if isinstance(text_content, str) and text_content.strip():
                return text_content
            content = getattr(item, "content", None)
            if isinstance(content, list):
                parts = [c for c in content if isinstance(c, str)]
                joined = "".join(parts)
                if joined.strip():
                    return joined
            if isinstance(content, str) and content.strip():
                return content
    return ""


def _extract_tool_prices(chat_items: list[Any]) -> frozenset[float]:
    """Extract numeric price values explicitly returned in tool outputs this turn."""
    prices: set[float] = set()
    for item in chat_items:
        item_type = str(getattr(item, "type", "") or "").lower()
        role = str(getattr(item, "role", "") or "").lower()
        output = getattr(item, "output", None)
        if isinstance(output, str) and (item_type == "function_call_output" or role == "tool" or not role):
            for match in _TOOL_PRICE_RE.finditer(output):
                try:
                    prices.add(float(match.group(1)))
                except ValueError:
                    continue
    return frozenset(prices)


class ChatSessionController:
    """Coordinates s2e.mode switching and text-only s2e.chat turns."""

    def __init__(
        self,
        *,
        session: Any,
        agent: Any,
        checkout_state: CheckoutState,
        publisher: RoomDataPublisher,
        limits: SessionLimitsController,
    ) -> None:
        self._session = session
        self._agent = agent
        self._checkout_state = checkout_state
        self._publisher = publisher
        self._limits = limits

        # Fail closed to chat mode (no TTS cost, no mic input) until s2e.mode arrives.
        self.mode: Literal["chat", "voice"] = "chat"
        self.checkout_only = False
        self._in_flight = False
        self._generation_epoch = 0
        self._seen_order: deque[str] = deque()
        self._seen_ids: set[str] = set()

    async def reset_after_order(self) -> None:
        """Drop any in-flight turn and reset agent context after a placed order."""
        self._generation_epoch += 1
        self._in_flight = False
        reset_fn = getattr(self._agent, "reset_after_order", None)
        if callable(reset_fn):
            maybe_coro = reset_fn()
            if hasattr(maybe_coro, "__await__"):
                await maybe_coro

    def apply_mode_to_session(self) -> None:
        """Enable or disable LiveKit audio input/output and transcription for the current mode."""
        is_voice = self.mode == "voice"
        output_io = getattr(self._session, "output", None)
        if output_io is not None:
            if hasattr(output_io, "set_audio_enabled"):
                output_io.set_audio_enabled(is_voice)
            if hasattr(output_io, "set_transcription_enabled"):
                output_io.set_transcription_enabled(is_voice)
        input_io = getattr(self._session, "input", None)
        if input_io is not None and hasattr(input_io, "set_audio_enabled"):
            input_io.set_audio_enabled(is_voice)

    def _record_seen_id(self, message_id: str) -> None:
        if message_id in self._seen_ids:
            return
        if len(self._seen_order) >= _SEEN_IDS_MAX:
            oldest = self._seen_order.popleft()
            self._seen_ids.discard(oldest)
        self._seen_order.append(message_id)
        self._seen_ids.add(message_id)

    async def _replace_unverified_in_chat_ctx(self, raw_reply: str, verified_reply: str) -> None:
        """Replace an unverified assistant message in agent.chat_ctx so the LLM never sees it."""
        chat_ctx = getattr(self._agent, "chat_ctx", None)
        update_fn = getattr(self._agent, "update_chat_ctx", None)
        if chat_ctx is None or not callable(update_fn):
            return
        items = getattr(chat_ctx, "items", None)
        if not isinstance(items, list):
            return
        copy_fn = getattr(chat_ctx, "copy", None)
        target_ctx = copy_fn() if callable(copy_fn) else chat_ctx
        target_items = getattr(target_ctx, "items", items)
        replaced = False
        for item in reversed(target_items):
            if getattr(item, "role", None) == "assistant":
                content = getattr(item, "content", None)
                if isinstance(content, list):
                    item.content = [verified_reply]
                    replaced = True
                    break
                if isinstance(content, str) and content == raw_reply:
                    item.content = verified_reply
                    replaced = True
                    break
        if replaced:
            try:
                maybe_coro = update_fn(target_ctx)
                if inspect.isawaitable(maybe_coro):
                    await maybe_coro
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to update chat_ctx after verify_reply: %s", type(exc).__name__)

    async def handle_mode(self, payload: dict[str, Any]) -> str | None:
        """Handle s2e.mode {type:'mode', session_id, mode:'voice'|'chat'}."""
        if payload.get("type") != "mode":
            return None
        if self.checkout_only:
            return "rejected:checkout_only"
        msg_session_id = payload.get("session_id")
        if not isinstance(msg_session_id, str) or msg_session_id != self._checkout_state.session_id:
            return None
        new_mode = payload.get("mode")
        if new_mode not in ("voice", "chat"):
            return None

        # Bump epoch so any in-flight chat reply drops pending partial output.
        self._generation_epoch += 1
        self._in_flight = False
        interrupt_fn = getattr(self._session, "interrupt", None)
        if callable(interrupt_fn):
            try:
                interrupt_fn()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Session interrupt on mode change failed: %s", type(exc).__name__)

        self.mode = new_mode
        if hasattr(self._agent, "set_active_mode"):
            self._agent.set_active_mode(new_mode)
        self.apply_mode_to_session()
        logger.info("Session mode switched to %s session_id=%s", new_mode, self._checkout_state.session_id)
        return f"mode:{new_mode}"

    async def handle_chat(self, payload: dict[str, Any]) -> str | None:
        """Handle s2e.chat {type:'chat', session_id, message_id, text}."""
        if payload.get("type") != "chat":
            return None
        if self.checkout_only:
            return "rejected:checkout_only"

        message_id = payload.get("message_id")
        if not isinstance(message_id, str) or not message_id.strip():
            return None
        message_id = message_id.strip()

        msg_session_id = payload.get("session_id")
        if not isinstance(msg_session_id, str) or msg_session_id != self._checkout_state.session_id:
            await self._publisher.publish_chat_reply(
                session_id=self._checkout_state.session_id,
                in_reply_to=message_id,
                text=CHAT_INVALID_SESSION_REPLY,
                final=True,
            )
            return "rejected:session"

        if message_id in self._seen_ids:
            return "dropped:duplicate"

        cleaned = clean_chat_text(payload.get("text"))
        if cleaned is None:
            self._record_seen_id(message_id)
            await self._publisher.publish_chat_reply(
                session_id=self._checkout_state.session_id,
                in_reply_to=message_id,
                text=CHAT_INVALID_TEXT_REPLY,
                final=True,
            )
            return "rejected:text"

        self._record_seen_id(message_id)

        if not self._limits.record_chat_turn():
            await self._publisher.publish_chat_reply(
                session_id=self._checkout_state.session_id,
                in_reply_to=message_id,
                text=CHAT_WAIT_REPLY,
                final=True,
            )
            return "rate_limited"

        if self._in_flight:
            await self._publisher.publish_chat_reply(
                session_id=self._checkout_state.session_id,
                in_reply_to=message_id,
                text=CHAT_WAIT_REPLY,
                final=True,
            )
            return "busy"

        guard_reply = check_domain_guard(cleaned)
        if guard_reply is not None:
            await self._publisher.publish_chat_reply(
                session_id=self._checkout_state.session_id,
                in_reply_to=message_id,
                text=guard_reply,
                final=True,
            )
            return "domain_guard"

        self._in_flight = True
        epoch = self._generation_epoch
        t_recv = time.monotonic()
        t_first_token: float | None = None
        token_before = self._checkout_state.active_token
        reply_id = str(uuid.uuid4())

        try:
            if hasattr(self._agent, "set_active_mode"):
                self._agent.set_active_mode("chat")
            if hasattr(self._agent, "reset_turn"):
                self._agent.reset_turn()
            if hasattr(self._agent, "refresh_profile"):
                profile_ok = await self._agent.refresh_profile()
                if not profile_ok:
                    await self._publisher.publish_chat_reply(
                        session_id=self._checkout_state.session_id,
                        in_reply_to=message_id,
                        message_id=reply_id,
                        text=CHAT_PROFILE_UNAVAILABLE_REPLY,
                        final=True,
                    )
                    return "profile_unavailable"
            if hasattr(self._agent, "apply_transcript_safety_filters"):
                self._agent.apply_transcript_safety_filters(cleaned)
            turn_input = cleaned
            if hasattr(self._agent, "diet_conflict_note"):
                conflict_note = self._agent.diet_conflict_note(cleaned)
                if conflict_note:
                    turn_input = f"{cleaned}\n[{conflict_note}]"
            handle = self._session.generate_reply(
                user_input=turn_input,
                input_modality="text",
            )
            t_first_token = time.monotonic()
            if hasattr(handle, "wait_for_playout"):
                await handle.wait_for_playout()
            else:
                await handle

            if epoch != self._generation_epoch:
                return "cancelled:mode_changed"

            chat_items = list(getattr(handle, "chat_items", []) or [])
            raw_reply = _extract_assistant_text(chat_items)
            tool_count = int(getattr(self._agent, "tool_calls_this_turn", 0) or 0)
            ran_tool = _has_tool_call(chat_items) or tool_count > 0

            # If the LLM stalled with a promise to check/search without calling a tool,
            # re-prompt once in the same turn to execute the tool and answer directly.
            if raw_reply.strip() and not ran_tool and looks_like_deferred_action(raw_reply):
                retry_handle = self._session.generate_reply(
                    user_input=(
                        f"{turn_input}\n"
                        "[Do not announce checking or searching. Call the needed tool now and "
                        "answer the user with the result in this turn.]"
                    ),
                    input_modality="text",
                )
                if hasattr(retry_handle, "wait_for_playout"):
                    await retry_handle.wait_for_playout()
                else:
                    await retry_handle
                if epoch != self._generation_epoch:
                    return "cancelled:mode_changed"
                chat_items = list(getattr(retry_handle, "chat_items", []) or [])
                raw_reply = _extract_assistant_text(chat_items)
                tool_count = int(getattr(self._agent, "tool_calls_this_turn", 0) or 0)
                ran_tool = _has_tool_call(chat_items) or tool_count > 0
                if not ran_tool and looks_like_deferred_action(raw_reply):
                    raw_reply = CHAT_STALLED_RETRY_REPLY

            allowed_prices = _extract_tool_prices(chat_items)
            if hasattr(self._agent, "verify_reply") and raw_reply.strip():
                try:
                    verified_reply = self._agent.verify_reply(raw_reply, allowed_prices=allowed_prices)
                except TypeError:
                    verified_reply = self._agent.verify_reply(raw_reply)
            else:
                verified_reply = raw_reply
            if verified_reply != raw_reply:
                await self._replace_unverified_in_chat_ctx(raw_reply, verified_reply)

            if (
                self._checkout_state.active_token is not None
                and self._checkout_state.active_token is not token_before
            ):
                verified_reply = CHAT_CHECKOUT_REPLY

            if not verified_reply.strip():
                verified_reply = CHAT_ERROR_REPLY

            sent = await self._publisher.publish_chat_reply(
                session_id=self._checkout_state.session_id,
                in_reply_to=message_id,
                message_id=reply_id,
                text=verified_reply,
                final=True,
            )
            if sent is None:
                return "dropped:disconnected"
            t_last_token = time.monotonic()
            if get_agent_settings().is_dev:
                tools_called = list(getattr(self._agent, "tools_called_this_turn", ()) or ())
                logger.info(
                    "TURN_TOOLS mode=chat message_id=%s tools=%s",
                    message_id,
                    tools_called,
                )
            logger.info(
                "CHAT_TURN message_id=%s length=%d recv_to_first_ms=%.1f recv_to_last_ms=%.1f",
                message_id,
                len(cleaned),
                ((t_first_token or t_last_token) - t_recv) * 1000.0,
                (t_last_token - t_recv) * 1000.0,
            )
            return "replied"
        except Exception as exc:  # noqa: BLE001
            logger.warning("Chat turn failed message_id=%s err=%s", message_id, type(exc).__name__)
            if epoch == self._generation_epoch:
                await self._publisher.publish_chat_reply(
                    session_id=self._checkout_state.session_id,
                    in_reply_to=message_id,
                    message_id=reply_id,
                    text=CHAT_ERROR_REPLY,
                    final=True,
                )
            return "error"
        finally:
            if hasattr(self._agent, "set_active_mode"):
                self._agent.set_active_mode(self.mode)
            if epoch == self._generation_epoch:
                self._in_flight = False
