"""Comprehensive hermetic tests for Sub-step 3 order persistence and history routes."""

from __future__ import annotations

import base64
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.orders import (
    MAX_ITEM_NAME_LENGTH,
    MAX_ORDER_ITEMS,
    MAX_PG_INT,
    MAX_PRICE_PAISE,
    MAX_TOTAL_PAISE,
    InternalCreateOrderRequest,
    _encode_cursor,
)
from app.db.account_repositories import get_order_repository
from app.db.repositories import get_user_repository
from app.db.repositories.orders import DuplicateIdempotencyKeyError
from app.main import app
from app.settings import Settings, settings

CSRF_HEADERS = {
    "X-Requested-With": "Speak2Eat",
    "Content-Type": "application/json",
}
AGENT_SECRET = "substep3-test-agent-secret-0123456789"


def _register_and_login(email: str, password: str = "StrongPass!123") -> TestClient:
    client = TestClient(app, base_url="http://localhost")
    res = client.post(
        "/api/auth/register",
        json={"email": email, "password": password},
        headers=CSRF_HEADERS,
    )
    assert res.status_code == 200
    return client


def _base_payload(user_id: int, **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "user_id": user_id,
        "provider": "SWIGGY",
        "provider_order_ref": "sim-ref-1",
        "idempotency_key": "idem-substep3-1",
        "status": "SIMULATED",
        "total_paise": 25000,
        "fees_paise": 0,
        "restaurant_id": "rest-101",
        "restaurant_name": "Dakshin Spice",
        "placed_at": datetime.now(UTC).isoformat(),
        "items": [
            {"item_id": "item-1", "name": "Masala Dosa", "quantity": 2, "price_paise": 12500},
        ],
    }
    payload.update(overrides)
    return payload


