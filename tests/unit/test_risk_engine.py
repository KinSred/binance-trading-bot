import uuid
from datetime import UTC, datetime
from decimal import Decimal

from app.ai.schemas import AIReviewerOutput, AIReviewVerdict
from app.models.bot import BotState, DailyRiskState
from app.models.risk import ExchangeRuleSnapshot, MarketExecutionContext, PortfolioSnapshot
from app.risk.engine import RiskEngine
from app.risk.schemas import ReviewedSignalContext
from app.strategy.schemas import CandidateAction, StrategyCandidateDTO


def test_risk_engine_bot_paused():
    engine = RiskEngine()
    context = ReviewedSignalContext(
        candidate=StrategyCandidateDTO(
            id=uuid.uuid4(),
            market_snapshot_id=uuid.uuid4(),
            action=CandidateAction.ENTER_LONG,
            reasons=[],
            strategy_version="1",
            strategy_config_hash="h",
            input_hash="h",
            supersedes_candidate_id=None,
            confidence=0.9,
            created_at=datetime.now(UTC)
        ),
        ai_output=AIReviewerOutput(
            verdict=AIReviewVerdict.CONFIRM,
            confidence=0.9,
            reasoning=[],
            market_regime="trend",
            warnings=[]
        ),
        portfolio=PortfolioSnapshot(
            account_reference="test",
            starting_equity=Decimal("1000"),
            current_equity=Decimal("1000"),
            peak_equity=Decimal("1000"),
            realized_pnl=Decimal("0"),
            unrealized_pnl=Decimal("0")
        ),
        exchange_rules=ExchangeRuleSnapshot(
            exchange="binance_testnet",
            symbol="BTCUSDT",
            tradable_status="TRADING"
        ),
        daily_state=DailyRiskState(account_reference="test", exchange="b", trading_day_utc="2026-07-22"),
        bot_state=BotState(paused=True),
        market_context=MarketExecutionContext(payload={"close": "100.0", "atr14": "1.3333"}, context_hash="h")
    )
    
    result = engine.evaluate(context)
    assert result.is_approved is False
    assert result.rejection_reason == "Bot is paused"


def test_risk_engine_daily_drawdown():
    engine = RiskEngine(max_daily_loss_pct=Decimal("0.05"))
    context = ReviewedSignalContext(
        candidate=StrategyCandidateDTO(
            id=uuid.uuid4(),
            market_snapshot_id=uuid.uuid4(),
            action=CandidateAction.ENTER_LONG,
            reasons=[],
            strategy_version="1",
            strategy_config_hash="h",
            input_hash="h",
            supersedes_candidate_id=None,
            confidence=0.9,
            created_at=datetime.now(UTC)
        ),
        ai_output=AIReviewerOutput(
            verdict=AIReviewVerdict.CONFIRM,
            confidence=0.9,
            reasoning=[],
            market_regime="trend",
            warnings=[]
        ),
        portfolio=PortfolioSnapshot(
            account_reference="test",
            starting_equity=Decimal("1000"),
            current_equity=Decimal("940"),
            peak_equity=Decimal("1000"),
            realized_pnl=Decimal("-60"), # -6% drawdown
            unrealized_pnl=Decimal("0")
        ),
        exchange_rules=ExchangeRuleSnapshot(
            exchange="binance_testnet",
            symbol="BTCUSDT",
            tradable_status="TRADING"
        ),
        daily_state=DailyRiskState(account_reference="test", exchange="b", trading_day_utc="2026-07-22"),
        bot_state=BotState(paused=False),
        market_context=MarketExecutionContext(payload={"close": "100.0", "atr14": "1.3333"}, context_hash="h")
    )
    
    result = engine.evaluate(context)
    assert result.is_approved is False
    assert result.rejection_reason == "Max daily loss exceeded (Daily Lock)"


