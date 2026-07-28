import enum
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.core.canonical_hasher import generate_canonical_hash


class MyEnum(enum.Enum):
    A = "a"

def test_type_collisions():
    h1 = generate_canonical_hash("1.25", domain_type="Test", schema_version="1")
    h2 = generate_canonical_hash(Decimal("1.25"), domain_type="Test", schema_version="1")
    assert h1 != h2

def test_decimal_normalization():
    # Negative zero
    h1 = generate_canonical_hash(Decimal("-0.0"), domain_type="Test", schema_version="1")
    h2 = generate_canonical_hash(Decimal("0"), domain_type="Test", schema_version="1")
    assert h1 == h2
    
    # Trailing zeros
    h3 = generate_canonical_hash(Decimal("1.2500"), domain_type="Test", schema_version="1")
    h4 = generate_canonical_hash(Decimal("1.25"), domain_type="Test", schema_version="1")
    assert h3 == h4
    
    # Scientific notation
    h5 = generate_canonical_hash(Decimal("1E2"), domain_type="Test", schema_version="1")
    h6 = generate_canonical_hash(Decimal("100"), domain_type="Test", schema_version="1")
    assert h5 == h6

def test_invalid_types():
    with pytest.raises(TypeError):
        generate_canonical_hash(1.25, domain_type="Test", schema_version="1")
        
    with pytest.raises(TypeError):
        generate_canonical_hash(set([1, 2]), domain_type="Test", schema_version="1")
        
    with pytest.raises(TypeError):
        generate_canonical_hash(datetime(2023, 1, 1), domain_type="Test", schema_version="1")

    with pytest.raises(ValueError):
        generate_canonical_hash(Decimal("Infinity"), domain_type="Test", schema_version="1")

def test_schema_versions_and_domains():
    h1 = generate_canonical_hash({"a": 1}, domain_type="T1", schema_version="1")
    h2 = generate_canonical_hash({"a": 1}, domain_type="T2", schema_version="1")
    assert h1 != h2
    
    h3 = generate_canonical_hash({"a": 1}, domain_type="T1", schema_version="2")
    assert h1 != h3

def test_dictionary_sorting():
    h1 = generate_canonical_hash({"a": 1, "b": 2}, domain_type="T", schema_version="1")
    h2 = generate_canonical_hash({"b": 2, "a": 1}, domain_type="T", schema_version="1")
    assert h1 == h2

def test_list_order():
    h1 = generate_canonical_hash([1, 2], domain_type="T", schema_version="1")
    h2 = generate_canonical_hash([2, 1], domain_type="T", schema_version="1")
    assert h1 != h2

def test_datetime_normalization():
    # Same instant, different timezones
    tz_plus_1 = timezone(timedelta(hours=1))
    dt1 = datetime(2023, 1, 1, 12, 0, 0, tzinfo=UTC)
    dt2 = datetime(2023, 1, 1, 13, 0, 0, tzinfo=tz_plus_1)
    
    h1 = generate_canonical_hash(dt1, domain_type="T", schema_version="1")
    h2 = generate_canonical_hash(dt2, domain_type="T", schema_version="1")
    assert h1 == h2