@pytest.mark.asyncio
async def test_serialize_order_excludes_idempotency_key_and_provider_order_ref(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify OrderResponse never leaks idempotency_key or provider_order_ref."""
    monkeypatch.setattr(settings, "ordering_mode", "simulated")
    monkeypatch.setattr(settings, "agent_internal_secret", SecretStr(AGENT_SECRET))

    client = _register_and_login("serialize@example.com")
    user = await get_user_repository().get_by_email("serialize@example.com")
    assert user is not None

    post_res = client.post(
        "/api/internal/orders",
        json=_base_payload(user.id),
        headers={"X-Agent-Secret": AGENT_SECRET},
    )
    assert post_res.status_code == 201
    order_body = post_res.json()
    assert "idempotency_key" not in order_body
    assert "provider_order_ref" not in order_body
    assert set(order_body.keys()) == {
        "id",
        "provider",
        "status",
        "total_paise",
        "restaurant_id",
        "restaurant_name",
        "placed_at",
        "items",
    }

    list_res = client.get("/api/orders")
    assert list_res.status_code == 200
    assert "idempotency_key" not in list_res.json()["items"][0]
    assert "provider_order_ref" not in list_res.json()["items"][0]


@pytest.mark.asyncio
async def test_internal_orders_mode_matrix(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify 3 modes x 3 statuses matrix plus production disabled rejecting everything."""
    from types import SimpleNamespace

    import app.api.orders as orders_api

    monkeypatch.setattr(settings, "agent_internal_secret", SecretStr(AGENT_SECRET))
    _register_and_login("matrix@example.com")
    user = await get_user_repository().get_by_email("matrix@example.com")
    assert user is not None

    client = TestClient(app, base_url="http://localhost")
    matrix = [
        ("disabled", "SIMULATED", 403),
        ("disabled", "PLACED", 403),
        ("disabled", "FAILED", 403),
        ("simulated", "SIMULATED", 201),
        ("simulated", "PLACED", 422),
        ("simulated", "FAILED", 201),
        ("live", "SIMULATED", 422),
        ("live", "PLACED", 201),
        ("live", "FAILED", 201),
    ]
    for idx, (mode, req_status, expected_code) in enumerate(matrix):
        # Build explicit settings without reading .env
        if mode == "live":
            explicit = Settings(
                _env_file=None,
                app_env="production",
                ordering_mode="disabled",
                session_secret="s" * 40,
                token_encryption_keys=["B" * 43 + "="],
                livekit_api_key="prodkey",
                livekit_api_secret="prod-livekit-secret-value-0123456789",
                agent_internal_secret=AGENT_SECRET,
                database_url="postgresql://prod:prodpass@db.example.com:5432/voicefood",
            )
            assert explicit.ordering_mode == "disabled"
            monkeypatch.setattr(orders_api, "settings", SimpleNamespace(ordering_mode="live"))
        else:
            explicit = Settings(_env_file=None, app_env="development", ordering_mode=mode)
            monkeypatch.setattr(orders_api, "settings", explicit)

        key = f"matrix-{idx}:failed" if req_status == "FAILED" else f"matrix-{idx}"
        res = client.post(
            "/api/internal/orders",
            json=_base_payload(user.id, status=req_status, idempotency_key=key),
            headers={"X-Agent-Secret": AGENT_SECRET},
        )
        assert res.status_code == expected_code, f"Failed for ({mode}, {req_status}): {res.text}"

    # Explicit production disabled rejects everything
    prod_disabled = Settings(
        _env_file=None,
        app_env="production",
        ordering_mode="simulated",
        session_secret="s" * 40,
        token_encryption_keys=["B" * 43 + "="],
        livekit_api_key="prodkey",
        livekit_api_secret="prod-livekit-secret-value-0123456789",
        agent_internal_secret=AGENT_SECRET,
        database_url="postgresql://prod:prodpass@db.example.com:5432/voicefood",
    )
    assert prod_disabled.ordering_mode == "disabled"
    monkeypatch.setattr(orders_api, "settings", prod_disabled)
    for req_status in ("SIMULATED", "PLACED", "FAILED"):
        key = f"prod-dis-{req_status}:failed" if req_status == "FAILED" else f"prod-dis-{req_status}"
        res = client.post(
            "/api/internal/orders",
            json=_base_payload(user.id, status=req_status, idempotency_key=key),
            headers={"X-Agent-Secret": AGENT_SECRET},
        )
        assert res.status_code == 403


@pytest.mark.asyncio
async def test_internal_orders_fees_and_agent_payload_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify nonzero fees reconcile, mismatched fees get 422, and MockProvider OrderResult is valid."""
    agent_dir = str(Path(__file__).resolve().parents[2] / "agent")
    if agent_dir not in sys.path:
        sys.path.insert(0, agent_dir)
    from tools.mock_provider import MockFoodProvider

    provider = MockFoodProvider()
    restaurants = await provider.search_restaurants("dosa")
    menu = await provider.get_menu(restaurants[0]["id"])
    await provider.add_to_cart(menu[0]["id"], 1)
    cart = await provider.get_cart()
    order_result = await provider.place_order(cart, idempotency_key="contract-key-1")

    parsed_dt = datetime.fromisoformat(order_result.placed_at)
    assert parsed_dt.tzinfo is not None

    contract_payload = {
        "user_id": 1,
        "provider": "SWIGGY",
        "provider_order_ref": order_result.provider_order_ref,
        "idempotency_key": "contract-key-1",
        "status": order_result.status,
        "total_paise": order_result.total_paise,
        "fees_paise": cart["fees_paise"],
        "restaurant_id": restaurants[0]["id"],
        "restaurant_name": restaurants[0]["name"],
        "placed_at": order_result.placed_at,
        "items": [
            {
                "item_id": item["id"],
                "name": item["name"],
                "quantity": item.get("quantity", item.get("qty", 1)),
                "price_paise": item["price_paise"],
            }
            for item in cart["items"]
        ],
    }
    validated = InternalCreateOrderRequest.model_validate(contract_payload)
    assert validated.provider == "SWIGGY"

    monkeypatch.setattr(settings, "ordering_mode", "simulated")
    monkeypatch.setattr(settings, "agent_internal_secret", SecretStr(AGENT_SECRET))
    client = _register_and_login("fees@example.com")
    user = await get_user_repository().get_by_email("fees@example.com")
    assert user is not None

    # Nonzero fees accepted and stored total_paise includes fees
    ok_res = client.post(
        "/api/internal/orders",
        json=_base_payload(user.id, fees_paise=3500, total_paise=28500, idempotency_key="fees-ok"),
        headers={"X-Agent-Secret": AGENT_SECRET},
    )
    assert ok_res.status_code == 201
    assert ok_res.json()["total_paise"] == 28500

    # Mismatched fees rejected with 422
    bad_res = client.post(
        "/api/internal/orders",
        json=_base_payload(user.id, fees_paise=3500, total_paise=25000, idempotency_key="fees-bad"),
        headers={"X-Agent-Secret": AGENT_SECRET},
    )
    assert bad_res.status_code == 422


@pytest.mark.asyncio
async def test_internal_orders_failed_key_rule_and_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify :failed suffix enforcement and that FAILED followed by success does not 409."""
    monkeypatch.setattr(settings, "ordering_mode", "simulated")
    monkeypatch.setattr(settings, "agent_internal_secret", SecretStr(AGENT_SECRET))

    client = _register_and_login("failed-key@example.com")
    user = await get_user_repository().get_by_email("failed-key@example.com")
    assert user is not None

    # FAILED with plain key -> 422
    res_plain = client.post(
        "/api/internal/orders",
        json=_base_payload(user.id, status="FAILED", idempotency_key="order-key-1"),
        headers={"X-Agent-Secret": AGENT_SECRET},
    )
    assert res_plain.status_code == 422

    # SIMULATED with :failed suffix -> 422
    res_bad_suffix = client.post(
        "/api/internal/orders",
        json=_base_payload(user.id, status="SIMULATED", idempotency_key="order-key-1:failed"),
        headers={"X-Agent-Secret": AGENT_SECRET},
    )
    assert res_bad_suffix.status_code == 422

    # FAILED with :failed followed by SIMULATED with plain key -> 201 + 201 (no 409)
    res_fail = client.post(
        "/api/internal/orders",
        json=_base_payload(user.id, status="FAILED", idempotency_key="order-key-1:failed"),
        headers={"X-Agent-Secret": AGENT_SECRET},
    )
    assert res_fail.status_code == 201
    res_ok = client.post(
        "/api/internal/orders",
        json=_base_payload(user.id, status="SIMULATED", idempotency_key="order-key-1"),
        headers={"X-Agent-Secret": AGENT_SECRET},
    )
    assert res_ok.status_code == 201


@pytest.mark.asyncio
async def test_internal_orders_validation_caps_unicode_and_skew(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify bounds, caps, control/bidi rejection, Tamil/Devanagari ZWJ/ZWNJ acceptance, and skew."""
    monkeypatch.setattr(settings, "ordering_mode", "simulated")
    monkeypatch.setattr(settings, "agent_internal_secret", SecretStr(AGENT_SECRET))

    client = _register_and_login("validate@example.com")
    user = await get_user_repository().get_by_email("validate@example.com")
    assert user is not None

    bad_cases = [
        {"items": [{"item_id": "i1", "name": "Dosa", "quantity": 0, "price_paise": 100}], "total_paise": 0},
        {"items": [{"item_id": "i1", "name": "Dosa", "quantity": -1, "price_paise": 100}], "total_paise": -100},
        {"items": [{"item_id": "i1", "name": "Dosa", "quantity": 1, "price_paise": -5}], "total_paise": -5},
        {
            "items": [{"item_id": f"i{i}", "name": "Dosa", "quantity": 1, "price_paise": 100} for i in range(MAX_ORDER_ITEMS + 1)],
            "total_paise": (MAX_ORDER_ITEMS + 1) * 100,
        },
        {"items": [{"item_id": "i1", "name": "x" * (MAX_ITEM_NAME_LENGTH + 1), "quantity": 1, "price_paise": 100}], "total_paise": 100},
        {"items": [{"item_id": "i1", "name": "Dosa\x00", "quantity": 1, "price_paise": 100}], "total_paise": 100},
        {"items": [{"item_id": "i1", "name": "Dosa\u202e", "quantity": 1, "price_paise": 100}], "total_paise": 100},
        {"items": [{"item_id": "i1", "name": "Dosa", "quantity": 1, "price_paise": MAX_PRICE_PAISE + 1}], "total_paise": MAX_PRICE_PAISE + 1},
        {"total_paise": MAX_TOTAL_PAISE + 1},
        {"placed_at": (datetime.now(UTC) + timedelta(minutes=10)).isoformat()},
    ]
    for idx, overrides in enumerate(bad_cases):
        res = client.post(
            "/api/internal/orders",
            json=_base_payload(user.id, idempotency_key=f"bad-{idx}", **overrides),
            headers={"X-Agent-Secret": AGENT_SECRET},
        )
        assert res.status_code == 422, f"Expected 422 for case {idx}, got {res.status_code}: {res.text}"

    # Future skew message check
    skew_res = client.post(
        "/api/internal/orders",
        json=_base_payload(user.id, idempotency_key="skew", placed_at=(datetime.now(UTC) + timedelta(minutes=10)).isoformat()),
        headers={"X-Agent-Secret": AGENT_SECRET},
    )
    assert "placed_at is too far in the future" in skew_res.text

    # Boundary price_paise = MAX_PRICE_PAISE accepted
    boundary_res = client.post(
        "/api/internal/orders",
        json=_base_payload(
            user.id,
            idempotency_key="boundary-ok",
            items=[{"item_id": "i1", "name": "Gold Thali", "quantity": 1, "price_paise": MAX_PRICE_PAISE}],
            total_paise=MAX_PRICE_PAISE,
        ),
        headers={"X-Agent-Secret": AGENT_SECRET},
    )
    assert boundary_res.status_code == 201

    # Tamil & Devanagari names with ZWJ/ZWNJ accepted
    indic_res = client.post(
        "/api/internal/orders",
        json=_base_payload(
            user.id,
            idempotency_key="indic-ok",
            restaurant_name="சுவை\u200c உணவகம்",
            items=[
                {"item_id": "i1", "name": "पनीर\u200d टिक्का", "quantity": 1, "price_paise": 15000},
                {"item_id": "i2", "name": "மசாலா\u200c தோசை", "quantity": 1, "price_paise": 10000},
            ],
            total_paise=25000,
        ),
        headers={"X-Agent-Secret": AGENT_SECRET},
    )
    assert indic_res.status_code == 201

    # Out-of-range order_id path param returns 422
    assert client.get(f"/api/orders/{MAX_PG_INT + 1}").status_code == 422


@pytest.mark.asyncio
async def test_internal_orders_caplog_excludes_item_names_on_422_and_success(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify neither 422 validation errors nor success logs ever record item names."""
    monkeypatch.setattr(settings, "ordering_mode", "simulated")
    monkeypatch.setattr(settings, "agent_internal_secret", SecretStr(AGENT_SECRET))

    client = _register_and_login("caplog@example.com")
    user = await get_user_repository().get_by_email("caplog@example.com")
    assert user is not None

    secret_dish = "Secret-PII-Dish-Name-XYZ"
    caplog.set_level("DEBUG")
    bad = client.post(
        "/api/internal/orders",
        json=_base_payload(
            user.id,
            idempotency_key="caplog-bad",
            items=[{"item_id": "i1", "name": secret_dish, "quantity": 1, "price_paise": 100}],
            total_paise=999,
        ),
        headers={"X-Agent-Secret": AGENT_SECRET},
    )
    assert bad.status_code == 422

    ok = client.post(
        "/api/internal/orders",
        json=_base_payload(
            user.id,
            idempotency_key="caplog-ok",
            items=[{"item_id": "i1", "name": secret_dish, "quantity": 1, "price_paise": 100}],
            total_paise=100,
        ),
        headers={"X-Agent-Secret": AGENT_SECRET},
    )
    assert ok.status_code == 201
    assert secret_dish not in caplog.text


@pytest.mark.asyncio
async def test_internal_orders_idempotency_conflict_and_retry_exhausted_503(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify 409 on payload mismatch and 503 + Retry-After when concurrent winner rolls back twice."""
    monkeypatch.setattr(settings, "ordering_mode", "simulated")
    monkeypatch.setattr(settings, "agent_internal_secret", SecretStr(AGENT_SECRET))

    client = _register_and_login("conflict@example.com")
    user = await get_user_repository().get_by_email("conflict@example.com")
    assert user is not None

    res1 = client.post(
        "/api/internal/orders",
        json=_base_payload(user.id, idempotency_key="conf-1"),
        headers={"X-Agent-Secret": AGENT_SECRET},
    )
    assert res1.status_code == 201

    # Same key, different total/items -> 409
    res_conf = client.post(
        "/api/internal/orders",
        json=_base_payload(
            user.id,
            idempotency_key="conf-1",
            items=[{"item_id": "i1", "name": "Idli", "quantity": 1, "price_paise": 10000}],
            total_paise=10000,
        ),
        headers={"X-Agent-Secret": AGENT_SECRET},
    )
    assert res_conf.status_code == 409

    # Simulate two DuplicateIdempotencyKeyError with no row -> 503 + Retry-After
    repo = get_order_repository()

    async def _always_dup(*args: Any, **kwargs: Any) -> Any:
        raise DuplicateIdempotencyKeyError

    monkeypatch.setattr(repo, "create_order", _always_dup)
    res_503 = client.post(
        "/api/internal/orders",
        json=_base_payload(user.id, idempotency_key="phantom-key"),
        headers={"X-Agent-Secret": AGENT_SECRET},
    )
    assert res_503.status_code == 503
    assert res_503.headers.get("Retry-After") == "1"


@pytest.mark.asyncio
async def test_orders_cursor_pagination_tiebreaker_cross_user_and_malformed_cursors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify identical placed_at tie-break, cross-user 404 detail, and malformed cursor 400s."""
    client_a = _register_and_login("cursor-a@example.com")
    client_b = _register_and_login("cursor-b@example.com")
    user_a = await get_user_repository().get_by_email("cursor-a@example.com")
    user_b = await get_user_repository().get_by_email("cursor-b@example.com")
    assert user_a is not None and user_b is not None

    repo = get_order_repository()
    same_ts = datetime(2026, 12, 6, 12, 0, 0, 123456, tzinfo=UTC)
    o1 = await repo.create_order(
        user_a.id,
        provider="SWIGGY",
        provider_order_ref="r1",
        idempotency_key="tie-1",
        status="SIMULATED",
        total_paise=10000,
        restaurant_id="rest-1",
        restaurant_name="First",
        items=[("i1", "Dosa", 1, 10000)],
        placed_at=same_ts,
    )
    o2 = await repo.create_order(
        user_a.id,
        provider="SWIGGY",
        provider_order_ref="r2",
        idempotency_key="tie-2",
        status="SIMULATED",
        total_paise=10000,
        restaurant_id="rest-2",
        restaurant_name="Second",
        items=[("i1", "Idli", 1, 10000)],
        placed_at=same_ts,
    )
    o3 = await repo.create_order(
        user_a.id,
        provider="SWIGGY",
        provider_order_ref="r3",
        idempotency_key="tie-3",
        status="SIMULATED",
        total_paise=10000,
        restaurant_id="rest-3",
        restaurant_name="Third",
        items=[("i1", "Vada", 1, 10000)],
        placed_at=same_ts,
    )

    # Walk page size 1 across identical timestamps: no skip, no repeat
    seen_ids: list[int] = []
    cursor: str | None = None
    for _ in range(3):
        url = "/api/orders?limit=1" + (f"&cursor={cursor}" if cursor else "")
        res = client_a.get(url)
        assert res.status_code == 200
        body = res.json()
        assert len(body["items"]) == 1
        seen_ids.append(body["items"][0]["id"])
        cursor = body["next_cursor"]
    assert seen_ids == [o3.id, o2.id, o1.id]

    # Detail 200 for owner, 404 for another user
    assert client_a.get(f"/api/orders/{o1.id}").status_code == 200
    assert client_b.get(f"/api/orders/{o1.id}").status_code == 404
    assert client_b.get("/api/orders").json()["items"] == []

    # Malformed cursors all return 400
    year1_cursor = _encode_cursor(datetime(1, 1, 1, tzinfo=UTC), 1)
    bad_cursors = [
        "not-base64!!!",
        base64.urlsafe_b64encode(b"{not json").decode("ascii"),
        base64.urlsafe_b64encode(json.dumps({"placed_at": same_ts.isoformat(), "id": 1, "extra": 1}).encode()).decode("ascii"),
        base64.urlsafe_b64encode(json.dumps({"placed_at": "2026-12-06T12:00:00", "id": 1}).encode()).decode("ascii"),
        base64.urlsafe_b64encode(json.dumps({"placed_at": same_ts.isoformat(), "id": MAX_PG_INT + 1}).encode()).decode("ascii"),
        year1_cursor[:-1] + "!",  # stray char
    ]
    for bad_c in bad_cursors:
        assert client_a.get(f"/api/orders?cursor={bad_c}").status_code == 400
    # Valid year-1 cursor decodes cleanly without OverflowError and returns empty
    assert client_a.get(f"/api/orders?cursor={year1_cursor}").status_code == 200
