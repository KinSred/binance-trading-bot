import enum
import hashlib
import json
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any


def _normalize_decimal(d: Decimal) -> str:
    if not d.is_finite():
        raise ValueError("Cannot hash non-finite Decimal")
    
    # Normalize removes trailing zeros
    # e.g. Decimal("1.200") -> Decimal("1.2")
    # E.g. Decimal("1.0") -> Decimal("1")
    # E.g. Decimal("1E2") -> Decimal("100")
    
    normalized = d.normalize()
    # Check for negative zero
    if normalized.is_zero():
        normalized = Decimal("0")
        
    return f"{normalized:f}"

def _build_canonical_payload(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        raise TypeError("float is rejected. Use Decimal.")
    if isinstance(value, bytes):
        raise TypeError("bytes is rejected.")
    if isinstance(value, str):
        return value
    
    if isinstance(value, Decimal):
        return {"$decimal": _normalize_decimal(value)}
        
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise TypeError("Naive datetime is rejected.")
        utc_dt = value.astimezone(UTC)
        return {"$datetime": utc_dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")}
        
    if isinstance(value, enum.Enum):
        return {"$enum": value.value}
        
    if isinstance(value, uuid.UUID):
        return {"$uuid": str(value).lower()}
        
    if isinstance(value, (set, frozenset)):
        raise TypeError("set/frozenset are rejected.")
        
    if isinstance(value, (list, tuple)):
        return [_build_canonical_payload(v) for v in value]
        
    if isinstance(value, Mapping):
        return {k: _build_canonical_payload(v) for k, v in sorted(value.items())}
        
    if hasattr(value, "model_dump"):
        # Pydantic model
        return _build_canonical_payload(value.model_dump(mode="json"))

    raise TypeError(f"Unsupported type for canonical hashing: {type(value)}")

def generate_canonical_hash(
    value: Any,
    *,
    domain_type: str,
    schema_version: str,
) -> str:
    """
    Generates a deterministic SHA-256 hash for a typed domain model.
    """
    
    payload = _build_canonical_payload(value)
    
    envelope = {
        "hash_schema_version": schema_version,
        "domain_type": domain_type,
        "payload": payload
    }
    
    json_bytes = json.dumps(envelope, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(json_bytes).hexdigest()
