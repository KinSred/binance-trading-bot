from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import get_settings
from app.execution.preflight import PreflightValidator
from app.models.bot import BotState, KillSwitchState
from app.models.system import AuditEvent
from app.models.trading_workflow import ExecutionIntent, ProposalApproval, TradeProposal


class ExecutionIntentApplicationService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.settings = get_settings()

    async def create_and_validate_intent(
        self,
        proposal_id: str,
        client_order_id: str,
        # Real implementation would pass fresh market data, rules, etc.
        symbol_filters: Any = None,
    ) -> ExecutionIntent:
        # Load states from DB
        bot_state = (await self.session.execute(select(BotState))).scalar_one_or_none()
        ks_state = (await self.session.execute(select(KillSwitchState))).scalar_one_or_none()
        proposal = (await self.session.execute(select(TradeProposal).filter_by(id=proposal_id))).scalar_one_or_none()
        approval = (await self.session.execute(select(ProposalApproval).filter_by(proposal_id=proposal_id))).scalar_one_or_none()

        # Check existing intent (prevent duplicate client order id)
        existing = (await self.session.execute(select(ExecutionIntent).filter_by(client_order_id=client_order_id))).scalar_one_or_none()

        validator = PreflightValidator()
        result = validator.validate(
            settings=self.settings,
            bot_state=bot_state,
            ks_state=ks_state,
            proposal=proposal,
            approval=approval,
            symbol_filters=symbol_filters,
            existing_intent=existing,
            client_order_id=client_order_id
        )

        intent = ExecutionIntent(
            proposal_id=proposal.id if proposal else None,
            approval_id=approval.id if approval else None,
            intent_hash=result.get("intent_hash", ""),
            execution_mode=self.settings.execution_mode,
            client_order_id=client_order_id,
        )

        if not result["is_valid"]:
            intent.status = "PRECHECK_FAILED"  # type: ignore[assignment]
            intent.last_error = result["reason_code"]

            audit = AuditEvent(
                action="PREFLIGHT_FAILED",
                user_id="SYSTEM",
                details={"reason": result["reason_code"], "warnings": result.get("warnings", [])},
            )
            self.session.add(audit)
        else:
            intent.status = "READY_FOR_TEST_ORDER"  # type: ignore[assignment]
            # set other fields from result normalized terms

        self.session.add(intent)
        await self.session.flush()
        
        return intent
