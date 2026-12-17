import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.models.bot import BotState, DailyRiskState, KillSwitchEvent, KillSwitchState
from app.models.outbox import OutboxEvent
from app.models.risk import RiskDecision
from app.models.system import AuditEvent, SystemAlert
from app.models.trading_workflow import TradeProposal
from app.risk.engine import RiskEngine
from app.risk.schemas import ReviewedSignalContext


class DailyRiskTracker:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_or_create_daily_state(self, account_reference: str, exchange: str) -> DailyRiskState:
        trading_day_utc = datetime.now(UTC).strftime("%Y-%m-%d")
        
        # We use SELECT FOR UPDATE for concurrency if possible, or just select and rely on unique constraints
        stmt = select(DailyRiskState).where(
            DailyRiskState.account_reference == account_reference,
            DailyRiskState.exchange == exchange,
            DailyRiskState.trading_day_utc == trading_day_utc
        ).with_for_update()
        
        result = await self.session.execute(stmt)
        daily_state = result.scalar_one_or_none()
        
        if daily_state is None:
            # Create a new one
            daily_state = DailyRiskState(
                account_reference=account_reference,
                exchange=exchange,
                trading_day_utc=trading_day_utc,
                version=1
            )
            self.session.add(daily_state)
            await self.session.flush() # flush to get ID and lock
            
        return daily_state


class KillSwitchService:
    def __init__(self, session: AsyncSession):
        self.session = session
        
    async def get_bot_state(self) -> BotState:
        stmt = select(BotState).with_for_update()
        result = await self.session.execute(stmt)
        state = result.scalar_one_or_none()
        if not state:
            state = BotState()
            self.session.add(state)
            await self.session.flush()
        return state

    async def get_kill_switch_state(self) -> KillSwitchState:
        stmt = select(KillSwitchState).with_for_update()
        result = await self.session.execute(stmt)
        state = result.scalar_one_or_none()
        if not state:
            state = KillSwitchState()
            self.session.add(state)
            await self.session.flush()
        return state

    async def activate_kill_switch(self, reason: str, operator_id: str, risk_decision_id: uuid.UUID | None = None) -> KillSwitchEvent:
        ks_state = await self.get_kill_switch_state()
        if ks_state.active:
            # Already active
            event = KillSwitchEvent(
                event_type="ACTIVATED_DUPLICATE",
                reason=reason,
                operator_id=operator_id,
                source_risk_decision_id=risk_decision_id
            )
            self.session.add(event)
            return event
            
        ks_state.active = True  # type: ignore[assignment]
        ks_state.version += 1  # type: ignore[assignment]
        
        event = KillSwitchEvent(
            event_type="ACTIVATED",
            reason=reason,
            operator_id=operator_id,
            source_risk_decision_id=risk_decision_id
        )
        self.session.add(event)
        
        audit = AuditEvent(
            action="KILL_SWITCH_ACTIVATED",
            user_id=operator_id,
            details={"reason": reason}
        )
        self.session.add(audit)
        
        alert = SystemAlert(
            severity="CRITICAL",
            message=f"Kill Switch Activated: {reason}"
        )
        self.session.add(alert)
        
        outbox = OutboxEvent(
            aggregate_type="KillSwitch",
            aggregate_id=str(event.id),
            event_type="KillSwitchActivated",
            payload={"reason": reason, "operator": operator_id},
            idempotency_key=f"ks_act_{event.id}"
        )
        self.session.add(outbox)
        
        await self.session.flush()
        return event

    async def reset_kill_switch(self, reason: str, operator_id: str) -> KillSwitchEvent:
        ks_state = await self.get_kill_switch_state()
        if not ks_state.active:
            raise ValueError("Kill Switch is not currently active")
            
        ks_state.active = False  # type: ignore[assignment]
        ks_state.version += 1  # type: ignore[assignment]
        
        event = KillSwitchEvent(
            event_type="RESET",
            reason=reason,
            operator_id=operator_id
        )
        self.session.add(event)
        
        audit = AuditEvent(
            action="KILL_SWITCH_RESET",
            user_id=operator_id,
            details={"reason": reason}
        )
        self.session.add(audit)
        
        outbox = OutboxEvent(
            aggregate_type="KillSwitch",
            aggregate_id=str(event.id),
            event_type="KillSwitchReset",
            payload={"reason": reason, "operator": operator_id},
            idempotency_key=f"ks_reset_{event.id}"
        )
        self.session.add(outbox)
        
        await self.session.flush()
        return event
        
