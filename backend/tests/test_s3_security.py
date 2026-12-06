"""Comprehensive S3 security, auth, Redis, key rotation, redaction, and repo checks."""

import re
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.auth import SESSION_COOKIE_NAME
from app.db.repositories import get_user_repository
from app.logging_config import redact_text
from app.main import app, validate_startup_settings
from app.security import (
    RedisConcurrentSessionStore,
    RedisSlidingWindowRateLimiter,
    daily_budget_store,
)
from app.settings import Settings, settings
from app.swiggy_auth.token_store import decrypt_token, encrypt_token, rotate_token

CSRF_HEADERS = {"X-Requested-With": "Speak2Eat"}
REPO_ROOT = Path(__file__).resolve().parents[2]


class _FakePipeline:
    """Minimal synchronous Redis pipeline for unit testing Redis-backed limiters."""

    def __init__(self, redis_obj: "_FakeRedis") -> None:
        self._r = redis_obj
        self._ops: list[tuple[str, tuple[object, ...], dict[str, object]]] = []

    def zremrangebyscore(self, key: str, min_score: float, max_score: float) -> "_FakePipeline":
        self._ops.append(("zremrangebyscore", (key, min_score, max_score), {}))
        return self

    def zcard(self, key: str) -> "_FakePipeline":
        self._ops.append(("zcard", (key,), {}))
        return self

    def zrange(
        self, key: str, start: int, end: int, withscores: bool = False
    ) -> "_FakePipeline":
        self._ops.append(("zrange", (key, start, end), {"withscores": withscores}))
        return self

    def zscore(self, key: str, member: str) -> "_FakePipeline":
        self._ops.append(("zscore", (key, member), {}))
        return self

    def zadd(self, key: str, mapping: dict[str, float]) -> "_FakePipeline":
        self._ops.append(("zadd", (key, mapping), {}))
        return self

    def zrem(self, key: str, member: str) -> "_FakePipeline":
        self._ops.append(("zrem", (key, member), {}))
        return self

    def hset(self, key: str, field: str, value: str) -> "_FakePipeline":
        self._ops.append(("hset", (key, field, value), {}))
        return self

    def hdel(self, key: str, field: str) -> "_FakePipeline":
        self._ops.append(("hdel", (key, field), {}))
        return self

    def expire(self, key: str, seconds: int) -> "_FakePipeline":
        self._ops.append(("expire", (key, seconds), {}))
        return self

    def execute(self) -> list[object]:
        results: list[object] = []
        for name, args, kwargs in self._ops:
            results.append(getattr(self._r, name)(*args, **kwargs))
        self._ops.clear()
        return results


class _FakeRedis:
    """Minimal in-memory Redis subset for testing RedisSlidingWindowRateLimiter & Store."""

    def __init__(self) -> None:
        self.zsets: dict[str, dict[str, float]] = {}
        self.hashes: dict[str, dict[str, str]] = {}

    def pipeline(self) -> _FakePipeline:
        return _FakePipeline(self)

    def zremrangebyscore(self, key: str, min_score: float, max_score: float) -> int:
        z = self.zsets.get(key, {})
        to_del = [m for m, s in z.items() if min_score <= s <= max_score]
        for m in to_del:
            del z[m]
        return len(to_del)

    def zcard(self, key: str) -> int:
        return len(self.zsets.get(key, {}))

    def zrange(
        self, key: str, start: int, end: int, withscores: bool = False
    ) -> list[object]:
        items = sorted(self.zsets.get(key, {}).items(), key=lambda kv: kv[1])
        slice_items = items[start : (None if end == -1 else end + 1)]
        if withscores:
            return [(m, s) for m, s in slice_items]
        return [m for m, _ in slice_items]

    def zscore(self, key: str, member: str) -> float | None:
        return self.zsets.get(key, {}).get(member)

    def zadd(self, key: str, mapping: dict[str, float]) -> int:
        z = self.zsets.setdefault(key, {})
        z.update(mapping)
        return len(mapping)

    def zrem(self, key: str, member: str) -> int:
        return 1 if self.zsets.get(key, {}).pop(member, None) is not None else 0

    def hset(self, key: str, field: str, value: str) -> int:
        h = self.hashes.setdefault(key, {})
        h[field] = value
        return 1

    def hget(self, key: str, field: str) -> str | None:
        return self.hashes.get(key, {}).get(field)

    def hdel(self, key: str, field: str) -> int:
        return 1 if self.hashes.get(key, {}).pop(field, None) is not None else 0

    def expire(self, _key: str, _seconds: int) -> bool:
        return True

    def scan_iter(self, match: str = "*") -> list[str]:
        prefix = match.rstrip("*")
        keys = [k for k in self.zsets if k.startswith(prefix)]
        keys.extend(k for k in self.hashes if k.startswith(prefix))
        return keys

    def delete(self, *keys: str) -> int:
        count = 0
        for k in keys:
            if k in self.zsets:
                del self.zsets[k]
                count += 1
            if k in self.hashes:
                del self.hashes[k]
                count += 1
        return count


