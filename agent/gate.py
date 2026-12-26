"""Code-enforced confirmation gate with user/session/cart-bound confirm tokens."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from typing import Any

from recommender import TasteProfile, check_safety_conflict


def summary_hash(cart: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hash of a cart payload."""
    canonical = json.dumps(cart, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _format_total_rupees(cart: dict[str, Any]) -> str:
    """Format cart total (from total_paise or legacy total) in rupees."""
    if "total_paise" in cart:
        paise = int(cart["total_paise"])
        if paise % 100 == 0:
            return str(paise // 100)
        return f"{paise / 100:.2f}".rstrip("0").rstrip(".")
    return str(cart.get("total", 0))


def render_cart_summary(cart: dict[str, Any]) -> str:
    """Render a short deterministic spoken summary of the cart."""
    items = cart.get("items", [])
    total_str = _format_total_rupees(cart)
    parts = [f"{item.get('quantity', 1)} {item.get('name', 'item')}" for item in items]
    items_text = ", ".join(parts) if parts else "no items"
    return f"Your cart has {items_text}, total rupees {total_str}."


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


async def find_cart_conflicts(
    provider: Any,
    taste_profile: TasteProfile,
    *,
    profile_loaded: bool = True,
) -> tuple[dict[str, Any], list[dict[str, str]], str | None]:
    """Recheck every item in the live cart against profile, live menu, and availability.

    Returns (cart, conflicts, error_message). Each conflict dict has
    {"item_id": ..., "name": ..., "reason": ...}.
    """
    cart = await provider.get_cart()
    if not profile_loaded:
        return (
            cart,
            [],
            (
                "Cannot check out because your saved dietary preferences and allergies "
                "couldn't be loaded right now. Please retry loading your preferences."
            ),
        )
    items = cart.get("items") or []
    if not items:
        return cart, [], None

    cart_rest_id = str(cart.get("restaurant_id") or "").strip()
    menus_by_rest: dict[str, list[dict[str, Any]]] = {}
    conflicts: list[dict[str, str]] = []

    for cart_item in items:
        if not isinstance(cart_item, dict):
            continue
        item_id = str(cart_item.get("id") or "").strip()
        item_name = str(cart_item.get("name") or item_id).strip()
        rest_id = str(cart_item.get("restaurant_id") or cart_rest_id).strip()
        if not rest_id:
            conflicts.append(
                {
                    "item_id": item_id,
                    "name": item_name,
                    "reason": "could not be verified against the live menu",
                }
            )
            continue
        if rest_id not in menus_by_rest:
            try:
                menus_by_rest[rest_id] = list(await provider.get_menu(rest_id))
            except Exception:  # noqa: BLE001
                conflicts.append(
                    {
                        "item_id": item_id,
                        "name": item_name,
                        "reason": "could not be verified against the live menu",
                    }
                )
                continue
        live_menu = menus_by_rest[rest_id]
        live_item = next(
            (m for m in live_menu if isinstance(m, dict) and str(m.get("id") or "") == item_id),
            None,
        )
        if live_item is None:
            conflicts.append(
                {
                    "item_id": item_id,
                    "name": item_name,
                    "reason": "is no longer available on the menu",
                }
            )
            continue
        conflict = check_safety_conflict(
            live_item,
            taste_profile,
            check_availability=True,
        )
        if conflict is not None:
            conflicts.append(
                {
                    "item_id": item_id,
                    "name": str(live_item.get("name") or item_name),
                    "reason": conflict,
                }
            )

    if conflicts:
        details = "; ".join(f"{c['name']} {c['reason']}" for c in conflicts)
        return (
            cart,
            conflicts,
            f"Cannot place order due to cart conflicts: {details}. Remove conflicting items first.",
        )
    return cart, [], None


@dataclass(frozen=True)
class GatePlaceOrderResult:
    """Structured result from the confirmation gate's place_order check."""

    status: str
    message: str
    order_ref: str | None = None
    total_paise: int | None = None
    placed_at: str | None = None
    updated_cart: dict[str, Any] | None = None
    new_confirm_token: ConfirmToken | None = None
    placed_cart: dict[str, Any] | None = None
    conflicts: tuple[dict[str, str], ...] = ()


async def place_order(
    state: CheckoutState,
    *,
    confirm_token: str,
    sender_identity: str | None,
    idempotency_key: str,
    provider: Any = None,
    ordering_mode: str = "disabled",
    session_id: str | None = None,
    now: float | None = None,
    taste_profile: TasteProfile | None = None,
    profile_loaded: bool = True,
) -> GatePlaceOrderResult:
    """Gate-enforced order placement with cart re-fetch, safety recheck, token consumption, and idempotency."""
    if not idempotency_key:
        return GatePlaceOrderResult(
            status="rejected",
            message="Missing idempotency key.",
        )
    if provider is None:
        return GatePlaceOrderResult(
            status="failed",
            message="Food provider is not configured.",
        )

    if state.active_token is None or state.active_token.used:
        return GatePlaceOrderResult(
            status="rejected",
            message="Invalid, expired, or unauthorized confirmation.",
        )

    if taste_profile is not None or not profile_loaded:
        cart, conflicts, conflict_msg = await find_cart_conflicts(
            provider,
            taste_profile or TasteProfile(),
            profile_loaded=profile_loaded,
        )
        if conflict_msg is not None:
            state.active_token = None
            state.awaiting_confirm = False
            return GatePlaceOrderResult(
                status="rejected",
                message=conflict_msg,
                conflicts=tuple(conflicts),
            )
    else:
        cart = await provider.get_cart()

    if state.invalidate_on_cart_change(cart):
        state.issue_confirm_token(cart, now=now)
        return GatePlaceOrderResult(
            status="cart_changed",
            message=f"Your cart changed. {render_cart_summary(cart)} Tap Confirm to place the order.",
            updated_cart=cart,
            new_confirm_token=state.active_token,
        )

    if not state.consume_confirm_token(
        confirm_token=confirm_token,
        sender_identity=sender_identity,
        cart_summary_hash=summary_hash(cart),
        session_id=session_id,
        now=now,
    ):
        return GatePlaceOrderResult(
            status="rejected",
            message="Invalid, expired, or unauthorized confirmation.",
        )

    if ordering_mode not in {"simulated", "live"}:
        return GatePlaceOrderResult(
            status="ordering_disabled",
            message="Ordering is disabled in this environment.",
        )

    from tools.mock_provider import (
        ItemUnavailableError,
        PlaceOrderRejectedError,
        PlaceOrderTimeoutError,
        PriceChangedError,
    )

    try:
        order_res = await provider.place_order(cart, idempotency_key=idempotency_key)
    except PriceChangedError:
        fresh_cart = await provider.get_cart()
        state.issue_confirm_token(fresh_cart, now=now)
        return GatePlaceOrderResult(
            status="cart_changed",
            message=f"Prices changed before placing. {render_cart_summary(fresh_cart)} Tap Confirm to place the order.",
            updated_cart=fresh_cart,
            new_confirm_token=state.active_token,
        )
    except (PlaceOrderTimeoutError, TimeoutError):
        return GatePlaceOrderResult(
            status="timeout",
            message="Order placement timed out. No order was placed; please try again.",
        )
    except (ItemUnavailableError, PlaceOrderRejectedError) as exc:
        return GatePlaceOrderResult(
            status="failed",
            message=str(exc) or "Order could not be placed.",
        )

    msg = (
        f"Practice order placed ({order_res.provider_order_ref})."
        if ordering_mode == "simulated"
        else f"Order placed ({order_res.provider_order_ref})."
    )
    return GatePlaceOrderResult(
        status="placed",
        message=msg,
        order_ref=order_res.provider_order_ref,
        total_paise=order_res.total_paise,
        placed_at=order_res.placed_at,
        placed_cart=cart,
    )
