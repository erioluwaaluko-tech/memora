from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import KnowledgeStatus
from app.models.base import Base


class LearnerConceptState(Base):
    """
    Per-(learner, concept) mastery/health tracking. This is the row that the
    Learning Loop reads at SCAN time and writes at UPDATE time. The update
    RULE (see services/learner_state.py, built in Phase 2) is a single
    global formula applied uniformly — no per-domain branching. Per-concept
    `difficulty` (on the Concept row) modulates the rate of that one
    formula; it does not select a different formula.
    """

    __tablename__ = "learner_concept_state"
    __table_args__ = (UniqueConstraint("learner_id", "concept_id", name="uq_learner_concept"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    learner_id: Mapped[str] = mapped_column(String, ForeignKey("learners.id"), nullable=False)
    concept_id: Mapped[str] = mapped_column(String, ForeignKey("concepts.id"), nullable=False)

    mastery: Mapped[float] = mapped_column(Float, default=0.0)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    recall_count: Mapped[int] = mapped_column(Integer, default=0)
    successful_recalls: Mapped[int] = mapped_column(Integer, default=0)
    failed_recalls: Mapped[int] = mapped_column(Integer, default=0)
    error_rate: Mapped[float] = mapped_column(Float, default=0.0)
    stability: Mapped[float] = mapped_column(Float, default=0.0)
    last_recall_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String, default=KnowledgeStatus.UNKNOWN.value)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
