from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class WhyNowExplanationRecord(Base):
    """
    A persisted, inspectable WhyNowExplanation (see app.schemas.why_now).
    `narrative_text` is templated/deterministic, never LLM-generated — this
    is a reliability-critical, judge-facing surface, so it must reproduce
    identically on every replay of the same recall_event.
    """

    __tablename__ = "why_now_explanations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    recall_event_id: Mapped[str] = mapped_column(
        String, ForeignKey("recall_events.id"), nullable=False
    )
    priority_score: Mapped[float] = mapped_column(Float, nullable=False)
    breakdown: Mapped[str] = mapped_column(String, nullable=False)  # JSON list[PriorityFactor]
    health_snapshot_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("knowledge_health_snapshots.id"), nullable=True
    )
    narrative_text: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
