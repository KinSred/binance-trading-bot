from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader
from pydantic import BaseModel

# In a real production system, this would be a proper JWT or OAuth2 implementation.
# For Phase 5A, we extract the operator identity from secure headers
# rather than from the request body or a hardcoded stub.

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=True)
operator_id_header = APIKeyHeader(name="X-Operator-Id", auto_error=True)
operator_roles_header = APIKeyHeader(name="X-Operator-Roles", auto_error=True)

class OperatorContext(BaseModel):
    operator_id: str
    roles: list[str]

def get_current_operator(
    api_key: str = Security(api_key_header),
    operator_id: str = Security(operator_id_header),
    roles_str: str = Security(operator_roles_header)
) -> OperatorContext:
    from app.config.settings import settings
    
    if api_key != settings.secret_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API Key",
        )
        
    roles = [r.strip() for r in roles_str.split(",") if r.strip()]
    
    if not operator_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing operator identity",
        )
        
    return OperatorContext(operator_id=operator_id, roles=roles)
