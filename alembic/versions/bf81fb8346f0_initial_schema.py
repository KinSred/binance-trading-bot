"""Initial schema

Revision ID: bf81fb8346f0
Revises: 
Create Date: 2026-07-22 19:52:30.000000

"""
import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = 'bf81fb8346f0'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # market_snapshots
    op.create_table(
        'market_snapshots',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('symbol', sa.String(length=20), nullable=False),
        sa.Column('snapshot_time', sa.DateTime(timezone=True), nullable=False),
        sa.Column('current_price', sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column('spread', sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column('volatility', sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_market_snapshots_id'), 'market_snapshots', ['id'], unique=False)
    op.create_index(op.f('ix_market_snapshots_symbol'), 'market_snapshots', ['symbol'], unique=False)

    # candles
    op.create_table(
        'candles',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('exchange', sa.String(length=50), nullable=True),
        sa.Column('symbol', sa.String(length=20), nullable=False),
        sa.Column('timeframe', sa.String(length=10), nullable=False),
        sa.Column('open_time', sa.DateTime(timezone=True), nullable=False),
        sa.Column('close_time', sa.DateTime(timezone=True), nullable=False),
        sa.Column('open', sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column('high', sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column('low', sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column('close', sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column('volume', sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column('quote_volume', sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column('trade_count', sa.Integer(), nullable=True),
        sa.Column('is_closed', sa.Boolean(), nullable=True),
        sa.Column('source', sa.String(length=20), nullable=True),
        sa.Column('received_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('exchange', 'symbol', 'timeframe', 'close_time', name='uq_candle_exchange_symbol_tf_close')
    )
    op.create_index(op.f('ix_candles_exchange'), 'candles', ['exchange'], unique=False)
    op.create_index(op.f('ix_candles_close_time'), 'candles', ['close_time'], unique=False)
    op.create_index(op.f('ix_candles_id'), 'candles', ['id'], unique=False)
    op.create_index(op.f('ix_candles_symbol'), 'candles', ['symbol'], unique=False)
    op.create_index(op.f('ix_candles_timeframe'), 'candles', ['timeframe'], unique=False)

    # strategy_signals
    op.create_table(
        'strategy_signals',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('strategy_name', sa.String(length=50), nullable=False),
        sa.Column('strategy_version', sa.String(length=20), nullable=False),
        sa.Column('symbol', sa.String(length=20), nullable=False),
        sa.Column('timeframe', sa.String(length=10), nullable=False),
        sa.Column('candle_close_time', sa.DateTime(timezone=True), nullable=False),
        sa.Column('decision', sa.String(length=20), nullable=False),
        sa.Column('market_snapshot_id', sa.Integer(), nullable=True),
        sa.Column('reason_codes', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('strategy_version', 'symbol', 'timeframe', 'candle_close_time', name='uq_strategy_signal')
    )
    op.create_index(op.f('ix_strategy_signals_candle_close_time'), 'strategy_signals', ['candle_close_time'], unique=False)
    op.create_index(op.f('ix_strategy_signals_id'), 'strategy_signals', ['id'], unique=False)
    op.create_index(op.f('ix_strategy_signals_symbol'), 'strategy_signals', ['symbol'], unique=False)

    # ai_reviews
    op.create_table(
        'ai_reviews',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('signal_id', sa.Integer(), nullable=False),
        sa.Column('model_identifier', sa.String(length=100), nullable=False),
        sa.Column('prompt_version', sa.String(length=20), nullable=False),
        sa.Column('schema_version', sa.String(length=20), nullable=False),
        sa.Column('decision', sa.String(length=20), nullable=False),
        sa.Column('confidence', sa.Float(), nullable=False),
        sa.Column('market_regime', sa.String(length=50), nullable=True),
        sa.Column('reason_codes', sa.JSON(), nullable=True),
        sa.Column('warnings', sa.JSON(), nullable=True),
        sa.Column('invalidation_data', sa.JSON(), nullable=True),
        sa.Column('latency_ms', sa.Integer(), nullable=True),
        sa.Column('request_id', sa.String(length=100), nullable=True),
        sa.Column('failure_category', sa.String(length=50), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['signal_id'], ['strategy_signals.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_ai_reviews_id'), 'ai_reviews', ['id'], unique=False)

    # risk_decisions
    op.create_table(
        'risk_decisions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('signal_id', sa.Integer(), nullable=False),
        sa.Column('ai_review_id', sa.Integer(), nullable=True),
        sa.Column('is_approved', sa.Boolean(), nullable=False),
        sa.Column('rejection_reason', sa.String(length=200), nullable=True),
        sa.Column('calculated_quantity', sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column('risk_amount', sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column('risk_percentage', sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['ai_review_id'], ['ai_reviews.id'], ),
        sa.ForeignKeyConstraint(['signal_id'], ['strategy_signals.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_risk_decisions_id'), 'risk_decisions', ['id'], unique=False)

    # trade_proposals
    op.create_table(
        'trade_proposals',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('signal_id', sa.Integer(), nullable=True),
        sa.Column('ai_review_id', sa.Integer(), nullable=True),
        sa.Column('idempotency_key', sa.String(length=100), nullable=False),
        sa.Column('status', sa.String(length=30), nullable=True),
        sa.Column('symbol', sa.String(length=20), nullable=False),
        sa.Column('side', sa.String(length=10), nullable=False),
        sa.Column('entry_estimate', sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column('stop_price', sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column('take_profit', sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column('quantity', sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column('position_value', sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column('risk_amount', sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column('risk_percentage', sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column('reward_risk', sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('rejection_reason', sa.String(length=200), nullable=True),
        sa.Column('approval_metadata', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['ai_review_id'], ['ai_reviews.id'], ),
        sa.ForeignKeyConstraint(['signal_id'], ['strategy_signals.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_trade_proposals_id'), 'trade_proposals', ['id'], unique=False)
    op.create_index(op.f('ix_trade_proposals_idempotency_key'), 'trade_proposals', ['idempotency_key'], unique=True)
    op.create_index(op.f('ix_trade_proposals_symbol'), 'trade_proposals', ['symbol'], unique=False)

    # orders
    op.create_table(
        'orders',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('internal_order_id', sa.String(length=100), nullable=False),
        sa.Column('exchange', sa.String(length=50), nullable=True),
        sa.Column('exchange_order_id', sa.String(length=100), nullable=True),
        sa.Column('client_order_id', sa.String(length=100), nullable=False),
        sa.Column('proposal_id', sa.Integer(), nullable=True),
        sa.Column('symbol', sa.String(length=20), nullable=False),
        sa.Column('side', sa.String(length=10), nullable=False),
        sa.Column('type', sa.String(length=20), nullable=False),
        sa.Column('time_in_force', sa.String(length=20), nullable=True),
        sa.Column('requested_quantity', sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column('executed_quantity', sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column('requested_price', sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column('average_fill_price', sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column('status', sa.String(length=30), nullable=False),
        sa.Column('last_exchange_update_time', sa.DateTime(timezone=True), nullable=True),
        sa.Column('reconciliation_status', sa.String(length=50), nullable=True),
        sa.Column('failure_code', sa.String(length=100), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['proposal_id'], ['trade_proposals.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_orders_client_order_id'), 'orders', ['client_order_id'], unique=True)
    op.create_index(op.f('ix_orders_exchange_order_id'), 'orders', ['exchange_order_id'], unique=False)
    op.create_index(op.f('ix_orders_id'), 'orders', ['id'], unique=False)
    op.create_index(op.f('ix_orders_internal_order_id'), 'orders', ['internal_order_id'], unique=True)
    op.create_index(op.f('ix_orders_symbol'), 'orders', ['symbol'], unique=False)

    # order_events
    op.create_table(
        'order_events',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('order_id', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=30), nullable=False),
        sa.Column('message', sa.String(length=200), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['order_id'], ['orders.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_order_events_id'), 'order_events', ['id'], unique=False)

    # fills
    op.create_table(
        'fills',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('order_id', sa.Integer(), nullable=False),
        sa.Column('exchange_trade_id', sa.String(length=100), nullable=False),
        sa.Column('price', sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column('quantity', sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column('commission', sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column('commission_asset', sa.String(length=20), nullable=True),
        sa.Column('fill_time', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['order_id'], ['orders.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('exchange_trade_id')
    )
    op.create_index(op.f('ix_fills_id'), 'fills', ['id'], unique=False)

    # positions
    op.create_table(
        'positions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('symbol', sa.String(length=20), nullable=False),
        sa.Column('side', sa.String(length=10), nullable=False),
        sa.Column('quantity', sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column('entry_price', sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column('unrealized_pnl', sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column('status', sa.String(length=30), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_positions_id'), 'positions', ['id'], unique=False)
    op.create_index(op.f('ix_positions_symbol'), 'positions', ['symbol'], unique=False)

    # balance_snapshots
    op.create_table(
        'balance_snapshots',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('asset', sa.String(length=20), nullable=False),
        sa.Column('free', sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column('locked', sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column('snapshot_time', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_balance_snapshots_asset'), 'balance_snapshots', ['asset'], unique=False)
    op.create_index(op.f('ix_balance_snapshots_id'), 'balance_snapshots', ['id'], unique=False)

    # bot_states
    op.create_table(
        'bot_states',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('is_paused', sa.Boolean(), nullable=True),
        sa.Column('is_kill_switch_active', sa.Boolean(), nullable=True),
        sa.Column('last_reconciliation_time', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_bot_states_id'), 'bot_states', ['id'], unique=False)

    # daily_risk_states
    op.create_table(
        'daily_risk_states',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('date', sa.String(length=10), nullable=False),
        sa.Column('start_equity', sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column('current_equity', sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column('is_locked', sa.Boolean(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_daily_risk_states_date'), 'daily_risk_states', ['date'], unique=True)
    op.create_index(op.f('ix_daily_risk_states_id'), 'daily_risk_states', ['id'], unique=False)

    # kill_switch_events
    op.create_table(
        'kill_switch_events',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('reason', sa.String(length=200), nullable=False),
        sa.Column('source', sa.String(length=50), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_kill_switch_events_id'), 'kill_switch_events', ['id'], unique=False)

    # audit_events
    op.create_table(
        'audit_events',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('action', sa.String(length=50), nullable=False),
        sa.Column('user_id', sa.String(length=100), nullable=True),
        sa.Column('details', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_audit_events_id'), 'audit_events', ['id'], unique=False)

    # system_alerts
    op.create_table(
        'system_alerts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('severity', sa.String(length=20), nullable=False),
        sa.Column('message', sa.String(length=500), nullable=False),
        sa.Column('details', sa.JSON(), nullable=True),
        sa.Column('is_resolved', sa.Boolean(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_system_alerts_id'), 'system_alerts', ['id'], unique=False)


def downgrade() -> None:
    op.drop_table('fills')
    op.drop_table('order_events')
    op.drop_table('orders')
    op.drop_table('trade_proposals')
    op.drop_table('kill_switch_events')
    op.drop_table('risk_decisions')
    op.drop_table('ai_reviews')
    op.drop_table('strategy_signals')
    op.drop_table('daily_risk_states')
    op.drop_table('bot_states')
    op.drop_table('balance_snapshots')
    op.drop_table('positions')
    op.drop_table('audit_events')
    op.drop_table('system_alerts')
    op.drop_table('candles')
    op.drop_table('market_snapshots')
