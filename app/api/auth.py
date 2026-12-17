"""Server-side scoped RBAC authentication for operator and admin endpoints."""

from __future__ import annotations

import hmac

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader
from pydantic import BaseModel

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=True)
operator_id_header = APIKeyHeader(name="X-Operator-Id", auto_error=True)
operator_roles_header = APIKeyHeader(name="X-Operator-Roles", auto_error=False)


class OperatorContext(BaseModel):
    operator_id: str
    roles: list[str]
    auth_scope: str = "scoped_key"


def resolve_server_roles_for_api_key(api_key: str) -> tuple[list[str], str] | None:
    """
    Derive operator roles strictly server-side from the authenticated API key.

    Client-supplied `X-Operator-Roles` headers are NEVER allowed to grant or
    escalate privileges when `APP_DEMO_MODE=false`.

    Precedence:
    1. `risk_manager_api_key` -> ["TRADER", "RISK_MANAGER"]
    2. `trader_api_key`       -> ["TRADER"]
    3. `secret_key` fallback (only when neither scoped key is configured) -> ["TRADER"]
       (Least privilege: cannot engage/reset Kill Switch unless RISK_MANAGER_API_KEY is set.)
    """
    from app.config.settings import settings

    if not api_key:
        return None

    risk_key = settings.risk_manager_api_key.get_secret_value().strip()
    trader_key = settings.trader_api_key.get_secret_value().strip()

    if risk_key and hmac.compare_digest(api_key, risk_key):
        return (["TRADER", "RISK_MANAGER"], "risk_manager_key")

    if trader_key and hmac.compare_digest(api_key, trader_key):
        return (["TRADER"], "trader_key")

    if not risk_key and not trader_key and settings.secret_key and hmac.compare_digest(api_key, settings.secret_key):
        return (["TRADER"], "secret_key_fallback")

    return None


def authenticate_operator(
    api_key: str | None,
    operator_id: str | None,
    requested_roles: str | None = None,
) -> OperatorContext:
    """Validate API key and operator identity, returning server-bounded roles."""
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-API-Key header",
        )

    resolved = resolve_server_roles_for_api_key(api_key)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API Key",
        )

    clean_op_id = (operator_id or "").strip()
    if not clean_op_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing operator identity",
        )

    granted_roles, auth_scope = resolved
    # Client-supplied X-Operator-Roles can never widen server-granted roles.
    # It is ignored for privilege elevation; effective roles remain strictly server-derived.
    _ = requested_roles
    return OperatorContext(operator_id=clean_op_id, roles=granted_roles, auth_scope=auth_scope)


def get_current_operator(
    api_key: str = Security(api_key_header),
    operator_id: str = Security(operator_id_header),
    roles_str: str | None = Security(operator_roles_header),
) -> OperatorContext:
    return authenticate_operator(
        api_key=api_key,
        operator_id=operator_id,
        requested_roles=roles_str,
    )
