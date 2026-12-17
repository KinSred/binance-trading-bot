from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = Field(default="Binance Algorithmic Trading Bot")
    app_version: str = Field(default="1.0.0")
    app_demo_mode: bool = Field(default=True)
    app_host: str = Field(default="127.0.0.1")
    app_port: int = Field(default=8000, ge=1, le=65535)
    demo_initial_equity: float = Field(default=25000.0, gt=0.0)
    demo_auto_tick_seconds: int = Field(default=0, ge=0)

    environment: str = Field(default="development")
    live_trading_enabled: bool = Field(default=False)
    human_approval_required: bool = Field(default=True)
    allow_leverage: bool = Field(default=False)
    allow_short: bool = Field(default=False)

    # Risk limits
    risk_per_trade_pct: float = Field(default=0.25, ge=0.0)
    max_daily_loss_pct: float = Field(default=1.0, ge=0.0)
    max_total_drawdown_pct: float = Field(default=5.0, ge=0.0)
    max_position_value_pct: float = Field(default=10.0, ge=0.0)
    max_open_positions: int = Field(default=1, ge=1)
    stop_atr_multiplier: float = Field(default=1.5, ge=0.0)
    minimum_reward_risk: float = Field(default=1.5, ge=0.0)
    target_reward_risk_ratio: float = Field(default=2.0, ge=0.0)
    max_signal_age_seconds: int = Field(default=60, ge=0)
    max_price_deviation_pct: float = Field(default=0.20, ge=0.0)
    max_spread_pct: float = Field(default=0.10, ge=0.0)
    ai_minimum_confidence: float = Field(default=0.65, ge=0.0, le=1.0)

    # Production security
    acknowledgement_token: str | None = None

    # PostgreSQL
    postgres_user: str = Field(default="postgres")
    postgres_password: str = Field(default="postgres", exclude=True, repr=False)
    postgres_server: str = Field(default="localhost")
    postgres_port: str = Field(default="5432")
    postgres_db: str = Field(default="trading_bot")

    @property
    def sync_database_uri(self) -> str:
        return f"postgresql://{self.postgres_user}:{self.postgres_password}@{self.postgres_server}:{self.postgres_port}/{self.postgres_db}"

    @property
    def async_database_uri(self) -> str:
        return f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}@{self.postgres_server}:{self.postgres_port}/{self.postgres_db}"

    # Redis
    redis_url: str = Field(default="redis://localhost:6379/0")

    # API Keys
    binance_api_key: SecretStr = Field(default=SecretStr(""), exclude=True, repr=False)
    binance_api_secret: SecretStr = Field(default=SecretStr(""), exclude=True, repr=False)
    openai_api_key: SecretStr = Field(default=SecretStr(""), exclude=True, repr=False)

    # Security
    secret_key: str = Field(default="change_this_to_a_random_string_for_production", exclude=True, repr=False)
    algorithm: str = Field(default="HS256")
    access_token_expire_minutes: int = Field(default=1440)

    # Phase 2 Market Data & Phase 5A Execution
    execution_mode: str = Field(default="DISABLED")
    binance_rest_base_url: str = Field(default="https://testnet.binance.vision")
    binance_ws_stream_base_url: str = Field(default="wss://stream.testnet.binance.vision/ws")
    binance_ws_api_base_url: str = Field(default="wss://ws-api.testnet.binance.vision/ws-api/v3")
    
    market_symbols: list[str] = Field(default=["BTCUSDT", "ETHUSDT", "SOLUSDT"])
    market_timeframes: list[str] = Field(default=["15m", "1h", "4h"])
    
    # WebSocket Resilience
    websocket_reconnect_initial_seconds: int = Field(default=1)
    websocket_reconnect_max_seconds: int = Field(default=60)
    websocket_stable_reset_seconds: int = Field(default=120)
    websocket_proactive_reconnect_seconds: int = Field(default=82800)  # 23 hours (Binance disconnects at 24h)
    
    market_data_stale_after_seconds: int = Field(default=300)
    
    # REST Resilience
    rest_connect_timeout_seconds: int = Field(default=10)
    rest_read_timeout_seconds: int = Field(default=10)
    rest_max_retries: int = Field(default=3)
    rest_backoff_initial_seconds: int = Field(default=1)
    
    # Backfill & Gap Repair
    backfill_page_limit: int = Field(default=1000)
    backfill_warmup_multiplier: int = Field(default=5)  # e.g., 5 * max_indicator_period
    gap_repair_interval_seconds: int = Field(default=60)
    
    # Worker
    market_worker_heartbeat_seconds: int = Field(default=10)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8", extra="ignore")

    @model_validator(mode="after")
    def validate_risk_limits(self) -> "Settings":
        if self.max_total_drawdown_pct <= self.max_daily_loss_pct:
            raise ValueError("max_total_drawdown_pct must be greater than max_daily_loss_pct")

        if self.environment == "production":
            if self.live_trading_enabled and not self.acknowledgement_token:
                raise ValueError("production live trading requires an acknowledgement_token")
            
        if self.execution_mode in ["PRODUCTION", "TESTNET_EXECUTION"]:
            raise ValueError(f"{self.execution_mode} execution mode is not permitted in Phase 5A")
            
        if self.live_trading_enabled:
            raise ValueError("live_trading_enabled must be false in Phase 5A")
            
        if self.execution_mode not in ["DISABLED", "VALIDATION_ONLY"]:
            raise ValueError(f"Unknown execution mode: {self.execution_mode}")

        # Enforce testnet endpoints in Phase 5A
        allowed_rest = "https://testnet.binance.vision"
        allowed_ws_stream = "wss://stream.testnet.binance.vision/ws"
        allowed_ws_api = "wss://ws-api.testnet.binance.vision/ws-api/v3"
        
        if self.binance_rest_base_url != allowed_rest:
            raise ValueError(f"Invalid REST endpoint for Phase 5A. Must be exactly {allowed_rest}")
            
        if self.binance_ws_stream_base_url != allowed_ws_stream:
            raise ValueError(f"Invalid WS Stream endpoint for Phase 5A. Must be exactly {allowed_ws_stream}")
            
        if self.binance_ws_api_base_url != allowed_ws_api:
            raise ValueError(f"Invalid WS API endpoint for Phase 5A. Must be exactly {allowed_ws_api}")

        return self


def get_settings() -> Settings:
    return Settings()


settings = get_settings()
