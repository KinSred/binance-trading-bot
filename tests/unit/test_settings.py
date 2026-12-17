import pytest
from pydantic import ValidationError

from app.config.settings import Settings


def test_default_settings():
    settings = Settings()
    assert settings.app_name == "EzQuant"
    assert settings.app_version == "1.2.0"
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
    settings = Settings(
        binance_api_secret="SUPER_SECRET_KEY",
        trader_api_key="TRADER_SECRET_TOKEN_XYZ",
        risk_manager_api_key="RISK_SECRET_TOKEN_ABC",
    )
    repr_str = repr(settings)
    assert "SUPER_SECRET_KEY" not in repr_str
    assert "TRADER_SECRET_TOKEN_XYZ" not in repr_str
    assert "RISK_SECRET_TOKEN_ABC" not in repr_str


def test_non_demo_and_production_reject_default_or_short_secret_key():
    # Default demo mode remains frictionless
    demo_cfg = Settings(app_demo_mode=True)
    assert demo_cfg.app_version == "1.2.0"

    # APP_DEMO_MODE=false with default placeholder fails fast
    with pytest.raises(ValidationError, match="secret_key must be replaced"):
        Settings(app_demo_mode=False)

    # APP_DEMO_MODE=false with short (<32 chars) secret fails fast
    with pytest.raises(ValidationError, match="at least 32 characters"):
        Settings(app_demo_mode=False, secret_key="too-short-secret-123")

    # environment=production with default placeholder fails fast even if demo_mode=True
    with pytest.raises(ValidationError, match="secret_key must be replaced"):
        Settings(environment="production")

    # Strong 32+ char secret succeeds
    strong_cfg = Settings(
        app_demo_mode=False,
        secret_key="x9K!mP2qR7vL4nW8zB5tC3yF6hJ0dS1e",
        trader_api_key="trader-key-strong-1234567890",
        risk_manager_api_key="risk-key-strong-0987654321",
    )
    assert strong_cfg.app_demo_mode is False


def test_scoped_operator_keys_must_be_distinct():
    with pytest.raises(ValidationError, match="trader_api_key and risk_manager_api_key must be distinct"):
        Settings(
            trader_api_key="identical-key-value",
            risk_manager_api_key="identical-key-value",
        )