@pytest.mark.asyncio
async def test_register_login_argon2_duplicate_and_uniform_errors() -> None:
    """Verify register/login happy path, Argon2id storage, duplicate & unknown errors."""
    client = TestClient(app, base_url="http://localhost")
    reg = client.post(
        "/api/auth/register",
        json={"email": "S3User@Example.com", "password": "correct-horse-battery"},
        headers=CSRF_HEADERS,
    )
    assert reg.status_code == 200
    assert reg.json()["email"] == "s3user@example.com"

    user = await get_user_repository().get_by_email("s3user@example.com")
    assert user is not None
    assert user.password_hash.startswith("$argon2id$")
    assert "correct-horse-battery" not in user.password_hash

    dup = client.post(
        "/api/auth/register",
        json={"email": "s3user@example.com", "password": "another-long-password"},
        headers=CSRF_HEADERS,
    )
    assert dup.status_code == 400
    assert "exists" not in dup.json()["detail"].lower()

    wrong_pw = client.post(
        "/api/auth/login",
        json={"email": "s3user@example.com", "password": "wrong-password"},
        headers=CSRF_HEADERS,
    )
    unknown_email = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "wrong-password"},
        headers=CSRF_HEADERS,
    )
    assert wrong_pw.status_code == unknown_email.status_code == 401
    assert wrong_pw.json()["detail"] == unknown_email.json()["detail"]

    ok_login = client.post(
        "/api/auth/login",
        json={"email": "s3user@example.com", "password": "correct-horse-battery"},
        headers=CSRF_HEADERS,
    )
    assert ok_login.status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def test_login_email_brute_force_limit_triggers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify per-email brute force limit returns 429 with Retry-After."""
    monkeypatch.setattr(settings, "login_ip_rate_limit", 50)
    monkeypatch.setattr(settings, "login_email_rate_limit", 2)

    client = TestClient(app, base_url="http://localhost")
    for _ in range(2):
        resp = client.post(
            "/api/auth/login",
            json={"email": "victim@example.com", "password": "wrong-password"},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 401

    blocked = client.post(
        "/api/auth/login",
        json={"email": "victim@example.com", "password": "wrong-password"},
        headers=CSRF_HEADERS,
    )
    assert blocked.status_code == 429
    assert "retry-after" in {k.lower() for k in blocked.headers}


def test_redis_rate_limiter_and_concurrent_session_store() -> None:
    """Verify Redis-backed limiter and session store match in-memory semantics."""
    fake = _FakeRedis()
    limiter = RedisSlidingWindowRateLimiter(fake)
    limiter.check("k1", limit=2, window_seconds=60)
    limiter.check("k1", limit=2, window_seconds=60)
    with pytest.raises(Exception) as exc_info:
        limiter.check("k1", limit=2, window_seconds=60)
    assert getattr(exc_info.value, "status_code", None) == 429

    store = RedisConcurrentSessionStore(fake)
    assert store.acquire("room-1", ttl_seconds=60, max_concurrent=2, user_id="u1", max_per_user=1)
    assert not store.acquire("room-2", ttl_seconds=60, max_concurrent=2, user_id="u1", max_per_user=1)
    assert store.acquire("room-2", ttl_seconds=60, max_concurrent=2, user_id="u2", max_per_user=1)
    assert store.active_count() == 2
    store.release("room-1", user_id="u1")
    assert store.active_count() == 1
    assert store.acquire("room-3", ttl_seconds=0, max_concurrent=2, user_id="u1", max_per_user=1)
    # ttl_seconds=0 expires immediately on next active_count()
    assert store.active_count() == 1


def test_session_secret_rollover_and_multifernet_rotation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify old SESSION_SECRET verifies during rollover and MultiFernet rotates keys."""
    old_secret = "old-session-secret-at-least-32-chars-long"
    new_secret = "new-session-secret-at-least-32-chars-long"

    monkeypatch.setattr(settings, "session_secrets", [old_secret])
    client = TestClient(app, base_url="http://localhost")
    reg = client.post(
        "/api/auth/register",
        json={"email": "roll@example.com", "password": "correct-horse-battery"},
        headers=CSRF_HEADERS,
    )
    assert reg.status_code == 200
    old_cookie = client.cookies.get(SESSION_COOKIE_NAME)
    assert old_cookie

    # Rollover window: [new, old] verifies old cookie
    monkeypatch.setattr(settings, "session_secrets", [new_secret, old_secret])
    assert client.get("/api/auth/me").status_code == 200

    # After removal of old secret: old cookie fails
    monkeypatch.setattr(settings, "session_secrets", [new_secret])
    assert client.get("/api/auth/me").status_code == 401

    # MultiFernet rotation
    key1 = Fernet.generate_key().decode("utf-8")
    key2 = Fernet.generate_key().decode("utf-8")
    encrypted_v1 = encrypt_token("swiggy-oauth-secret", keys=[key1])
    assert decrypt_token(encrypted_v1, keys=[key2, key1]) == "swiggy-oauth-secret"
    rotated_v2 = rotate_token(encrypted_v1, keys=[key2, key1])
    assert decrypt_token(rotated_v2, keys=[key2]) == "swiggy-oauth-secret"