def test_risk_engine_success():
    engine = RiskEngine(max_risk_per_trade_pct=Decimal("1.0"), stop_atr_multiplier=Decimal("1.5"))
    context = ReviewedSignalContext(
        candidate=StrategyCandidateDTO(
            id=uuid.uuid4(),
            market_snapshot_id=uuid.uuid4(),
            action=CandidateAction.ENTER_LONG,
            reasons=[],
            strategy_version="1",
            strategy_config_hash="h",
            input_hash="h",
            supersedes_candidate_id=None,
            confidence=0.9,
            created_at=datetime.now(UTC)
        ),
        ai_output=AIReviewerOutput(
            verdict=AIReviewVerdict.CONFIRM,
            confidence=0.9,
            reasoning=[],
            market_regime="trend",
            warnings=[]
        ),
        portfolio=PortfolioSnapshot(
            account_reference="test",
            starting_equity=Decimal("1000"),
            current_equity=Decimal("1000"),
            peak_equity=Decimal("1000"),
            realized_pnl=Decimal("0"),
            unrealized_pnl=Decimal("0")
        ),
        exchange_rules=ExchangeRuleSnapshot(
            exchange="binance_testnet",
            symbol="BTCUSDT",
            tradable_status="TRADING",
            limit_quantity_step=Decimal("0.1"),
            minimum_quantity=Decimal("0.1"),
            minimum_notional=Decimal("10")
        ),
        daily_state=DailyRiskState(account_reference="test", exchange="b", trading_day_utc="2026-07-22"),
        bot_state=BotState(paused=False),
        market_context=MarketExecutionContext(payload={"close": "100.0", "atr14": "1.3333"}, context_hash="h")
    )
    
    result = engine.evaluate(context)
    assert result.is_approved is True
    
    # 1% risk of 1000 equity = 10 USD risk (since we set max_risk_per_trade_pct=1.0 above for the test)
    # Stop loss = 100 - (1.3333 * 1.5) = 100 - 2.0 = 98. Risk per unit = 2 USD
    # Target quantity = 10 / 2 = 5 units
    
    assert result.adjusted_quantity == Decimal("5.0")
    assert round(result.stop_loss_price, 4) == Decimal("98.0000")
    assert round(result.take_profit_price, 4) == Decimal("103.9999") 
    assert round(result.risk_amount, 4) == Decimal("9.9998")

def test_risk_engine_invalid_equity():
    engine = RiskEngine()
    context = ReviewedSignalContext(
        candidate=StrategyCandidateDTO(
            id=uuid.uuid4(), market_snapshot_id=uuid.uuid4(), action=CandidateAction.ENTER_LONG,
            reasons=[], strategy_version="1", strategy_config_hash="h", input_hash="h",
            supersedes_candidate_id=None, confidence=0.9, created_at=datetime.now(UTC)
        ),
        ai_output=AIReviewerOutput(verdict=AIReviewVerdict.CONFIRM, confidence=0.9, reasoning=[], market_regime="trend", warnings=[]),
        portfolio=PortfolioSnapshot(account_reference="test", starting_equity=Decimal("0"), current_equity=Decimal("0"), peak_equity=Decimal("0"), realized_pnl=Decimal("0"), unrealized_pnl=Decimal("0")),
        exchange_rules=ExchangeRuleSnapshot(exchange="binance_testnet", symbol="BTCUSDT", tradable_status="TRADING"),
        daily_state=DailyRiskState(account_reference="test", exchange="b", trading_day_utc="2026-07-22"),
        bot_state=BotState(paused=False),
        market_context=MarketExecutionContext(payload={"close": "100.0", "atr14": "1.3333"}, context_hash="h")
    )
    result = engine.evaluate(context)
    assert result.is_approved is False
    assert result.rejection_reason == "Invalid starting equity (<= 0)"

    context.portfolio.starting_equity = Decimal("1000")
    result = engine.evaluate(context)
    assert result.is_approved is False
    assert result.rejection_reason == "Invalid peak equity (<= 0)"

