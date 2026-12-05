"""Mock food-delivery operator connection routes."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.auth import AuthenticatedUser, get_current_user
from app.security import require_csrf_protection
from app.services.operators import (
    OperatorStatus,
    connect_operator_mock,
    disconnect_operator,
    list_operators,
    normalize_provider,
)
from app.services.validation import strip_control_chars

router = APIRouter(prefix="/api/operators", tags=["operators"])


class OperatorResponse(BaseModel):
    """Operator connection status."""

    provider: str
    label: str
    connected: bool
    mode: str


class OperatorConnectRequest(BaseModel):
    """Mock operator connect payload."""

    model_config = ConfigDict(extra="forbid")

    credential: str = Field(min_length=1, max_length=256)

    @field_validator("credential", mode="before")
    @classmethod
    def _clean_credential(cls, value: object) -> object:
        if isinstance(value, str):
            return strip_control_chars(value)
        return value


def _serialize_operator(op: OperatorStatus) -> OperatorResponse:
    return OperatorResponse(
        provider=op.provider,
        label=op.label,
        connected=op.connected,
        mode=op.mode,
    )


def _require_valid_provider(raw_provider: str) -> str:
    provider = normalize_provider(raw_provider)
    if provider is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Unknown operator",
        )
    return provider


@router.get("", response_model=list[OperatorResponse])
async def get_operators(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> list[OperatorResponse]:
    """List supported food-delivery operators and connection status."""
    operators = await list_operators(user.numeric_user_id)
    return [_serialize_operator(op) for op in operators]


@router.post(
    "/{provider}/connect",
    response_model=OperatorResponse,
    dependencies=[Depends(require_csrf_protection)],
)
async def post_operator_connect(
    provider: str,
    body: OperatorConnectRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> OperatorResponse:
    """Connect an operator using a mock credential (encrypted at rest)."""
    normalized = _require_valid_provider(provider)
    op = await connect_operator_mock(
        user.numeric_user_id,
        normalized,
        body.credential,
    )
    return _serialize_operator(op)


@router.delete(
    "/{provider}/connect",
    response_model=OperatorResponse,
    dependencies=[Depends(require_csrf_protection)],
)
async def delete_operator_connect(
    provider: str,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> OperatorResponse:
    """Disconnect an operator for the authenticated user."""
    normalized = _require_valid_provider(provider)
    op = await disconnect_operator(user.numeric_user_id, normalized)
    return _serialize_operator(op)
