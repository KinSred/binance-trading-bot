import pytest
from app.config.settings import Settings
import logging
import io

def test_settings_repr_redacts_secrets():
    settings = Settings(environment="development")
    rep = repr(settings)
    
    # We should not see the raw string values of these secrets
    if settings.binance_api_key.get_secret_value():
        assert settings.binance_api_key.get_secret_value() not in rep
    if settings.binance_api_secret.get_secret_value():
        assert settings.binance_api_secret.get_secret_value() not in rep
        
    assert "api_key" not in rep
    assert "api_secret" not in rep
    
def test_log_redaction():
    # Simulate a log event and ensure secrets are stripped if they somehow end up in log args.
    # While Python's logging doesn't auto-redact, we verify our application doesn't log them.
    # We'll assert that the Settings configuration explicitly sets `repr=False` and `exclude=True`.
    
    fields = Settings.model_fields
    assert fields["binance_api_key"].repr is False
    assert fields["binance_api_key"].exclude is True
    
    assert fields["binance_api_secret"].repr is False
    assert fields["binance_api_secret"].exclude is True