def test_non_dev_startup_rejects_missing_or_default_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify non-dev fails closed on missing Fernet key or default LiveKit/DB credentials."""
    valid_secret = "x" * 32
    valid_fernet = Fernet.generate_key().decode("utf-8")

    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            session_secret=valid_secret,
            token_encryption_key="",
            livekit_api_key="prodkey",
            livekit_api_secret="prodsecret",
            database_url="postgresql://prod:prodpass@db:5432/voicefood",
        )
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            session_secret=valid_secret,
            token_encryption_key=valid_fernet,
            livekit_api_key="devkey",
            livekit_api_secret="secret",
            database_url="postgresql://prod:prodpass@db:5432/voicefood",
        )

    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "session_secret", valid_secret)
    monkeypatch.setattr(settings, "token_encryption_keys", [])
    monkeypatch.setattr(settings, "token_encryption_key", "")
    with pytest.raises(RuntimeError):
        validate_startup_settings()


def test_redaction_filter_masks_pii_and_secrets() -> None:
    """Verify log redaction masks phone, email, password, and tokens."""
    sample = (
        "email=alice@example.com phone=+91 98765 43210 "
        "password=supersecret token=gAAAAABn1234567890abcdef1234567890 "
        "speak2eat_session=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.signature123"
    )
    masked = redact_text(sample)
    assert "alice@example.com" not in masked
    assert "98765" not in masked
    assert "supersecret" not in masked
    assert "gAAAAABn" not in masked
    assert "signature123" not in masked


@pytest.mark.asyncio
async def test_delete_my_data_removes_target_user_only() -> None:
    """Verify DELETE /api/auth/me deletes user + Redis keys and leaves other users intact."""
    client1 = TestClient(app, base_url="http://localhost")
    client2 = TestClient(app, base_url="http://localhost")

    assert (
        client1.post(
            "/api/auth/register",
            json={"email": "del1@example.com", "password": "correct-horse-battery"},
            headers=CSRF_HEADERS,
        ).status_code
        == 200
    )
    assert (
        client2.post(
            "/api/auth/register",
            json={"email": "keep2@example.com", "password": "correct-horse-battery"},
            headers=CSRF_HEADERS,
        ).status_code
        == 200
    )

    daily_budget_store.add_tokens("user-1", 500)
    daily_budget_store.add_tokens("user-2", 300)

    # Wrong password rejected
    bad = client1.request(
        "DELETE",
        "/api/auth/me",
        json={"password": "wrong-password"},
        headers=CSRF_HEADERS,
    )
    assert bad.status_code == 401

    ok = client1.request(
        "DELETE",
        "/api/auth/me",
        json={"password": "correct-horse-battery"},
        headers=CSRF_HEADERS,
    )
    assert ok.status_code == 200
    assert await get_user_repository().get_by_email("del1@example.com") is None
    assert await get_user_repository().get_by_email("keep2@example.com") is not None
    assert daily_budget_store.get_usage("user-1") == 0
    assert daily_budget_store.get_usage("user-2") == 300
    assert client1.get("/api/auth/me").status_code == 401
    assert client2.get("/api/auth/me").status_code == 200


_ALLOWED_LOCAL_STORAGE_KEYS: dict[str, str] = {
    "hooks/useOperators.ts": "s2e.preferredOperator",
    "components/VoicePanel.tsx": "s2e.transcript",
    "components/VoicePanel.test.tsx": "s2e.transcript",
    "pages/OperatorPage.test.tsx": "s2e.preferredOperator",
}
_FORBIDDEN_STORAGE_KEY_WORDS = (
    "token",
    "secret",
    "password",
    "credential",
    "session",
    "jwt",
    "confirm",
)
_LOCAL_STORAGE_CALL_RE = re.compile(
    r"localStorage\.(?:getItem|setItem|removeItem)\(\s*([^,)]+)"
)
_LOCAL_STORAGE_CLEAR_RE = re.compile(r"localStorage\.clear\s*\(")
_QUOTED_LITERAL_RE = re.compile(r"""^(?:"([^"\\]+)"|'([^'\\]+)')$""")
_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _assert_frontend_storage_and_xss_safe(
    files: dict[str, str],
    allowed_local_storage: dict[str, str] = _ALLOWED_LOCAL_STORAGE_KEYS,
) -> None:
    for rel, key in allowed_local_storage.items():
        lowered = key.lower()
        assert key.startswith("s2e."), f"Allowed key {key!r} for {rel} must start with 's2e.'"
        for word in _FORBIDDEN_STORAGE_KEY_WORDS:
            assert word not in lowered, f"Forbidden word {word!r} in allowed key {key!r}"

    for rel, content in files.items():
        assert "sessionStorage" not in content
        assert "indexedDB" not in content
        assert "dangerouslySetInnerHTML" not in content
        if "localStorage" not in content:
            continue

        allowed_key = allowed_local_storage.get(rel)
        assert allowed_key is not None, f"Unexpected localStorage usage in {rel}"

        has_clear = bool(_LOCAL_STORAGE_CLEAR_RE.search(content))
        if has_clear:
            assert rel.endswith((".test.ts", ".test.tsx")), (
                f"localStorage.clear() is only allowed in test files, found in {rel}"
            )

        calls = list(_LOCAL_STORAGE_CALL_RE.finditer(content))
        assert calls or has_clear, f"Direct or bracket localStorage access forbidden in {rel}"

        for match in calls:
            arg = match.group(1).strip()
            lit_match = _QUOTED_LITERAL_RE.match(arg)
            if lit_match:
                literal = lit_match.group(1) if lit_match.group(1) is not None else lit_match.group(2)
                assert literal == allowed_key, (
                    f"Disallowed localStorage key {literal!r} in {rel} (expected {allowed_key!r})"
                )
            elif _IDENTIFIER_RE.match(arg):
                const_pattern = re.compile(
                    rf"""\bconst\s+{re.escape(arg)}(?:\s*:\s*[^=]+)?\s*=\s*(?:"{re.escape(allowed_key)}"|'{re.escape(allowed_key)}')"""
                )
                assert const_pattern.search(content), (
                    f"Identifier {arg!r} in {rel} must be a const assigned to {allowed_key!r}"
                )
            else:
                raise AssertionError(f"Disallowed dynamic localStorage key {arg!r} in {rel}")


def test_docker_compose_hardened_and_frontend_xss_free() -> None:
    """Verify docker-compose has no 0.0.0.0 bindings or :latest tags and frontend avoids XSS sinks."""
    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert ":latest" not in compose
    assert "0.0.0.0" not in compose
    assert "127.0.0.1:" in compose
    assert "@sha256:" in compose

    frontend_src = REPO_ROOT / "frontend" / "src"
    files = {
        ts_file.relative_to(frontend_src).as_posix(): ts_file.read_text(encoding="utf-8")
        for ts_file in list(frontend_src.rglob("*.ts")) + list(frontend_src.rglob("*.tsx"))
    }
    _assert_frontend_storage_and_xss_safe(files)


def test_frontend_storage_guard_rejects_secret_and_dynamic_keys() -> None:
    """Negative tests proving the frontend storage guard rejects secret and dynamic keys."""
    with pytest.raises(AssertionError):
        _assert_frontend_storage_and_xss_safe(
            {"hooks/useOperators.ts": 'window.localStorage.setItem("token", x);'}
        )

    with pytest.raises(AssertionError):
        _assert_frontend_storage_and_xss_safe(
            {"hooks/useOperators.ts": 'window.localStorage.setItem(key + "x", y);'}
        )
