"""Internal backend HTTP helpers for order persistence and user preferences."""

import asyncio
import logging
import math
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from env import _warn_once
from limits import AgentLimitsConfig, get_shared_http_client
from memory import StructuredMemory, format_memory_for_prompt

logger = logging.getLogger("speak2eat.agent")

ORDER_PERSIST_FAILED_SPEECH = (
    "Your practice order was placed, but I couldn't save it to your history."
)
MAX_RETRY_AFTER_SECONDS = 2.0
_DEFAULT_RETRY_DELAY_SECONDS = 0.25


def parse_numeric_user_id(user_id: str) -> int | None:
    """Parse a positive integer user ID from either '123' or 'user-123'."""
    if not isinstance(user_id, str):
        return None
    raw = user_id.removeprefix("user-")
    if not (raw.isascii() and raw.isdigit()):
        return None
    numeric_id = int(raw)
    return numeric_id if numeric_id > 0 else None


def _parse_retry_after(raw: str | None) -> float:
    """Parse numeric or HTTP-date Retry-After header, capped at MAX_RETRY_AFTER_SECONDS."""
    if not raw or not raw.strip():
        return _DEFAULT_RETRY_DELAY_SECONDS
    text = raw.strip()
    try:
        val = float(text)
        if not math.isfinite(val) or val < 0:
            return _DEFAULT_RETRY_DELAY_SECONDS
        return min(val, MAX_RETRY_AFTER_SECONDS)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        delta = (dt - datetime.now(UTC)).total_seconds()
        if not math.isfinite(delta) or delta < 0:
            return _DEFAULT_RETRY_DELAY_SECONDS
        return min(delta, MAX_RETRY_AFTER_SECONDS)
    except (TypeError, ValueError, OverflowError):
        return _DEFAULT_RETRY_DELAY_SECONDS


def _serialize_placed_at_iso(raw: object) -> str | None:
    """Serialize a timezone-aware datetime or ISO string to UTC ISO-8601; reject naive/invalid."""
    if isinstance(raw, datetime):
        dt = raw
    elif isinstance(raw, str):
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError:
            return None
    else:
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(UTC).isoformat()


def build_order_persist_payload(
    *,
    user_id: int,
    idempotency_key: str,
    gate_result: Any,
) -> dict[str, Any] | None:
    """Build a verified POST /api/internal/orders payload from OrderResult and placed_cart.

    Returns None without fabricating defaults if any required field is missing,
    wrongly typed, naive, or fails the local total reconciliation check.
    """
    cart = getattr(gate_result, "placed_cart", None)
    if not isinstance(cart, dict):
        return None

    provider_raw = cart.get("provider")
    rest_id = cart.get("restaurant_id")
    rest_name = cart.get("restaurant_name")
    raw_items = cart.get("items")
    fees_raw = cart.get("fees_paise")
    total_raw = getattr(gate_result, "total_paise", None)
    order_ref = getattr(gate_result, "order_ref", None)
    placed_at_iso = _serialize_placed_at_iso(getattr(gate_result, "placed_at", None))

    if (
        not isinstance(provider_raw, str)
        or provider_raw.upper() not in {"SWIGGY", "ZOMATO"}
        or not isinstance(rest_id, str)
        or not rest_id.strip()
        or not isinstance(rest_name, str)
        or not rest_name.strip()
        or not isinstance(raw_items, list)
        or not raw_items
        or isinstance(fees_raw, bool)
        or not isinstance(fees_raw, int)
        or fees_raw < 0
        or isinstance(total_raw, bool)
        or not isinstance(total_raw, int)
        or total_raw < 0
        or not isinstance(order_ref, str)
        or not order_ref.strip()
        or not idempotency_key.strip()
        or placed_at_iso is None
    ):
        return None

    items: list[dict[str, Any]] = []
    items_sum = 0
    for item in raw_items:
        if not isinstance(item, dict):
            return None
        iid = item.get("id")
        name = item.get("name")
        qty = item.get("quantity")
        price = item.get("price_paise")
        if (
            not isinstance(iid, str)
            or not iid.strip()
            or not isinstance(name, str)
            or not name.strip()
            or isinstance(qty, bool)
            or not isinstance(qty, int)
            or qty <= 0
            or isinstance(price, bool)
            or not isinstance(price, int)
            or price < 0
        ):
            return None
        items_sum += price * qty
        items.append(
            {
                "item_id": iid,
                "name": name,
                "quantity": qty,
                "price_paise": price,
            }
        )

    if items_sum + fees_raw != total_raw:
        return None

    return {
        "user_id": user_id,
        "provider": provider_raw.upper(),
        "provider_order_ref": order_ref,
        "idempotency_key": idempotency_key,
        "status": "SIMULATED",
        "total_paise": total_raw,
        "fees_paise": fees_raw,
        "restaurant_id": rest_id,
        "restaurant_name": rest_name,
        "placed_at": placed_at_iso,
        "items": items,
    }


async def _persist_placed_order(
    *,
    user_id: str,
    ordering_mode: str,
    idempotency_key: str,
    gate_result: Any,
    http_client: httpx.AsyncClient | None = None,
) -> bool:
    """Persist a simulated order to POST /api/internal/orders (never logs secrets or PII)."""
    if ordering_mode != "simulated":
        return False
    numeric_user_id = parse_numeric_user_id(user_id)
    if numeric_user_id is None:
        return False

    limits_cfg = AgentLimitsConfig.from_env()
    secret = limits_cfg.agent_secret.get_secret_value()
    if not secret:
        _warn_once(
            "agent_internal_secret_persist_empty",
            "AGENT_INTERNAL_SECRET is empty; skipping order persist.",
        )
        return False

    payload = build_order_persist_payload(
        user_id=numeric_user_id,
        idempotency_key=idempotency_key,
        gate_result=gate_result,
    )
    order_ref = getattr(gate_result, "order_ref", None)
    if payload is None:
        logger.warning("Order persist skipped: invalid cart/result order_ref=%s", order_ref)
        return False

    client = http_client or get_shared_http_client()
    for attempt in range(2):
        try:
            resp = await client.post(
                f"{limits_cfg.backend_url}/api/internal/orders",
                json=payload,
                headers={"X-Agent-Secret": secret},
            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            if attempt == 0:
                await asyncio.sleep(_DEFAULT_RETRY_DELAY_SECONDS)
                continue
            logger.warning(
                "Order persist failed=%s order_ref=%s",
                type(exc).__name__,
                order_ref,
            )
            return False

        if resp.status_code in (200, 201):
            return True
        if resp.status_code == 409:
            logger.warning("Order persist conflict status=409 order_ref=%s", order_ref)
            return False
        if resp.status_code == 503 or resp.status_code >= 500:
            if attempt == 0:
                await asyncio.sleep(_parse_retry_after(resp.headers.get("Retry-After")))
                continue
            logger.warning(
                "Order persist failed status=%d order_ref=%s",
                resp.status_code,
                order_ref,
            )
            return False
        logger.warning(
            "Order persist rejected status=%d order_ref=%s",
            resp.status_code,
            order_ref,
        )
        return False
    return False


async def _load_user_preferences_context(
    user_id: str,
    limits_config: AgentLimitsConfig,
) -> str | None:
    """Fetch saved user preferences from the backend and format safely for the prompt."""
    numeric_user_id = parse_numeric_user_id(user_id)
    if numeric_user_id is None:
        return None
    try:
        client = get_shared_http_client()
        resp = await client.get(
            f"{limits_config.backend_url}/api/internal/preferences/{numeric_user_id}",
            headers={"X-Agent-Secret": limits_config.agent_secret.get_secret_value()},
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
