"""Tests for profile, address, mock operator, and order history routes."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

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
        status="DELIVERED",
        total=Decimal("240.00"),
        items=[("Masala Dosa", 2, Decimal("120.00"))],
        placed_at=now - timedelta(hours=3),
    )
    await order_repo.create_order(
        user_a.id,
        provider="ZOMATO",
        provider_order_ref="ZOM-2",
        status="DELIVERED",
        total=Decimal("350.00"),
        items=[("Paneer Tikka", 1, Decimal("350.00"))],
        placed_at=now - timedelta(hours=1),
    )
    await order_repo.create_order(
        user_a.id,
        provider="SWIGGY",
        provider_order_ref="SWG-3",
        status="PLACED",
        total=Decimal("180.00"),
        items=[("Filter Coffee", 2, Decimal("90.00"))],
        placed_at=now,
    )
    await order_repo.create_order(
        user_b.id,
        provider="SWIGGY",
        provider_order_ref="SWG-B1",
        status="DELIVERED",
        total=Decimal("500.00"),
        items=[("Biryani", 1, Decimal("500.00"))],
        placed_at=now,
    )

    page1 = client_a.get("/api/orders?limit=2&offset=0")
    assert page1.status_code == 200
    body1 = page1.json()
    assert body1["total"] == 3
    assert [o["provider_order_ref"] for o in body1["items"]] == ["SWG-3", "ZOM-2"]
    assert body1["items"][0]["items"][0]["name"] == "Filter Coffee"

    page2 = client_a.get("/api/orders?limit=2&offset=2")
    assert page2.status_code == 200
    assert [o["provider_order_ref"] for o in page2.json()["items"]] == ["SWG-1"]

    b_orders = client_b.get("/api/orders").json()
    assert b_orders["total"] == 1
    assert b_orders["items"][0]["provider_order_ref"] == "SWG-B1"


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
        status="DELIVERED",
        total=Decimal("199.00"),
        items=[("Idli", 2, Decimal("99.50"))],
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
