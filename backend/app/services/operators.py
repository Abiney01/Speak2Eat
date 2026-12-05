"""Mock food-delivery operator connection service."""

from dataclasses import dataclass

from app.db.account_repositories import get_provider_connection_repository
from app.swiggy_auth.token_store import encrypt_token

SUPPORTED_OPERATORS: tuple[tuple[str, str], ...] = (
    ("SWIGGY", "Swiggy"),
    ("ZOMATO", "Zomato"),
)
_LABEL_BY_PROVIDER = dict(SUPPORTED_OPERATORS)


@dataclass
class OperatorStatus:
    """Public operator connection status (mock-only)."""

    provider: str
    label: str
    connected: bool
    mode: str = "mock"


def normalize_provider(raw_provider: str) -> str | None:
    """Normalize a provider path parameter to SWIGGY/ZOMATO or return None."""
    candidate = raw_provider.strip().upper()
    if candidate in _LABEL_BY_PROVIDER:
        return candidate
    return None


async def list_operators(user_id: int) -> list[OperatorStatus]:
    """List supported operators and their connection state for user_id."""
    repo = get_provider_connection_repository()
    connections = await repo.list_by_user(user_id)
    connected_providers = {
        c.provider for c in connections if c.status == "CONNECTED"
    }
    return [
        OperatorStatus(
            provider=provider,
            label=label,
            connected=provider in connected_providers,
            mode="mock",
        )
        for provider, label in SUPPORTED_OPERATORS
    ]


async def connect_operator_mock(
    user_id: int,
    provider: str,
    credential: str,
) -> OperatorStatus:
    """Store an encrypted mock credential for (user_id, provider)."""
    # TODO: Replace mock credential storage with real OAuth 2.1 + PKCE flow.
    encrypted = encrypt_token(f"mock:{provider}:{credential}")
    repo = get_provider_connection_repository()
    await repo.upsert(
        user_id,
        provider=provider,
        encrypted_token=encrypted,
        status="CONNECTED",
        expires_at=None,
    )
    return OperatorStatus(
        provider=provider,
        label=_LABEL_BY_PROVIDER[provider],
        connected=True,
        mode="mock",
    )


async def disconnect_operator(user_id: int, provider: str) -> OperatorStatus:
    """Disconnect a provider for user_id."""
    repo = get_provider_connection_repository()
    await repo.delete(user_id, provider)
    return OperatorStatus(
        provider=provider,
        label=_LABEL_BY_PROVIDER[provider],
        connected=False,
        mode="mock",
    )
