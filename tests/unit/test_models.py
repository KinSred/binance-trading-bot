from sqlalchemy import inspect

from app.db.base import Base
from app.models.market import Candle


def test_model_metadata_load():
    assert Base.metadata is not None
    # Verify tables exist in metadata
    tables = Base.metadata.tables.keys()
    assert "candles" in tables
    assert "orders" in tables
    assert "strategy_candidates" in tables
    assert "kill_switch_events" in tables


def test_candle_has_unique_constraint():
    # We inspect the unique constraints on the Candle model
    mapper = inspect(Candle)
    table = mapper.local_table

    unique_constraints = [c for c in table.constraints if type(c).__name__ == "UniqueConstraint"]
    assert len(unique_constraints) > 0

    # Check if our expected columns are in the constraint
    cols_in_constraint = [col.name for col in unique_constraints[0].columns]
    assert "symbol" in cols_in_constraint
    assert "timeframe" in cols_in_constraint
    assert "close_time" in cols_in_constraint


def test_decimal_fields_are_numeric():
    mapper = inspect(Candle)
    table = mapper.local_table

    open_col = table.c.open
    close_col = table.c.close

    # Check that they use Numeric and not Float
    assert type(open_col.type).__name__ == "Numeric"
    assert type(close_col.type).__name__ == "Numeric"
