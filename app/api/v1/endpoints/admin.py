import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.future import select

from app.api.auth import OperatorContext, get_current_operator
from app.db.session import async_session_maker
from app.models.bot import BotState, KillSwitchState
from app.models.risk import RiskDecision
from app.models.system import AuditEvent, SystemAlert
from app.models.trading_workflow import TradeProposal
from app.risk.approval_service import ProposalApprovalService
from app.risk.engine import RiskEngine
from app.risk.services import KillSwitchService
from app.services.control_service import build_fresh_proposal_context

router = APIRouter()


class ApproveRequest(BaseModel):
    # Fresh market & portfolio context is resolved server-side in full DB workflows.
    pass


class RejectRequest(BaseModel):
    reason: str


class KillRequest(BaseModel):
    reason: str


class KillResetRequest(BaseModel):
    reason: str
    confirmation: str


class PauseRequest(BaseModel):
    reason: str


class ResumeRequest(BaseModel):
    reason: str


@router.get("/risk/status")
async def get_risk_status(
    operator: OperatorContext = Depends(get_current_operator),
) -> dict[str, bool]:
    async with async_session_maker() as session:
        bot_state = (await session.execute(select(BotState))).scalar_one_or_none()
        ks_state = (await session.execute(select(KillSwitchState))).scalar_one_or_none()
        return {
            "bot_paused": bool(bot_state.paused) if bot_state else False,
            "kill_switch_active": bool(ks_state.active) if ks_state else False,
        }


@router.get("/risk/decisions")
async def get_risk_decisions(
    operator: OperatorContext = Depends(get_current_operator),
) -> list[Any]:
    async with async_session_maker() as session:
        decisions = (
            (await session.execute(select(RiskDecision).order_by(RiskDecision.created_at.desc()).limit(50)))
            .scalars()
            .all()
        )
        return list(decisions)


@router.get("/proposals")
async def get_proposals(
    operator: OperatorContext = Depends(get_current_operator),
) -> list[Any]:
    async with async_session_maker() as session:
        proposals = (
            (await session.execute(select(TradeProposal).order_by(TradeProposal.created_at.desc()).limit(50)))
            .scalars()
            .all()
        )
        return list(proposals)


@router.get("/proposals/{proposal_id}")
async def get_proposal(
    proposal_id: uuid.UUID,
    operator: OperatorContext = Depends(get_current_operator),
) -> Any:
    async with async_session_maker() as session:
        proposal = (
            await session.execute(select(TradeProposal).where(TradeProposal.id == proposal_id))
        ).scalar_one_or_none()
        if not proposal:
            raise HTTPException(status_code=404, detail="Not found")
        return proposal


@router.post("/proposals/{proposal_id}/approve")
async def approve_proposal(
    proposal_id: uuid.UUID,
    req: ApproveRequest,
    operator: OperatorContext = Depends(get_current_operator),
) -> dict[str, Any]:
    _ = req
    if "TRADER" not in operator.roles and "RISK_MANAGER" not in operator.roles:
        raise HTTPException(status_code=403, detail="Forbidden")
    async with async_session_maker() as session:
        proposal = (
            await session.execute(select(TradeProposal).where(TradeProposal.id == proposal_id))
        ).scalar_one_or_none()
        if proposal is None:
            raise HTTPException(status_code=404, detail="Proposal not found")

        try:
            fresh_context = await build_fresh_proposal_context(session, proposal)
            service = ProposalApprovalService(session, RiskEngine())
            approval = await service.approve_proposal(
                proposal_id=proposal_id,
                operator_id=operator.operator_id,
                fresh_context=fresh_context,
            )
            session.add(
                AuditEvent(
                    action="PROPOSAL_APPROVED",
                    user_id=operator.operator_id,
                    details={"proposal_id": str(proposal_id), "approval_id": str(approval.id)},
                )
            )
            await session.commit()
            return {"status": "success", "approval_id": str(approval.id), "proposal_id": str(proposal_id)}
        except ValueError as exc:
            await session.rollback()
            raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/proposals/{proposal_id}/reject")
async def reject_proposal(
    proposal_id: uuid.UUID,
    req: RejectRequest,
    operator: OperatorContext = Depends(get_current_operator),
) -> dict[str, Any]:
    if "TRADER" not in operator.roles and "RISK_MANAGER" not in operator.roles:
        raise HTTPException(status_code=403, detail="Forbidden")
    async with async_session_maker() as session:
        service = ProposalApprovalService(session, RiskEngine())
        try:
            approval = await service.reject_proposal(
                proposal_id=proposal_id,
                operator_id=operator.operator_id,
                reason=req.reason,
            )
            await session.commit()
            return {"status": "success", "approval_id": approval.id}
        except ValueError as e:
            raise HTTPException(status_code=409, detail=str(e))


