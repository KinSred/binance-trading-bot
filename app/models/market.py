from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Column, DateTime, Integer, Numeric, String, UniqueConstraint

from app.db.base import Base


class Candle(Base):
    __tablename__ = "candles"
    id = Column(Integer, primary_key=True, index=True)
    exchange = Column(String(50), index=True, default="binance_testnet")
    symbol = Column(String(20), index=True, nullable=False)
    timeframe = Column(String(10), index=True, nullable=False)
    open_time = Column(DateTime(timezone=True), nullable=False)
    close_time = Column(DateTime(timezone=True), index=True, nullable=False)
    open = Column(Numeric(20, 8), nullable=False)
    high = Column(Numeric(20, 8), nullable=False)
    low = Column(Numeric(20, 8), nullable=False)
    close = Column(Numeric(20, 8), nullable=False)
    volume = Column(Numeric(20, 8), nullable=False)
    quote_volume = Column(Numeric(20, 8), nullable=True)
    trade_count = Column(Integer, nullable=True)
    is_closed = Column(Boolean, default=True)
    source = Column(String(20), default="binance")
    received_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))

    __table_args__ = (
        UniqueConstraint('exchange', 'symbol', 'timeframe', 'close_time', name='uq_candle_exchange_symbol_tf_close'),
    )


import uuid

from sqlalchemy import JSON, Boolean, Column, DateTime, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column


class MarketSnapshot(Base):
    __tablename__ = "market_snapshots"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    exchange: Mapped[str] = mapped_column(String(50), nullable=False)
    symbol: Mapped[str] = mapped_column(String(20), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(10), nullable=False)
    candle_close_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    indicator_version: Mapped[str] = mapped_column(String(20), nullable=False)
    
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_candle_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    calculation_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    
    close: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    volume: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    ema20: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    ema50: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    rsi14: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    atr14: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    volume_sma20: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    
    warmup_complete: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    data_quality_flags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))

    __table_args__ = (
        UniqueConstraint(
            'exchange', 'symbol', 'timeframe', 'candle_close_time', 'indicator_version', 'calculation_revision',
            name='uq_market_snapshot_revision'
        ),
    )
