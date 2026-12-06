"""LiveKit data-channel payload builders and publisher for s2e.cart and s2e.status."""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any, Literal
from urllib.parse import urlparse

from gate import ConfirmToken, summary_hash

logger = logging.getLogger("speak2eat.publishing")

OrderingMode = Literal["disabled", "simulated", "live"]
_VALID_ORDERING_MODES = {"disabled", "simulated", "live"}
_DISALLOWED_LIVE_HOSTS = {"localhost", "127.0.0.1", "::1"}

TOPIC_CART = "s2e.cart"
TOPIC_STATUS = "s2e.status"
TOPIC_CHECKOUT = "s2e.checkout"
TOPIC_CONFIRM = "s2e.confirm"
TOPIC_CANCEL = "s2e.cancel"
TOPIC_ORDER_RESULT = "s2e.order_result"
TOPIC_SCENARIO = "s2e.scenario"
TOPIC_REQUEST_CHECKOUT = "s2e.request_checkout"


def _is_disallowed_live_url(url: str) -> bool:
    """Return True if URL is empty, points to localhost/loopback, or mentions simulator."""
    cleaned = url.strip().lower()
    if not cleaned or "simulator" in cleaned:
        return True
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    if host in _DISALLOWED_LIVE_HOSTS:
        return True
    return any(h in cleaned for h in ("localhost", "127.0.0.1"))


def get_ordering_mode() -> OrderingMode:
    """Parse ORDERING_MODE from env with live guard; fail closed to 'disabled'."""
    raw_enabled = os.getenv("ORDERING_ENABLED")
    raw_mode = os.getenv("ORDERING_MODE")

    if raw_enabled is not None:
        enabled_norm = raw_enabled.strip().lower()
        if enabled_norm == "true":
            logger.error("ORDERING_ENABLED=true is deprecated; failing closed to 'disabled'. Use ORDERING_MODE.")
            return "disabled"
        if enabled_norm == "false":
            if raw_mode is not None and raw_mode.strip().lower() not in {"", "disabled"}:
                logger.error(
                    "Conflicting ORDERING_ENABLED=false and ORDERING_MODE=%s; failing closed to 'disabled'.",
                    raw_mode,
                )
                return "disabled"
            logger.warning("ORDERING_ENABLED is deprecated; use ORDERING_MODE=disabled instead.")

    mode = (raw_mode or "disabled").strip().lower()
    if mode not in _VALID_ORDERING_MODES:
        logger.warning("Unrecognised ORDERING_MODE=%r; failing closed to 'disabled'.", raw_mode)
        return "disabled"

    if mode == "live":
        app_env = os.getenv("APP_ENV", "dev").strip().lower()
        swiggy_live = os.getenv("SWIGGY_LIVE_ENABLED", "false").strip().lower() == "true"
        client_id = os.getenv("SWIGGY_OAUTH_CLIENT_ID", "").strip()
        food_url = os.getenv("SWIGGY_MCP_FOOD_URL", "").strip()
        if app_env != "production" or not swiggy_live or not client_id or _is_disallowed_live_url(food_url):
            logger.error("ORDERING_MODE=live guard failed; failing closed to 'disabled'.")
            return "disabled"

    return mode  # type: ignore[return-value]


def is_dev_build() -> bool:
    """Return True when APP_ENV is 'dev'."""
    return os.getenv("APP_ENV", "dev").strip().lower() == "dev"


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
) -> dict[str, Any]:
    """Build an s2e.status payload (includes scenario in dev builds only)."""
    payload: dict[str, Any] = {
        "ordering_mode": str(ordering_mode),
        "agent_state": str(agent_state),
    }
    if scenario is not None and is_dev_build():
        payload["scenario"] = str(scenario)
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
) -> dict[str, Any]:
    """Build an s2e.order_result payload."""
    return {
        "status": status,
        "message": message,
        "order_ref": order_ref,
    }


class RoomDataPublisher:
    """Publishes reliable LiveKit data messages to the authenticated user participant only."""

    def __init__(self, room: Any, target_identity: str) -> None:
        self._room = room
        self._target_identity = target_identity
        self._cart_version = 0
        self._last_status: tuple[str, str, str | None] | None = None

    @property
    def cart_version(self) -> int:
        """Return the latest published cart version."""
        return self._cart_version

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
    ) -> dict[str, Any] | None:
        """Publish s2e.order_result reliably to the authenticated user participant only."""
        payload = build_order_result_payload(
            status=status,
            message=message,
            order_ref=order_ref,
        )
        sent = await self._publish(TOPIC_ORDER_RESULT, payload)
        return payload if sent else None

    async def _publish(self, topic: str, payload: dict[str, Any]) -> bool:
        if not self._target_identity:
            logger.warning("Skipping %s publish: missing target user identity", topic)
            return False
        local_participant = getattr(self._room, "local_participant", None)
        if local_participant is None:
            return False
        encoded = json.dumps(payload, separators=(",", ":"))
        await local_participant.publish_data(
            encoded,
            reliable=True,
            destination_identities=[self._target_identity],
            topic=topic,
        )
        return True