def test_risk_engine_market_not_trading():
    engine = RiskEngine()
    context = ReviewedSignalContext(
        candidate=StrategyCandidateDTO(
            id=uuid.uuid4(), market_snapshot_id=uuid.uuid4(), action=CandidateAction.ENTER_LONG,
            reasons=[], strategy_version="1", strategy_config_hash="h", input_hash="h",
            supersedes_candidate_id=None, confidence=0.9, created_at=datetime.now(UTC)
        ),
        ai_output=AIReviewerOutput(verdict=AIReviewVerdict.CONFIRM, confidence=0.9, reasoning=[], market_regime="trend", warnings=[]),
        portfolio=PortfolioSnapshot(account_reference="test", starting_equity=Decimal("1000"), current_equity=Decimal("1000"), peak_equity=Decimal("1000"), realized_pnl=Decimal("0"), unrealized_pnl=Decimal("0")),
        exchange_rules=ExchangeRuleSnapshot(exchange="binance_testnet", symbol="BTCUSDT", tradable_status="BREAK"),
        daily_state=DailyRiskState(account_reference="test", exchange="b", trading_day_utc="2026-07-22"),
        bot_state=BotState(paused=False),
        market_context=MarketExecutionContext(payload={"close": "100.0", "atr14": "1.3333"}, context_hash="h")
    )
    result = engine.evaluate(context)
    assert result.is_approved is False
    assert result.rejection_reason == "Market is not in TRADING state"

def test_risk_engine_action_not_long():
    engine = RiskEngine()
    context = ReviewedSignalContext(
        candidate=StrategyCandidateDTO(
            id=uuid.uuid4(), market_snapshot_id=uuid.uuid4(), action=CandidateAction.HOLD,
            reasons=[], strategy_version="1", strategy_config_hash="h", input_hash="h",
            supersedes_candidate_id=None, confidence=0.9, created_at=datetime.now(UTC)
        ),
        ai_output=AIReviewerOutput(verdict=AIReviewVerdict.CONFIRM, confidence=0.9, reasoning=[], market_regime="trend", warnings=[]),
        portfolio=PortfolioSnapshot(account_reference="test", starting_equity=Decimal("1000"), current_equity=Decimal("1000"), peak_equity=Decimal("1000"), realized_pnl=Decimal("0"), unrealized_pnl=Decimal("0")),
        exchange_rules=ExchangeRuleSnapshot(exchange="binance_testnet", symbol="BTCUSDT", tradable_status="TRADING"),
        daily_state=DailyRiskState(account_reference="test", exchange="b", trading_day_utc="2026-07-22"),
        bot_state=BotState(paused=False),
        market_context=MarketExecutionContext(payload={"close": "100.0", "atr14": "1.3333"}, context_hash="h")
    )
    result = engine.evaluate(context)
    assert result.is_approved is False
    assert result.rejection_reason == "Only ENTER_LONG generates trade proposals"

def test_risk_engine_missing_entry_price():
    engine = RiskEngine()
    context = ReviewedSignalContext(
        candidate=StrategyCandidateDTO(
            id=uuid.uuid4(), market_snapshot_id=uuid.uuid4(), action=CandidateAction.ENTER_LONG,
            reasons=[], strategy_version="1", strategy_config_hash="h", input_hash="h",
            supersedes_candidate_id=None, confidence=0.9, created_at=datetime.now(UTC)
        ),
        ai_output=AIReviewerOutput(verdict=AIReviewVerdict.CONFIRM, confidence=0.9, reasoning=[], market_regime="trend", warnings=[]),
        portfolio=PortfolioSnapshot(account_reference="test", starting_equity=Decimal("1000"), current_equity=Decimal("1000"), peak_equity=Decimal("1000"), realized_pnl=Decimal("0"), unrealized_pnl=Decimal("0")),
        exchange_rules=ExchangeRuleSnapshot(exchange="binance_testnet", symbol="BTCUSDT", tradable_status="TRADING"),
        daily_state=DailyRiskState(account_reference="test", exchange="b", trading_day_utc="2026-07-22"),
        bot_state=BotState(paused=False),
        market_context=MarketExecutionContext(payload={"atr14": "1.3333"}, context_hash="h")
    )
    result = engine.evaluate(context)
    assert result.is_approved is False
    assert result.rejection_reason == "Missing entry price in market context"

    context.market_context.payload = {"close": "0", "atr14": "1.3333"}
    result = engine.evaluate(context)
    assert result.is_approved is False
    assert result.rejection_reason == "Invalid entry price"

