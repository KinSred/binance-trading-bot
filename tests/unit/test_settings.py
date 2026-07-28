import pytest
from pydantic import ValidationError

from app.config.settings import Settings


def test_default_settings():
    settings = Settings()
    assert settings.environment == "development"
    assert settings.live_trading_enabled is False
    assert settings.human_approval_required is True
    assert settings.allow_leverage is False
    assert settings.allow_short is False
    assert "postgres" in settings.sync_database_uri
    assert "postgres" in settings.async_database_uri


def test_risk_percentage_validation():
    with pytest.raises(ValidationError):
        Settings(risk_per_trade_pct=-1.0)

    with pytest.raises(ValidationError):
        Settings(max_daily_loss_pct=-5.0)


def test_drawdown_limit_validation():
    # max_total_drawdown_pct must be > max_daily_loss_pct
    with pytest.raises(
        ValidationError, match="max_total_drawdown_pct must be greater than max_daily_loss_pct"
    ):
        Settings(max_daily_loss_pct=5.0, max_total_drawdown_pct=2.0)


def test_production_mode_validation():
    # execution_mode = PRODUCTION is not permitted in Phase 5A
    with pytest.raises(
        ValidationError, match="PRODUCTION execution mode is not permitted in Phase 5A"
    ):
        Settings(execution_mode="PRODUCTION")

    # live_trading_enabled must be False
    with pytest.raises(
        ValidationError, match="live_trading_enabled must be false in Phase 5A"
    ):
        Settings(live_trading_enabled=True)


def test_secret_not_in_repr():
    settings = Settings(binance_api_secret="SUPER_SECRET_KEY")
    repr_str = repr(settings)
    assert "SUPER_SECRET_KEY" not in repr_str
