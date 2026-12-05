"""LiveKit data-channel payload builders and publisher for s2e.cart and s2e.status."""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

from gate import ConfirmToken, summary_hash

logger = logging.getLogger("speak2eat.publishing")

TOPIC_CART = "s2e.cart"
TOPIC_STATUS = "s2e.status"
TOPIC_CHECKOUT = "s2e.checkout"
TOPIC_CONFIRM = "s2e.confirm"
TOPIC_CANCEL = "s2e.cancel"
TOPIC_ORDER_RESULT = "s2e.order_result"


def is_ordering_enabled() -> bool:
    """Return True only when ORDERING_ENABLED is explicitly 'true'."""
    return os.getenv("ORDERING_ENABLED", "false").strip().lower() == "true"


def _to_paise(rupees: Any) -> int:
    """Convert an integer rupee amount to integer paise (never floats)."""
    if isinstance(rupees, bool) or not isinstance(rupees, int):
        raise TypeError("money amount must be an integer")
    return rupees * 100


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
                "price": _to_paise(item.get("price", 0)),
            }
        )

    return {
        "version": int(version),
        "provider": str(cart.get("provider", "mock")),
        "items": items_out,
        "subtotal": _to_paise(cart.get("subtotal", 0)),
        "fees": _to_paise(cart.get("fees", 0)),
        "total": _to_paise(cart.get("total", 0)),
        "summary_hash": current_hash,
        "changed_since_heard": changed_since_heard,
    }


def build_status_payload(*, ordering_enabled: bool, agent_state: str) -> dict[str, Any]:
    """Build an s2e.status payload."""
    return {
        "ordering_enabled": bool(ordering_enabled),
        "agent_state": str(agent_state),
    }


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
        self._last_status: tuple[bool, str] | None = None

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
        ordering_enabled: bool,
        agent_state: str,
        force: bool = False,
    ) -> dict[str, Any] | None:
        """Publish s2e.status on join or when (ordering_enabled, agent_state) changes."""
        key = (bool(ordering_enabled), str(agent_state))
        if not force and key == self._last_status:
            return None
        self._last_status = key
        payload = build_status_payload(
            ordering_enabled=key[0],
            agent_state=key[1],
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
