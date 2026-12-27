"""Voice agent session wiring and LiveKit worker entrypoint."""

import asyncio
import logging
import sys
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from livekit.agents import JobContext, WorkerOptions, cli, metrics

from latency import TurnLatencyTracker, configure_logging

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
configure_logging()

from backend_client import load_taste_profile_for_session
from chat_handler import ChatSessionController
from data_handler import (
    SessionPersistState,
    _parse_dispatch_metadata,
    handle_user_data_packet,
    should_accept_data_message,
)
from gate import CheckoutState, ConfirmToken
from limits import (
    AgentLimitsConfig,
    SessionLimitsController,
    monitor_session_timeouts,
)
from prompts import build_prompt
from publishing import RoomDataPublisher
from session import FALLBACK_ERROR_LINE, Speak2EatAgent, create_session
from settings import get_agent_settings, validate_agent_startup_settings
from tools import get_provider

logger = logging.getLogger("speak2eat.agent")
AGENT_NAME = "speak2eat-agent"
CHECKOUT_ONLY_DURATION_SECONDS = 300

__all__ = [
    "AGENT_NAME",
    "Speak2EatAgent",
    "create_session",
    "entrypoint",
    "handle_user_data_packet",
    "should_accept_data_message",
]


async def entrypoint(ctx: JobContext) -> None:
    """Join a LiveKit room, speak a short greeting via Kokoro, and enforce session limits."""
    cfg = get_agent_settings()
    validate_agent_startup_settings(cfg)
    ordering_mode = cfg.ordering_mode
    provider = get_provider("SWIGGY", ordering_mode, None, is_dev=cfg.is_dev)
    logger.info(
        "Speak2Eat agent starting: env=%s ordering_mode=%s provider=%s",
        cfg.app_env,
        ordering_mode,
        provider.label,
    )
    await ctx.connect()
    expected_user_id, session_id, room_name = _parse_dispatch_metadata(ctx.job.metadata)
    room_name = room_name or getattr(ctx.room, "name", "") or ""
    checkout_state = CheckoutState(user_id=expected_user_id, session_id=session_id)
    persist_state = SessionPersistState()
    publisher = RoomDataPublisher(ctx.room, expected_user_id)

    async def _publish_cart(cart: dict[str, Any], _cart_hash: str) -> None:
        await publisher.publish_cart(
            cart,
            last_heard_summary_hash=checkout_state.last_heard_summary_hash,
        )

    async def _publish_checkout(token_obj: ConfirmToken, summary_text: str) -> None:
        await publisher.publish_checkout(token_obj, summary_text=summary_text)

    limits_config = AgentLimitsConfig.from_env()
    taste_profile, pref_context, profile_loaded = await load_taste_profile_for_session(
        expected_user_id, limits_config
    )
    if not profile_loaded:
        pref_context = (
            "PROFILE_STATUS: unavailable. Your saved dietary preferences and allergies "
            "could not be loaded right now. Never guess them, never recommend dishes as safe, "
            "and ask if the user would like you to retry."
        )
    instructions = build_prompt(pref_context, ordering_mode=ordering_mode)

    agent = Speak2EatAgent(
        instructions=instructions,
        provider=provider,
        checkout_state=checkout_state,
        taste_profile=taste_profile,
        profile_loaded=profile_loaded,
        profile_refresh_fn=lambda: load_taste_profile_for_session(expected_user_id, limits_config),
        ordering_mode=ordering_mode,
        on_cart_changed=_publish_cart,
        on_checkout_requested=_publish_checkout,
        on_mood_selected=lambda mood: setattr(persist_state, "mood_tag", mood),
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

    session = create_session(limits_config)
    chat_controller = ChatSessionController(
        session=session,
        agent=agent,
        checkout_state=checkout_state,
        publisher=publisher,
        limits=limits,
    )

    def _log_task_exception(task: asyncio.Task[Any]) -> None:
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            logger.warning("Data packet task failed: %s", type(exc).__name__)

    checkout_only_timer: asyncio.Task[Any] | None = None
    checkout_only_close_task: asyncio.Task[Any] | None = None
    slot_released = False

    async def _release_slot_once() -> None:
        nonlocal slot_released
        if slot_released:
            return
        slot_released = True
        await limits.release_slot()

    def _schedule_checkout_only_close(message: str) -> None:
        nonlocal checkout_only_close_task
        if checkout_only_close_task is not None and not checkout_only_close_task.done():
            return
        task = asyncio.create_task(_close_checkout_only_room(message))
        task.add_done_callback(_log_task_exception)
        checkout_only_close_task = task

    async def _close_checkout_only_room(message: str) -> None:
        nonlocal checkout_only_timer
        if checkout_only_timer is not None and not checkout_only_timer.done():
            if checkout_only_timer is not asyncio.current_task():
                checkout_only_timer.cancel()
            checkout_only_timer = None
        persist_state.checkout_only = False
        persist_state.checkout_only_expired = False
        chat_controller.checkout_only = False
        try:
            await publisher.publish_status(
                ordering_mode=ordering_mode,
                agent_state="session_limit",
                message=message,
                force=True,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to publish session_limit status: %s", type(exc).__name__)
        await _release_slot_once()
        await ctx.room.disconnect()

    async def _checkout_only_timeout() -> None:
        await asyncio.sleep(CHECKOUT_ONLY_DURATION_SECONDS)
        if persist_state.placing_order:
            persist_state.checkout_only_expired = True
            return
        await _close_checkout_only_room("Checkout time expired. Start a new session to order.")

    def _on_data_received(packet: object) -> None:
        task = asyncio.create_task(
            handle_user_data_packet(
                packet,
                provider=provider,
                checkout_state=checkout_state,
                publisher=publisher,
                ordering_mode=ordering_mode,
                persist_state=persist_state,
                chat_controller=chat_controller,
                agent=agent,
                speak_fn=lambda text: session.say(text, add_to_chat_ctx=True),
                on_checkout_only_done=lambda: _schedule_checkout_only_close("Order completed."),
            )
        )
        task.add_done_callback(_log_task_exception)

    ctx.room.on("data_received", _on_data_received)

    async def _end_with_line(closing_line: str) -> None:
        nonlocal checkout_only_timer
        if limits.ended:
            return
        limits.ended = True
        cart: dict[str, Any] | None = None
        try:
            cart = await provider.get_cart()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Cart fetch on limit hit failed: %s", type(exc).__name__)
            cart = None
        if isinstance(cart, dict) and cart.get("items"):
            persist_state.checkout_only = True
            chat_controller.checkout_only = True
            interrupt_fn = getattr(session, "interrupt", None)
            if callable(interrupt_fn):
                try:
                    interrupt_fn()
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Interrupt on checkout_only failed: %s", type(exc).__name__)
            input_io = getattr(session, "input", None)
            if input_io is not None and hasattr(input_io, "set_audio_enabled"):
                input_io.set_audio_enabled(False)
            output_io = getattr(session, "output", None)
            if output_io is not None:
                if hasattr(output_io, "set_audio_enabled"):
                    output_io.set_audio_enabled(False)
                if hasattr(output_io, "set_transcription_enabled"):
                    output_io.set_transcription_enabled(False)
            expires_at_ms = int((time.time() + CHECKOUT_ONLY_DURATION_SECONDS) * 1000)
            try:
                await publisher.publish_status(
                    ordering_mode=ordering_mode,
                    agent_state="checkout_only",
                    message="Session limit reached. Voice and chat ended; confirm your order within 5 minutes.",
                    checkout_only_expires_at=expires_at_ms,
                    force=True,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to publish checkout_only status: %s", type(exc).__name__)
            checkout_only_timer = asyncio.create_task(_checkout_only_timeout())
            return
        try:
            await publisher.publish_status(
                ordering_mode=ordering_mode,
                agent_state="session_limit",
                message="Session limit crossed. Try again with a new session.",
                force=True,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to publish session_limit status: %s", type(exc).__name__)
        try:
            await session.say(closing_line, allow_interruptions=False)
        except (RuntimeError, OSError) as exc:
            logger.warning("Failed to speak closing line: %s", type(exc).__name__)
        await _release_slot_once()
        await ctx.room.disconnect()

    def _on_user_input(event: object) -> None:
        if getattr(event, "is_final", False) and not limits.ended and not persist_state.checkout_only:
            agent.reset_turn()
            transcript = getattr(event, "transcript", None)
            if isinstance(transcript, str) and transcript.strip():
                agent.apply_transcript_safety_filters(transcript)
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

    closed_event = asyncio.Event()

    def _on_disconnected(*_args: object) -> None:
        limits.ended = True
        asyncio.create_task(_release_slot_once())
        closed_event.set()

    def _on_session_close(*_args: object) -> None:
        closed_event.set()

    last_error_fallback_at = 0.0

    def _on_session_error(event: object) -> None:
        nonlocal last_error_fallback_at
        err = getattr(event, "error", event)
        source = getattr(event, "source", None)
        logger.warning(
            "AgentSession error from %s: %s",
            type(source).__name__ if source is not None else "unknown",
            type(err).__name__,
        )
        if limits.ended:
            return
        # Avoid recursive TTS loop if TTS itself failed
        source_name = type(source).__name__.lower() if source is not None else ""
        if "tts" in source_name:
            return
        now = time.monotonic()
        if now - last_error_fallback_at < 5.0:
            return
        last_error_fallback_at = now

        async def _speak_fallback() -> None:
            try:
                await session.say(FALLBACK_ERROR_LINE, allow_interruptions=True)
            except (RuntimeError, OSError) as exc:
                logger.warning("Failed to speak error fallback: %s", type(exc).__name__)

        asyncio.create_task(_speak_fallback())

    session.on("user_input_transcribed", _on_user_input)
    session.on("metrics_collected", _on_metrics)
    session.on("agent_state_changed", _on_agent_state_changed)
    session.on("error", _on_session_error)
    session.on("close", _on_session_close)
    ctx.room.on("disconnected", _on_disconnected)
    ctx.room.on("participant_disconnected", _on_disconnected)

    latency_tracker = TurnLatencyTracker(session)
    latency_tracker.attach()
    timeout_task = asyncio.create_task(monitor_session_timeouts(limits, _end_with_line))
    try:
        # Fail closed to chat mode (no TTS or mic input) until a valid s2e.mode arrives.
        chat_controller.apply_mode_to_session()
        await session.start(
            agent=agent,
            room=ctx.room,
        )
        if chat_controller.mode == "voice":
            await session.say(
                "Hi! What would you like to eat today?",
                allow_interruptions=True,
            )
        else:
            await publisher.publish_chat_reply(
                session_id=session_id,
                in_reply_to="greeting",
                text="Hi! What would you like to eat today?",
                final=True,
            )
        await closed_event.wait()
    finally:
        timeout_task.cancel()
        if checkout_only_timer is not None and not checkout_only_timer.done():
            checkout_only_timer.cancel()
        if (
            checkout_only_close_task is not None
            and not checkout_only_close_task.done()
            and checkout_only_close_task is not asyncio.current_task()
        ):
            checkout_only_close_task.cancel()
        await latency_tracker.aclose()
        limits.ended = True
        await _release_slot_once()
        await limits.aclose()


if __name__ == "__main__":
    if len(sys.argv) <= 1 or sys.argv[1] not in {"download-files", "-h", "--help"}:
        try:
            startup_cfg = get_agent_settings()
            validate_agent_startup_settings(startup_cfg)
            logger.info(
                "Speak2Eat agent starting: env=%s ordering_mode=%s provider=%s",
                startup_cfg.app_env,
                startup_cfg.ordering_mode,
                get_provider("SWIGGY", startup_cfg.ordering_mode, None, is_dev=startup_cfg.is_dev).label,
            )
        except RuntimeError as exc:
            print(f"Agent startup validation failed: {exc}", file=sys.stderr)
            raise SystemExit(1) from None
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint, agent_name=AGENT_NAME))
