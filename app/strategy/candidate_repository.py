from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.strategy import StrategyCandidate
from app.strategy.schemas import StrategyCandidateDTO


class CandidateRepository:
    def __init__(self, session: AsyncSession):
        self.session = session
        
    async def save_candidate_if_changed(self, candidate_dto: StrategyCandidateDTO) -> tuple[StrategyCandidate | None, bool]:
        """
        Saves candidate. Checks if a previous candidate exists for the same (market_snapshot_id, strategy_version).
        If the strategy_config_hash is different, we create a new candidate and set supersedes_candidate_id.
        If it's the exact same config hash, we do nothing and return the existing one.
        Returns (StrategyCandidate, is_new).
        """
        stmt = select(StrategyCandidate).where(
            StrategyCandidate.market_snapshot_id == candidate_dto.market_snapshot_id,
            StrategyCandidate.strategy_version == candidate_dto.strategy_version,
            StrategyCandidate.strategy_config_hash == candidate_dto.strategy_config_hash
        )
        result = await self.session.execute(stmt)
        existing = result.scalars().first()
        
        if existing:
            return existing, False
            
        # Find if there is an older candidate to supersede
        stmt_older = select(StrategyCandidate).where(
            StrategyCandidate.market_snapshot_id == candidate_dto.market_snapshot_id,
            StrategyCandidate.strategy_version == candidate_dto.strategy_version
        ).order_by(StrategyCandidate.created_at.desc()).limit(1)
        result_older = await self.session.execute(stmt_older)
        older = result_older.scalars().first()
        
        if older:
            candidate_dto.supersedes_candidate_id = older.id
            
        record = StrategyCandidate(
            id=candidate_dto.id,
            market_snapshot_id=candidate_dto.market_snapshot_id,
            strategy_version=candidate_dto.strategy_version,
            strategy_config_hash=candidate_dto.strategy_config_hash,
            input_hash=candidate_dto.input_hash,
            supersedes_candidate_id=candidate_dto.supersedes_candidate_id,
            action=candidate_dto.action,
            confidence=candidate_dto.confidence,
            reasons=candidate_dto.reasons,
            created_at=candidate_dto.created_at
        )
        self.session.add(record)
        return record, True
