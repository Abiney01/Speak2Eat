"""Code-enforced confirmation gate with user/session/cart-bound confirm tokens."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from typing import Any


def summary_hash(cart: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hash of a cart payload."""
    canonical = json.dumps(cart, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def render_cart_summary(cart: dict[str, Any]) -> str:
    """Render a short deterministic spoken summary of the cart."""
    items = cart.get("items", [])
    total = cart.get("total", 0)
    parts = [f"{item.get('quantity', 1)} {item.get('name', 'item')}" for item in items]
    items_text = ", ".join(parts) if parts else "no items"
    return f"Your cart has {items_text}, total rupees {total}."


@dataclass
class ConfirmToken:
    """Single-use, expiring confirmation token bound to user, session, and cart."""

    token: str
    user_id: str
    session_id: str
    cart_summary_hash: str
    expires_at: float
    used: bool = False


class CheckoutState:
    """Tracks checkout confirmation state for one user voice session."""

    def __init__(self, user_id: str, session_id: str) -> None:
        self.user_id = user_id
        self.session_id = session_id
        self.last_heard_summary_hash: str | None = None
        self.active_token: ConfirmToken | None = None
        self.awaiting_confirm: bool = False

    def issue_confirm_token(
        self,
        cart: dict[str, Any],
        ttl_seconds: float = 120.0,
        now: float | None = None,
    ) -> str:
        """Issue a fresh single-use confirm token bound to user, session, and cart."""
        current = time.monotonic() if now is None else now
        cart_hash = summary_hash(cart)
        self.last_heard_summary_hash = cart_hash
        self.awaiting_confirm = True
        token = secrets.token_urlsafe(24)
        self.active_token = ConfirmToken(
            token=token,
            user_id=self.user_id,
            session_id=self.session_id,
            cart_summary_hash=cart_hash,
            expires_at=current + ttl_seconds,
            used=False,
        )
        return token

    def invalidate_on_cart_change(self, cart: dict[str, Any]) -> bool:
        """Invalidate any active confirm token if the cart summary hash changed."""
        new_hash = summary_hash(cart)
        if new_hash != self.last_heard_summary_hash:
            self.active_token = None
            self.awaiting_confirm = False
            return True
        return False

    def consume_confirm_token(
        self,
        *,
        confirm_token: str,
        sender_identity: str | None,
        cart_summary_hash: str,
        session_id: str | None = None,
        now: float | None = None,
    ) -> bool:
        """Validate and consume a single-use confirm token.

        Rejects wrong/missing sender_identity, wrong session_id, expired tokens,
        cart mismatches, and token reuse.
        """
        if not sender_identity or sender_identity != self.user_id:
            return False

        token_obj = self.active_token
        if token_obj is None or token_obj.used:
            return False

        current = time.monotonic() if now is None else now
        if current > token_obj.expires_at:
            self.active_token = None
            return False

        if session_id is not None and session_id != token_obj.session_id:
            return False

        if token_obj.user_id != self.user_id or token_obj.session_id != self.session_id:
            return False

        if token_obj.cart_summary_hash != cart_summary_hash:
            return False

        if not hmac.compare_digest(token_obj.token, confirm_token):
            return False

        token_obj.used = True
        self.awaiting_confirm = False
        return True

    def handle_confirm_data_message(
        self,
        payload: dict[str, Any],
        *,
        sender_identity: str | None,
        cart: dict[str, Any],
        now: float | None = None,
    ) -> bool:
        """Accept a Confirm data message only from the authenticated user identity."""
        if payload.get("type") != "confirm":
            return False
        token = payload.get("confirm_token")
        if not isinstance(token, str) or not token:
            return False
        msg_session_id = payload.get("session_id")
        if msg_session_id is not None and not isinstance(msg_session_id, str):
            return False
        return self.consume_confirm_token(
            confirm_token=token,
            sender_identity=sender_identity,
            cart_summary_hash=summary_hash(cart),
            session_id=msg_session_id,
            now=now,
        )


async def place_order(
    state: CheckoutState,
    *,
    confirm_token: str,
    sender_identity: str | None,
    idempotency_key: str,
    swiggy_client: Any = None,
    ordering_enabled: bool = False,
    now: float | None = None,
) -> str:
    """Gate-enforced order placement stub with idempotency key support."""
    if not ordering_enabled:
        return "Ordering is disabled in this environment."
    if not idempotency_key:
        return "Missing idempotency key."
    if swiggy_client is None:
        return "Swiggy client is not configured."

    cart = await swiggy_client.get_cart()
    if state.invalidate_on_cart_change(cart):
        state.last_heard_summary_hash = summary_hash(cart)
        state.awaiting_confirm = True
        return render_cart_summary(cart)

    if not state.consume_confirm_token(
        confirm_token=confirm_token,
        sender_identity=sender_identity,
        cart_summary_hash=summary_hash(cart),
        now=now,
    ):
        return "Invalid, expired, or unauthorized confirmation."

    return await swiggy_client.place_order(cart, idempotency_key=idempotency_key)