def test_risk_engine_missing_atr():
    engine = RiskEngine()
    context = ReviewedSignalContext(
        candidate=StrategyCandidateDTO(
            id=uuid.uuid4(), market_snapshot_id=uuid.uuid4(), action=CandidateAction.ENTER_LONG,
            reasons=[], strategy_version="1", strategy_config_hash="h", input_hash="h",
            supersedes_candidate_id=None, confidence=0.9, created_at=datetime.now(UTC)
        ),
        ai_output=AIReviewerOutput(verdict=AIReviewVerdict.CONFIRM, confidence=0.9, reasoning=[], market_regime="trend", warnings=[]),
        portfolio=PortfolioSnapshot(account_reference="test", starting_equity=Decimal("1000"), current_equity=Decimal("1000"), peak_equity=Decimal("1000"), realized_pnl=Decimal("0"), unrealized_pnl=Decimal("0")),
        exchange_rules=ExchangeRuleSnapshot(exchange="binance_testnet", symbol="BTCUSDT", tradable_status="TRADING"),
        daily_state=DailyRiskState(account_reference="test", exchange="b", trading_day_utc="2026-07-22"),
        bot_state=BotState(paused=False),
        market_context=MarketExecutionContext(payload={"close": "100.0"}, context_hash="h")
    )
    result = engine.evaluate(context)
    assert result.is_approved is False
    assert result.rejection_reason == "Missing ATR in market context for stop loss"
    
    context.market_context.payload = {"close": "100.0", "atr14": "-1.0"}
    result = engine.evaluate(context)
    assert result.is_approved is False
    assert result.rejection_reason == "Invalid ATR for stop loss"

def test_risk_engine_stop_loss_below_zero():
    engine = RiskEngine(stop_atr_multiplier=Decimal("10.0"))
    context = ReviewedSignalContext(
        candidate=StrategyCandidateDTO(
            id=uuid.uuid4(), market_snapshot_id=uuid.uuid4(), action=CandidateAction.ENTER_LONG,
            reasons=[], strategy_version="1", strategy_config_hash="h", input_hash="h",
            supersedes_candidate_id=None, confidence=0.9, created_at=datetime.now(UTC)
        ),
        ai_output=AIReviewerOutput(verdict=AIReviewVerdict.CONFIRM, confidence=0.9, reasoning=[], market_regime="trend", warnings=[]),
        portfolio=PortfolioSnapshot(account_reference="test", starting_equity=Decimal("1000"), current_equity=Decimal("1000"), peak_equity=Decimal("1000"), realized_pnl=Decimal("0"), unrealized_pnl=Decimal("0")),
        exchange_rules=ExchangeRuleSnapshot(exchange="binance_testnet", symbol="BTCUSDT", tradable_status="TRADING"),
        daily_state=DailyRiskState(account_reference="test", exchange="b", trading_day_utc="2026-07-22"),
        bot_state=BotState(paused=False),
        market_context=MarketExecutionContext(payload={"close": "10.0", "atr14": "2.0"}, context_hash="h")
    )
    result = engine.evaluate(context)
    assert result.is_approved is False
    assert result.rejection_reason == "Stop loss calculated below zero"

def test_risk_engine_min_qty_and_notional():
    engine = RiskEngine(max_risk_per_trade_pct=Decimal("0.01"), stop_atr_multiplier=Decimal("1.0"))
    context = ReviewedSignalContext(
        candidate=StrategyCandidateDTO(
            id=uuid.uuid4(), market_snapshot_id=uuid.uuid4(), action=CandidateAction.ENTER_LONG,
            reasons=[], strategy_version="1", strategy_config_hash="h", input_hash="h",
            supersedes_candidate_id=None, confidence=0.9, created_at=datetime.now(UTC)
        ),
        ai_output=AIReviewerOutput(verdict=AIReviewVerdict.CONFIRM, confidence=0.9, reasoning=[], market_regime="trend", warnings=[]),
        portfolio=PortfolioSnapshot(account_reference="test", starting_equity=Decimal("1000"), current_equity=Decimal("1000"), peak_equity=Decimal("1000"), realized_pnl=Decimal("0"), unrealized_pnl=Decimal("0")),
        exchange_rules=ExchangeRuleSnapshot(exchange="binance_testnet", symbol="BTCUSDT", tradable_status="TRADING", minimum_quantity=Decimal("100.0")),
        daily_state=DailyRiskState(account_reference="test", exchange="b", trading_day_utc="2026-07-22"),
        bot_state=BotState(paused=False),
        market_context=MarketExecutionContext(payload={"close": "100.0", "atr14": "1.0"}, context_hash="h")
    )
    result = engine.evaluate(context)
    assert result.is_approved is False
    assert "below minimum 100.0" in result.rejection_reason

    context.exchange_rules.minimum_quantity = Decimal("0")
    context.exchange_rules.minimum_notional = Decimal("100000000.0")
    result = engine.evaluate(context)
    assert result.is_approved is False
    assert "below minimum 100000000.0" in result.rejection_reason

