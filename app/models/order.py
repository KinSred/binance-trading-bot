from datetime import UTC, datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import UUID

from app.db.base import Base


class Order(Base):
    __tablename__ = "orders"
    id = Column(Integer, primary_key=True, index=True)
    internal_order_id = Column(String(100), unique=True, index=True, nullable=False)
    exchange = Column(String(50), default="binance_testnet")
    exchange_order_id = Column(String(100), index=True, nullable=True)
    client_order_id = Column(String(100), unique=True, index=True, nullable=False)
    proposal_id = Column(UUID(as_uuid=True), ForeignKey("trade_proposals.id"), nullable=True)
    symbol = Column(String(20), index=True, nullable=False)
    side = Column(String(10), nullable=False)
    type = Column(String(20), nullable=False)
    time_in_force = Column(String(20), nullable=True)
    requested_quantity = Column(Numeric(20, 8), nullable=False)
    executed_quantity = Column(Numeric(20, 8), default=0)
    requested_price = Column(Numeric(20, 8), nullable=True)
    average_fill_price = Column(Numeric(20, 8), nullable=True)
    status = Column(String(30), nullable=False, default="NEW")
    last_exchange_update_time = Column(DateTime(timezone=True), nullable=True)
    reconciliation_status = Column(String(50), nullable=True)
    failure_code = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )


class OrderEvent(Base):
    __tablename__ = "order_events"
    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    status = Column(String(30), nullable=False)
    message = Column(String(200), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class Fill(Base):
    __tablename__ = "fills"
    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    exchange_trade_id = Column(String(100), nullable=False, unique=True)
    price = Column(Numeric(20, 8), nullable=False)
    quantity = Column(Numeric(20, 8), nullable=False)
    commission = Column(Numeric(20, 8), nullable=True)
    commission_asset = Column(String(20), nullable=True)
    fill_time = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class Position(Base):
    __tablename__ = "positions"
    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String(20), index=True, nullable=False)
    side = Column(String(10), nullable=False)
    quantity = Column(Numeric(20, 8), nullable=False)
    entry_price = Column(Numeric(20, 8), nullable=False)
    unrealized_pnl = Column(Numeric(20, 8), nullable=True)
    status = Column(String(30), nullable=False, default="OPEN")
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )
