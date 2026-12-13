"""Tests for profile, address, mock operator, and order history routes."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.db.account_repositories import (
    get_address_repository,
    get_order_repository,
    get_provider_connection_repository,
)
from app.db.repositories import get_user_repository
from app.main import app

CSRF_HEADERS = {
    "X-Requested-With": "Speak2Eat",
    "Content-Type": "application/json",
}


def _register_and_login(email: str, password: str = "StrongPass!123") -> TestClient:
    client = TestClient(app, base_url="http://localhost")
    res = client.post(
        "/api/auth/register",
        json={"email": email, "password": password},
        headers=CSRF_HEADERS,
    )
    assert res.status_code == 200, res.text
    return client


def test_unauthenticated_rejected_on_every_new_route() -> None:
    client = TestClient(app)
    endpoints = [
        ("GET", "/api/me/profile", None),
        ("PATCH", "/api/me/profile", {"name": "Asha"}),
        ("GET", "/api/me/addresses", None),
        (
            "POST",
            "/api/me/addresses",
            {
                "label": "Home",
                "line1": "12 MG Road",
                "city": "Bengaluru",
                "pincode": "560001",
            },
        ),
        ("PATCH", "/api/me/addresses/1", {"label": "Work"}),
        ("DELETE", "/api/me/addresses/1", None),
        ("GET", "/api/operators", None),
        ("POST", "/api/operators/swiggy/connect", {"credential": "mock-cred"}),
        ("DELETE", "/api/operators/swiggy/connect", None),
        ("GET", "/api/orders", None),
    ]
    for method, path, payload in endpoints:
        headers = CSRF_HEADERS if method != "GET" else {}
        res = client.request(method, path, json=payload, headers=headers)
        assert res.status_code == 401, f"{method} {path} returned {res.status_code}"


def test_csrf_required_on_mutating_routes() -> None:
    client = _register_and_login("csrf@example.com")
    mutating = [
        ("PATCH", "/api/me/profile", {"name": "Asha"}),
        (
            "POST",
            "/api/me/addresses",
            {
                "label": "Home",
                "line1": "12 MG Road",
                "city": "Bengaluru",
                "pincode": "560001",
            },
        ),
        ("PATCH", "/api/me/addresses/1", {"label": "Work"}),
        ("DELETE", "/api/me/addresses/1", None),
        ("POST", "/api/operators/swiggy/connect", {"credential": "mock-cred"}),
        ("DELETE", "/api/operators/swiggy/connect", None),
    ]
    for method, path, payload in mutating:
        res = client.request(
            method,
            path,
            json=payload,
            headers={"Content-Type": "application/json"},
        )
        assert res.status_code == 403, f"{method} {path} returned {res.status_code}"


def test_profile_get_patch_and_validation() -> None:
    client = _register_and_login("profile@example.com")

    res = client.get("/api/me/profile")
    assert res.status_code == 200
    assert res.json()["email"] == "profile@example.com"
    assert res.json()["name"] is None
    assert res.json()["phone"] is None

    res = client.patch(
        "/api/me/profile",
        json={"name": "  Asha\x00 Rao\n ", "phone": "+91 98765 43210"},
        headers=CSRF_HEADERS,
    )
    assert res.status_code == 200
    assert res.json()["name"] == "Asha Rao"
    assert res.json()["phone"] == "+91 98765 43210"

    bad_phone = client.patch(
        "/api/me/profile",
        json={"phone": "abc"},
        headers=CSRF_HEADERS,
    )
    assert bad_phone.status_code == 422

    extra_field = client.patch(
        "/api/me/profile",
        json={"user_id": 999, "name": "Hacker"},
        headers=CSRF_HEADERS,
    )
    assert extra_field.status_code == 422


def test_addresses_single_default_validation_and_user_isolation() -> None:
    client_a = _register_and_login("usera@example.com")
    client_b = _register_and_login("userb@example.com")

    # Invalid pincode rejected
    bad = client_a.post(
        "/api/me/addresses",
        json={
            "label": "Home",
            "line1": "12 MG Road",
            "city": "Bengaluru",
            "pincode": "012345",
        },
        headers=CSRF_HEADERS,
    )
    assert bad.status_code == 422

    # Extra user_id field rejected
    extra = client_a.post(
        "/api/me/addresses",
        json={
            "user_id": 999,
            "label": "Home",
            "line1": "12 MG Road",
            "city": "Bengaluru",
            "pincode": "560001",
        },
        headers=CSRF_HEADERS,
    )
    assert extra.status_code == 422

    # Create first default address
    r1 = client_a.post(
        "/api/me/addresses",
        json={
            "label": "Home\x07",
            "line1": "12 MG Road\n",
            "city": "Bengaluru",
            "pincode": "560001",
            "is_default": True,
        },
        headers=CSRF_HEADERS,
    )
    assert r1.status_code == 201
    addr1 = r1.json()
    assert addr1["label"] == "Home"
    assert addr1["line1"] == "12 MG Road"
    assert addr1["is_default"] is True

    # Create second default address -> first becomes non-default
    r2 = client_a.post(
        "/api/me/addresses",
        json={
            "label": "Work",
            "line1": "44 Indiranagar",
            "city": "Bengaluru",
            "pincode": "560038",
            "is_default": True,
        },
        headers=CSRF_HEADERS,
    )
    assert r2.status_code == 201
    addr2 = r2.json()
    assert addr2["is_default"] is True

    listed_a = client_a.get("/api/me/addresses").json()
    defaults_a = [a["id"] for a in listed_a if a["is_default"]]
    assert defaults_a == [addr2["id"]]

    # Patch first address to become default -> second becomes non-default
    p1 = client_a.patch(
        f"/api/me/addresses/{addr1['id']}",
        json={"is_default": True},
        headers=CSRF_HEADERS,
    )
    assert p1.status_code == 200
    assert p1.json()["is_default"] is True

    listed_a2 = client_a.get("/api/me/addresses").json()
    defaults_a2 = [a["id"] for a in listed_a2 if a["is_default"]]
    assert defaults_a2 == [addr1["id"]]

    # User B cannot see, edit, or delete User A's addresses
    assert client_b.get("/api/me/addresses").json() == []
    assert (
        client_b.patch(
            f"/api/me/addresses/{addr1['id']}",
            json={"label": "Stolen"},
            headers=CSRF_HEADERS,
        ).status_code
        == 404
    )
    assert (
        client_b.delete(
            f"/api/me/addresses/{addr1['id']}",
            headers=CSRF_HEADERS,
        ).status_code
        == 404
    )


@pytest.mark.asyncio
async def test_operators_connect_list_and_disconnect() -> None:
    client = _register_and_login("ops@example.com")

    initial = client.get("/api/operators")
    assert initial.status_code == 200
    assert initial.json() == [
        {"provider": "SWIGGY", "label": "Swiggy", "connected": False, "mode": "mock"},
        {"provider": "ZOMATO", "label": "Zomato", "connected": False, "mode": "mock"},
    ]

    conn = client.post(
        "/api/operators/swiggy/connect",
        json={"credential": "mock-token-123"},
        headers=CSRF_HEADERS,
    )
    assert conn.status_code == 200
    assert conn.json() == {
        "provider": "SWIGGY",
        "label": "Swiggy",
        "connected": True,
        "mode": "mock",
    }

    # Stored token is encrypted, not plaintext
    user = await get_user_repository().get_by_email("ops@example.com")
    assert user is not None
    stored = await get_provider_connection_repository().list_by_user(user.id)
    assert len(stored) == 1
    assert stored[0].status == "CONNECTED"
    assert "mock-token-123" not in stored[0].encrypted_token

    after_connect = client.get("/api/operators").json()
    assert after_connect == [
        {"provider": "SWIGGY", "label": "Swiggy", "connected": True, "mode": "mock"},
        {"provider": "ZOMATO", "label": "Zomato", "connected": False, "mode": "mock"},
    ]

    disconn = client.delete(
        "/api/operators/swiggy/connect",
        headers=CSRF_HEADERS,
    )
    assert disconn.status_code == 200
    assert disconn.json()["connected"] is False

    after_disconnect = client.get("/api/operators").json()
    assert all(not op["connected"] for op in after_disconnect)

    unknown = client.post(
        "/api/operators/unknown/connect",
        json={"credential": "abc"},
        headers=CSRF_HEADERS,
    )
    assert unknown.status_code == 404


@pytest.mark.asyncio
async def test_orders_isolation_newest_first_and_pagination() -> None:
    client_a = _register_and_login("orders_a@example.com")
    client_b = _register_and_login("orders_b@example.com")

    user_a = await get_user_repository().get_by_email("orders_a@example.com")
    user_b = await get_user_repository().get_by_email("orders_b@example.com")
    assert user_a is not None and user_b is not None

    order_repo = get_order_repository()
    now = datetime.now(UTC)
    await order_repo.create_order(
        user_a.id,
        provider="SWIGGY",
        provider_order_ref="SWG-1",
        idempotency_key="idem-swg-1",
        status="PLACED",
        total_paise=24000,
        restaurant_id="rest-1",
        restaurant_name="Dosa Corner",
        items=[("item-1", "Masala Dosa", 2, 12000)],
        placed_at=now - timedelta(hours=3),
    )
    await order_repo.create_order(
        user_a.id,
        provider="ZOMATO",
        provider_order_ref="ZOM-2",
        idempotency_key="idem-zom-2",
        status="PLACED",
        total_paise=35000,
        restaurant_id="rest-2",
        restaurant_name="Tandoor House",
        items=[("item-2", "Paneer Tikka", 1, 35000)],
        placed_at=now - timedelta(hours=1),
    )
    await order_repo.create_order(
        user_a.id,
        provider="SWIGGY",
        provider_order_ref="SWG-3",
        idempotency_key="idem-swg-3",
        status="PLACED",
        total_paise=18000,
        restaurant_id="rest-3",
        restaurant_name="Filter Cafe",
        items=[("item-3", "Filter Coffee", 2, 9000)],
        placed_at=now,
    )
    await order_repo.create_order(
        user_b.id,
        provider="SWIGGY",
        provider_order_ref="SWG-B1",
        idempotency_key="idem-swg-b1",
        status="PLACED",
        total_paise=50000,
        restaurant_id="rest-4",
        restaurant_name="Biryani Palace",
        items=[("item-4", "Biryani", 1, 50000)],
        placed_at=now,
    )

    page1 = client_a.get("/api/orders?limit=2")
    assert page1.status_code == 200
    body1 = page1.json()
    assert body1["has_more"] is True
    assert body1["next_cursor"] is not None
    assert [o["restaurant_name"] for o in body1["items"]] == ["Filter Cafe", "Tandoor House"]
    assert body1["items"][0]["items"][0]["name"] == "Filter Coffee"

    page2 = client_a.get(f"/api/orders?limit=2&cursor={body1['next_cursor']}")
    assert page2.status_code == 200
    body2 = page2.json()
    assert body2["has_more"] is False
    assert body2["next_cursor"] is None
    assert [o["restaurant_name"] for o in body2["items"]] == ["Dosa Corner"]

    b_orders = client_b.get("/api/orders").json()
    assert len(b_orders["items"]) == 1
    assert b_orders["items"][0]["restaurant_name"] == "Biryani Palace"


@pytest.mark.asyncio
async def test_delete_my_data_removes_addresses_connections_and_orders() -> None:
    client = _register_and_login("cleanup@example.com", password="StrongPass!123")
    user = await get_user_repository().get_by_email("cleanup@example.com")
    assert user is not None

    addr_res = client.post(
        "/api/me/addresses",
        json={
            "label": "Home",
            "line1": "12 MG Road",
            "city": "Bengaluru",
            "pincode": "560001",
            "is_default": True,
        },
        headers=CSRF_HEADERS,
    )
    assert addr_res.status_code == 201

    conn_res = client.post(
        "/api/operators/zomato/connect",
        json={"credential": "mock-zomato"},
        headers=CSRF_HEADERS,
    )
    assert conn_res.status_code == 200

    await get_order_repository().create_order(
        user.id,
        provider="ZOMATO",
        provider_order_ref="ZOM-DEL-1",
        idempotency_key="idem-zom-del-1",
        status="PLACED",
        total_paise=19900,
        restaurant_id="rest-del",
        restaurant_name="Idli Express",
        items=[("item-del", "Idli", 2, 9950)],
    )

    del_res = client.request(
        "DELETE",
        "/api/auth/me",
        json={"password": "StrongPass!123"},
        headers=CSRF_HEADERS,
    )
    assert del_res.status_code == 200
    assert del_res.json() == {"status": "deleted"}

    assert await get_user_repository().get_by_id(user.id) is None
    assert await get_address_repository().list_by_user(user.id) == []
    assert await get_provider_connection_repository().list_by_user(user.id) == []
    orders, total = await get_order_repository().list_by_user(user.id, limit=10, offset=0)
    assert orders == []
    assert total == 0


@pytest.mark.asyncio
async def test_internal_orders_auth_validation_idempotency_and_user_isolation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify POST /api/internal/orders checks secret, validates totals/mode, and deduplicates per user."""
    from pydantic import SecretStr

    from app.settings import settings

    monkeypatch.setattr(settings, "ordering_mode", "simulated")
    monkeypatch.setattr(settings, "agent_internal_secret", SecretStr("test-agent-secret"))

    client_a = _register_and_login("internal-a@example.com")
    client_b = _register_and_login("internal-b@example.com")
    user_a = await get_user_repository().get_by_email("internal-a@example.com")
    user_b = await get_user_repository().get_by_email("internal-b@example.com")
    assert user_a is not None and user_b is not None

    valid_payload = {
        "user_id": user_a.id,
        "provider": "SWIGGY",
        "provider_order_ref": "sim-0001-abc",
        "idempotency_key": "idem-key-1",
        "status": "SIMULATED",
        "total_paise": 49950,
        "fees_paise": 3000,
        "restaurant_id": "rest-1",
        "restaurant_name": "Spice Kitchen",
        "placed_at": "2026-12-05T12:00:00Z",
        "items": [
            {"item_id": "i1", "name": "Paneer Tikka", "quantity": 1, "price_paise": 26950},
            {"item_id": "i2", "name": "Masala Dosa", "quantity": 1, "price_paise": 20000},
        ],
    }

    # Unauthenticated / wrong secret rejected
    assert client_a.post("/api/internal/orders", json=valid_payload).status_code == 401
    assert (
        client_a.post(
            "/api/internal/orders",
            json=valid_payload,
            headers={"X-Agent-Secret": "wrong-secret"},
        ).status_code
        == 401
    )

    # Missing/empty idempotency_key rejected with 422
    bad_key_payload = {**valid_payload, "idempotency_key": "   "}
    assert (
        client_a.post(
            "/api/internal/orders",
            json=bad_key_payload,
            headers={"X-Agent-Secret": "test-agent-secret"},
        ).status_code
        == 422
    )

    # Total mismatch rejected with 422
    bad_total_payload = {**valid_payload, "total_paise": 99900}
    assert (
        client_a.post(
            "/api/internal/orders",
            json=bad_total_payload,
            headers={"X-Agent-Secret": "test-agent-secret"},
        ).status_code
        == 422
    )

    # PLACED rejected when ORDERING_MODE=simulated
    placed_in_sim = {**valid_payload, "status": "PLACED"}
    assert (
        client_a.post(
            "/api/internal/orders",
            json=placed_in_sim,
            headers={"X-Agent-Secret": "test-agent-secret"},
        ).status_code
        == 422
    )

    # Valid save persists 49950 paise as 499.50 for user_a only
    res1 = client_a.post(
        "/api/internal/orders",
        json=valid_payload,
        headers={"X-Agent-Secret": "test-agent-secret"},
    )
    assert res1.status_code == 201
    body1 = res1.json()
    assert body1["status"] == "SIMULATED"
    assert body1["total_paise"] == 49950

    # Duplicate idempotency_key for same user returns existing row, no second row
    res2 = client_a.post(
        "/api/internal/orders",
        json=valid_payload,
        headers={"X-Agent-Secret": "test-agent-secret"},
    )
    assert res2.status_code == 200
    assert res2.json()["id"] == body1["id"]

    orders_a, total_a = await get_order_repository().list_by_user(user_a.id, limit=10, offset=0)
    _orders_b, total_b = await get_order_repository().list_by_user(user_b.id, limit=10, offset=0)
    assert total_a == 1
    assert len(orders_a) == 1
    assert orders_a[0].total_paise == 49950
    assert total_b == 0

    # Same idempotency_key for user_b creates user_b's own order (per-user uniqueness)
    res_b = client_b.post(
        "/api/internal/orders",
        json={**valid_payload, "user_id": user_b.id, "provider_order_ref": "sim-0002-xyz"},
        headers={"X-Agent-Secret": "test-agent-secret"},
    )
    assert res_b.status_code == 201
    assert res_b.json()["id"] != body1["id"]
    _, total_b_after = await get_order_repository().list_by_user(user_b.id, limit=10, offset=0)
    assert total_b_after == 1