def test_risk_engine_max_total_drawdown_and_hash():
    engine = RiskEngine(max_total_drawdown_pct=Decimal("4.0"), max_daily_loss_pct=Decimal("10.0"))
    assert len(engine.config_hash) == 64  # sha256
    
    context = ReviewedSignalContext(
        candidate=StrategyCandidateDTO(
            id=uuid.uuid4(), market_snapshot_id=uuid.uuid4(), action=CandidateAction.ENTER_LONG,
            reasons=[], strategy_version="1", strategy_config_hash="h", input_hash="h",
            supersedes_candidate_id=None, confidence=0.9, created_at=datetime.now(UTC)
        ),
        ai_output=AIReviewerOutput(verdict=AIReviewVerdict.CONFIRM, confidence=0.9, reasoning=[], market_regime="trend", warnings=[]),
        portfolio=PortfolioSnapshot(account_reference="test", starting_equity=Decimal("1000"), current_equity=Decimal("950"), peak_equity=Decimal("1000"), realized_pnl=Decimal("0"), unrealized_pnl=Decimal("0")),
        exchange_rules=ExchangeRuleSnapshot(exchange="binance_testnet", symbol="BTCUSDT", tradable_status="TRADING"),
        daily_state=DailyRiskState(account_reference="test", exchange="b", trading_day_utc="2026-07-22"),
        bot_state=BotState(paused=False),
        market_context=MarketExecutionContext(payload={"close": "100.0", "atr14": "1.0"}, context_hash="h")
    )
    result = engine.evaluate(context)
    assert result.is_approved is False
    assert result.rejection_reason == "Max total drawdown exceeded (Kill Switch)"

def test_risk_engine_max_qty_and_stop_loss_ge_entry():
    engine = RiskEngine(max_risk_per_trade_pct=Decimal("10.0"), stop_atr_multiplier=Decimal("-0.1")) # negative multiplier makes SL > Entry
    context = ReviewedSignalContext(
        candidate=StrategyCandidateDTO(
            id=uuid.uuid4(), market_snapshot_id=uuid.uuid4(), action=CandidateAction.ENTER_LONG,
            reasons=[], strategy_version="1", strategy_config_hash="h", input_hash="h",
            supersedes_candidate_id=None, confidence=0.9, created_at=datetime.now(UTC)
        ),
        ai_output=AIReviewerOutput(verdict=AIReviewVerdict.CONFIRM, confidence=0.9, reasoning=[], market_regime="trend", warnings=[]),
        portfolio=PortfolioSnapshot(account_reference="test", starting_equity=Decimal("1000"), current_equity=Decimal("1000"), peak_equity=Decimal("1000"), realized_pnl=Decimal("0"), unrealized_pnl=Decimal("0")),
        exchange_rules=ExchangeRuleSnapshot(exchange="binance_testnet", symbol="BTCUSDT", tradable_status="TRADING", maximum_quantity=Decimal("1.0")),
        daily_state=DailyRiskState(account_reference="test", exchange="b", trading_day_utc="2026-07-22"),
        bot_state=BotState(paused=False),
        market_context=MarketExecutionContext(payload={"close": "100.0", "atr14": "1.0"}, context_hash="h")
    )
    result = engine.evaluate(context)
    assert result.is_approved is False
    assert result.rejection_reason == "Calculated stop loss >= entry price"
    
    # Fix stop loss so it calculates properly, but hits max_qty limitation
    engine.stop_atr_multiplier = Decimal("0.1")
    result = engine.evaluate(context)
    assert result.is_approved is True
    assert result.adjusted_quantity == Decimal("1.0") # Bounded by maximum_quantity

