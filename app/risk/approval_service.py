import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.models.outbox import OutboxEvent
from app.models.risk import RiskDecision
from app.models.trading_workflow import ProposalApproval, TradeProposal
from app.risk.engine import RiskEngine
from app.risk.schemas import ReviewedSignalContext


class ProposalApprovalService:
    def __init__(self, session: AsyncSession, engine: RiskEngine):
        self.session = session
        self.engine = engine
        
    async def approve_proposal(
        self, 
        proposal_id: uuid.UUID, 
        operator_id: str, 
        fresh_context: ReviewedSignalContext
    ) -> ProposalApproval:
        """
        Approves a proposal strictly requiring a re-evaluation of risk rules with fresh state.
        Uses SELECT FOR UPDATE to prevent concurrent decisions.
        """
        # 1. Lock Proposal
        stmt = select(TradeProposal).where(TradeProposal.id == proposal_id).with_for_update()
        proposal = (await self.session.execute(stmt)).scalar_one_or_none()
        
        if not proposal:
            raise ValueError("Proposal not found")
            
        if proposal.status != "PENDING_APPROVAL":
            raise ValueError(f"Proposal is in terminal state: {proposal.status}")
            
        if proposal.expires_at and proposal.expires_at < datetime.now(UTC):
            proposal.status = "EXPIRED"  # type: ignore[assignment]
            await self.session.flush()
            raise ValueError("Proposal has expired")
            
        # 2. Re-validate against current risk rules
        eval_result = self.engine.evaluate(fresh_context)
        if not eval_result.is_approved:
            proposal.status = "REJECTED"  # type: ignore[assignment]
            approval = ProposalApproval(
                proposal_id=proposal.id,
                operator_id=operator_id,
                decision="REJECTED",
                reason=f"Failed revalidation: {eval_result.rejection_reason}"
            )
            self.session.add(approval)
            await self.session.flush()
            raise ValueError(f"Approval failed risk re-validation: {eval_result.rejection_reason}")
            
        fresh_entry_price = Decimal(str(fresh_context.market_context.payload.get("close", proposal.entry_price)))
        
        terms_changed = (
            proposal.quantity != eval_result.adjusted_quantity or
            proposal.stop_loss_price != eval_result.stop_loss_price or
            proposal.take_profit_price != eval_result.take_profit_price or
            proposal.risk_amount != eval_result.risk_amount or
            proposal.entry_price != fresh_entry_price
        )
        
        if terms_changed:
            proposal.status = "SUPERSEDED"  # type: ignore[assignment]
            
            decision = RiskDecision(
                reviewed_signal_id=proposal.reviewed_signal_id,
                portfolio_snapshot_id=fresh_context.portfolio.id,
                exchange_rule_snapshot_id=fresh_context.exchange_rules.id,
                market_execution_context_hash=fresh_context.market_context.context_hash,
                daily_risk_state_id=fresh_context.daily_state.id,
                risk_policy_version=self.engine.version,
                risk_config_hash=self.engine.config_hash,
                outcome="ELIGIBLE",
                rejection_reason=None
            )
            self.session.add(decision)
            await self.session.flush()
            
            new_proposal = TradeProposal(
                reviewed_signal_id=proposal.reviewed_signal_id,
                strategy_candidate_id=proposal.strategy_candidate_id,
                risk_decision_id=decision.id,
                status="PENDING_APPROVAL",
                symbol=proposal.symbol,
                side=proposal.side,
                order_type=proposal.order_type,
                quantity=eval_result.adjusted_quantity,
                entry_price=fresh_entry_price,
                stop_loss_price=eval_result.stop_loss_price,
                take_profit_price=eval_result.take_profit_price,
                risk_amount=eval_result.risk_amount,
                supersedes_proposal_id=proposal.id,
                idempotency_key=f"prop_{decision.id}",
            )
            self.session.add(new_proposal)
            await self.session.flush()
            
            raise ValueError(f"Proposal terms changed. Superseded by new proposal {new_proposal.id}")
            
        proposal.status = "APPROVED"  # type: ignore[assignment]
        
        approval = ProposalApproval(
            proposal_id=proposal.id,
            operator_id=operator_id,
            decision="APPROVED",
            reason="Manually approved"
        )
        self.session.add(approval)
        
        # 4. Emit Outbox Event for Execution (Phase 5)
        outbox = OutboxEvent(
            aggregate_type="TradeProposal",
            aggregate_id=str(proposal.id),
            event_type="ApprovedProposalReady",
            payload={"operator_id": operator_id},
            idempotency_key=f"prop_appr_{approval.id}"
        )
        self.session.add(outbox)
        
        await self.session.flush()
        return approval

    async def reject_proposal(
        self, 
        proposal_id: uuid.UUID, 
        operator_id: str,
        reason: str = "Manually rejected"
    ) -> ProposalApproval:
        
        stmt = select(TradeProposal).where(TradeProposal.id == proposal_id).with_for_update()
        proposal = (await self.session.execute(stmt)).scalar_one_or_none()
        
        if not proposal:
            raise ValueError("Proposal not found")
            
        if proposal.status != "PENDING_APPROVAL":
            raise ValueError(f"Proposal is in terminal state: {proposal.status}")
            
        proposal.status = "REJECTED"  # type: ignore[assignment]
        
        approval = ProposalApproval(
            proposal_id=proposal.id,
            operator_id=operator_id,
            decision="REJECTED",
            reason=reason
        )
        self.session.add(approval)
        
        outbox = OutboxEvent(
            aggregate_type="TradeProposal",
            aggregate_id=str(proposal.id),
            event_type="ProposalRejected",
            payload={"operator_id": operator_id, "reason": reason},
            idempotency_key=f"prop_rej_{approval.id}"
        )
        self.session.add(outbox)
        
        await self.session.flush()
        return approval
