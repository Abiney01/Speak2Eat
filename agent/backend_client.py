"""Internal backend HTTP helpers for order persistence and user preferences."""

import logging
from typing import Any

import httpx

from limits import AgentLimitsConfig
from memory import StructuredMemory, format_memory_for_prompt

logger = logging.getLogger("speak2eat.agent")


async def _persist_placed_order(
    *,
    user_id: str,
    ordering_mode: str,
    idempotency_key: str,
    gate_result: Any,
    placed_cart_snapshot: dict[str, Any] | None = None,
) -> None:
    """Persist a placed/simulated order to POST /api/internal/orders (never logs secrets)."""
    if not user_id.isdigit():
        return
    cart = placed_cart_snapshot if placed_cart_snapshot is not None else (gate_result.placed_cart or {})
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