class ApplicationRiskService:
    def __init__(self, session: AsyncSession, engine: RiskEngine):
        self.session = session
        self.engine = engine

    async def process_signal(self, context: ReviewedSignalContext) -> RiskDecision:
        # 1. Run Pure Risk Engine
        eval_result = self.engine.evaluate(context)
        
        # 2. Persist Risk Decision
        resolved_review_id = (
            context.reviewed_signal_id
            if context.reviewed_signal_id is not None
            else (context.ai_output.id if hasattr(context.ai_output, "id") else uuid.uuid4())
        )
        decision = RiskDecision(
            reviewed_signal_id=resolved_review_id,
            portfolio_snapshot_id=context.portfolio.id,
            exchange_rule_snapshot_id=context.exchange_rules.id,
            market_execution_context_hash=context.market_context.context_hash,
            daily_risk_state_id=context.daily_state.id,
            risk_policy_version=self.engine.version,
            risk_config_hash=self.engine.config_hash,
            outcome="ELIGIBLE" if eval_result.is_approved else "REJECTED",
            rejection_reason=eval_result.rejection_reason
        )
        self.session.add(decision)
        await self.session.flush()
        
        # 3. Create Proposal if Approved
        if eval_result.is_approved:
            # Supersede older pending proposals for this signal
            stmt = select(TradeProposal).where(
                TradeProposal.strategy_candidate_id == context.candidate.id,
                TradeProposal.status == "PENDING_APPROVAL"
            ).with_for_update()
            existing_proposals = (await self.session.execute(stmt)).scalars().all()
            for ep in existing_proposals:
                ep.status = "SUPERSEDED"  # type: ignore[assignment]
            
            payload = context.market_context.payload
            entry_price = Decimal(str(payload.get("close", "0")))
            
            proposal = TradeProposal(
                reviewed_signal_id=decision.reviewed_signal_id,
                strategy_candidate_id=context.candidate.id,
                risk_decision_id=decision.id,
                status="PENDING_APPROVAL",
                symbol=context.exchange_rules.symbol,
                side="BUY",
                order_type="MARKET", # Simplified
                quantity=eval_result.adjusted_quantity,
                entry_price=entry_price,
                stop_loss_price=eval_result.stop_loss_price,
                take_profit_price=eval_result.take_profit_price,
                risk_amount=eval_result.risk_amount,
                idempotency_key=f"prop_{decision.id}",
            )
            self.session.add(proposal)
            
            # Emit Outbox Event for Proposal Generation
            outbox = OutboxEvent(
                aggregate_type="TradeProposal",
                aggregate_id=str(proposal.id),
                event_type="ProposalCreated",
                payload={"symbol": proposal.symbol, "quantity": str(proposal.quantity)},
                idempotency_key=f"outbox_prop_{proposal.id}"
            )
            self.session.add(outbox)
        else:
            # Check if rejection requires Persistent Kill Switch (Total Drawdown breach)
            if eval_result.rejection_reason in (
                "Max total drawdown exceeded (Kill Switch)",
                "Max daily drawdown exceeded",
            ):
                ks_service = KillSwitchService(self.session)
                await ks_service.activate_kill_switch(
                    eval_result.rejection_reason,
                    "SYSTEM",
                    decision.id,  # type: ignore[arg-type]
                )

        return decision
