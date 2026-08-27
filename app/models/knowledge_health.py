from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class KnowledgeHealthSnapshot(Base):
    """
    A persisted, inspectable KnowledgeHealthReport (see app.schemas.knowledge_health).
    `factors` stores the JSON-encoded list of HealthFactor breakdowns so
    GET /learner/{id}/health/{concept_id} can show *why* a status was
    assigned, not just the status itself. Computed by a deterministic
    heuristic (Phase 2) — never an LLM call.
    """

    __tablename__ = "knowledge_health_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    learner_id: Mapped[str] = mapped_column(String, ForeignKey("learners.id"), nullable=False)
    concept_id: Mapped[str] = mapped_column(String, ForeignKey("concepts.id"), nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    mastery: Mapped[float] = mapped_column(Float, nullable=False)
    stability: Mapped[float] = mapped_column(Float, nullable=False)
    days_since_last_recall: Mapped[int] = mapped_column(Integer, nullable=False)
    factors: Mapped[str] = mapped_column(String, nullable=False)  # JSON list[HealthFactor]
    computed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