@pytest.mark.asyncio
async def test_preferences_public_and_internal_routes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify GET/PUT /api/preferences and /api/internal/preferences/{user_id} persist and isolate."""
    from pydantic import SecretStr

    from app.settings import settings

    monkeypatch.setattr(settings, "agent_internal_secret", SecretStr("test-agent-secret"))
    client = _register_and_login("prefs-user@example.com")
    user = await get_user_repository().get_by_email("prefs-user@example.com")
    assert user is not None

    # Empty initially
    res0 = client.get("/api/preferences")
    assert res0.status_code == 200
    assert res0.json()["cuisines"] == []
    assert res0.json()["dislikes"] == []

    # Internal route requires X-Agent-Secret
    assert client.put(f"/api/internal/preferences/{user.id}", json={"diet": "veg"}).status_code == 401

    # Agent updates preferences via internal route
    put_res = client.put(
        f"/api/internal/preferences/{user.id}",
        json={
            "cuisines": ["south indian"],
            "spice_level": "medium",
            "diet": "veg",
            "budget_max_paise": 35000,
            "dislikes": ["mushrooms"],
        },
        headers={"X-Agent-Secret": "test-agent-secret"},
    )
    assert put_res.status_code == 200
    assert put_res.json()["diet"] == "veg"
    assert put_res.json()["dislikes"] == ["mushrooms"]

    # User reads back saved preferences
    get_res = client.get("/api/preferences")
    assert get_res.status_code == 200
    assert get_res.json()["cuisines"] == ["south indian"]
    assert get_res.json()["spice_level"] == "medium"
    assert get_res.json()["budget_max_paise"] == 35000

    # Agent reads back saved preferences
    int_get = client.get(
        f"/api/internal/preferences/{user.id}",
        headers={"X-Agent-Secret": "test-agent-secret"},
    )
    assert int_get.status_code == 200
    assert int_get.json()["dislikes"] == ["mushrooms"]


@pytest.mark.asyncio
async def test_internal_auth_cross_service_whitespace_and_rejections(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify cross-service AgentSettings->verify_agent_secret, rejections, whitespace, and no secret in logs."""
    import sys
    from pathlib import Path

    from pydantic import SecretStr

    from app.settings import Settings, settings

    agent_dir = str(Path(__file__).resolve().parents[2] / "agent")
    if agent_dir not in sys.path:
        sys.path.insert(0, agent_dir)
    from settings import AgentSettings

    shared_secret = "cross-service-agent-secret-value-0123456789"
    lk_secret = "separate-livekit-secret-value-0123456789"

    monkeypatch.setenv("AGENT_INTERNAL_SECRET", f"{shared_secret}  \n")
    monkeypatch.setenv("LIVEKIT_API_SECRET", lk_secret)
    backend_cfg = Settings(_env_file=None)
    agent_cfg = AgentSettings.from_env()

    monkeypatch.setattr(settings, "agent_internal_secret", backend_cfg.agent_internal_secret)
    monkeypatch.setattr(settings, "livekit_api_secret", SecretStr(lk_secret))

    client = _register_and_login("cross-svc@example.com")
    user = await get_user_repository().get_by_email("cross-svc@example.com")
    assert user is not None

    # AgentSettings header accepted
    ok_res = client.get(
        f"/api/internal/preferences/{user.id}",
        headers={"X-Agent-Secret": agent_cfg.agent_internal_secret.get_secret_value()},
    )
    assert ok_res.status_code == 200

    # Trailing whitespace on incoming header also accepted
    ws_res = client.get(
        f"/api/internal/preferences/{user.id}",
        headers={"X-Agent-Secret": f" {shared_secret}\t"},
    )
    assert ws_res.status_code == 200

    # LiveKit secret, wrong secret, missing secret rejected (401) and never logged
    bad_header = "wrong-header-secret-never-appear-in-logs"
    caplog.set_level("DEBUG")
    for hdrs in (
        {},
        {"X-Agent-Secret": lk_secret},
        {"X-Agent-Secret": bad_header},
    ):
        res = client.get(f"/api/internal/preferences/{user.id}", headers=hdrs)
        assert res.status_code == 401
    assert bad_header not in caplog.text
    assert lk_secret not in caplog.text

    # Empty configured secret rejects everything
    monkeypatch.setattr(settings, "agent_internal_secret", SecretStr(""))
    empty_res = client.get(
        f"/api/internal/preferences/{user.id}",
        headers={"X-Agent-Secret": shared_secret},
    )
    assert empty_res.status_code == 401