@router.post("/bot/kill")
async def trigger_kill_switch(
    req: KillRequest,
    operator: OperatorContext = Depends(get_current_operator),
) -> dict[str, Any]:
    if "RISK_MANAGER" not in operator.roles:
        raise HTTPException(status_code=403, detail="Forbidden")

    async with async_session_maker() as session:
        service = KillSwitchService(session)
        event = await service.activate_kill_switch(
            reason=req.reason,
            operator_id=operator.operator_id,
        )
        await session.commit()
        return {"status": "success", "event_id": event.id}


@router.post("/bot/kill/reset")
async def reset_kill_switch(
    req: KillResetRequest,
    operator: OperatorContext = Depends(get_current_operator),
) -> dict[str, Any]:
    if "RISK_MANAGER" not in operator.roles:
        raise HTTPException(status_code=403, detail="Forbidden")
    if req.confirmation != "I CONFIRM RESET":
        raise HTTPException(status_code=422, detail="Missing or invalid confirmation phrase")

    async with async_session_maker() as session:
        service = KillSwitchService(session)
        try:
            event = await service.reset_kill_switch(
                reason=req.reason,
                operator_id=operator.operator_id,
            )
            await session.commit()
            return {"status": "success", "event_id": event.id}
        except ValueError as e:
            raise HTTPException(status_code=409, detail=str(e))


@router.post("/bot/pause")
async def pause_bot(
    req: PauseRequest,
    operator: OperatorContext = Depends(get_current_operator),
) -> dict[str, str]:
    if "RISK_MANAGER" not in operator.roles and "TRADER" not in operator.roles:
        raise HTTPException(status_code=403, detail="Forbidden")

    async with async_session_maker() as session:
        stmt = select(BotState).with_for_update()
        state = (await session.execute(stmt)).scalar_one_or_none()
        if not state:
            state = BotState()
            session.add(state)

        if state.paused:
            raise HTTPException(status_code=409, detail="Bot is already paused")

        state.paused = True  # type: ignore[assignment]
        state.pause_reason = req.reason  # type: ignore[assignment]
        state.paused_by = operator.operator_id  # type: ignore[assignment]
        state.paused_at = datetime.now(UTC)  # type: ignore[assignment]
        state.version += 1  # type: ignore[assignment]

        audit = AuditEvent(action="BOT_PAUSE", user_id=operator.operator_id, details={"reason": req.reason})
        session.add(audit)

        await session.commit()
        return {"status": "success"}


@router.post("/bot/resume")
async def resume_bot(
    req: ResumeRequest,
    operator: OperatorContext = Depends(get_current_operator),
) -> dict[str, str]:
    if "RISK_MANAGER" not in operator.roles and "TRADER" not in operator.roles:
        raise HTTPException(status_code=403, detail="Forbidden")

    async with async_session_maker() as session:
        stmt = select(BotState).with_for_update()
        state = (await session.execute(stmt)).scalar_one_or_none()
        if not state:
            raise HTTPException(status_code=409, detail="Bot is not paused")

        if not state.paused:
            raise HTTPException(status_code=409, detail="Bot is not paused")

        state.paused = False  # type: ignore[assignment]
        state.resumed_by = operator.operator_id  # type: ignore[assignment]
        state.resumed_at = datetime.now(UTC)  # type: ignore[assignment]
        state.version += 1  # type: ignore[assignment]

        audit = AuditEvent(action="BOT_RESUME", user_id=operator.operator_id, details={"reason": req.reason})
        session.add(audit)

        await session.commit()
        return {"status": "success"}


@router.get("/audit-events")
async def get_audit_events(
    operator: OperatorContext = Depends(get_current_operator),
) -> list[Any]:
    async with async_session_maker() as session:
        events = (
            (await session.execute(select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(100)))
            .scalars()
            .all()
        )
        return list(events)


@router.get("/alerts")
async def get_alerts(
    operator: OperatorContext = Depends(get_current_operator),
) -> list[Any]:
    async with async_session_maker() as session:
        alerts = (
            (await session.execute(select(SystemAlert).order_by(SystemAlert.created_at.desc()).limit(100)))
            .scalars()
            .all()
        )
        return list(alerts)
