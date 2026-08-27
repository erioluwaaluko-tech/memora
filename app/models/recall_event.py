from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class RecallEvent(Base):
    """
    One pass through the Learning Loop for a given (learner, concept, session).
    `loop_status` (app.core.enums.LoopStatus) tracks exactly where this
    iteration currently sits, so a session's history can show precisely
    which stages have run — useful both for demo narration and for
    recovering gracefully mid-demo.

    `reasoning` stores the serialized WhyNowExplanation JSON so "why was I
    shown this?" is replayable later without recomputation.
    """

    __tablename__ = "recall_events"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    learner_id: Mapped[str] = mapped_column(String, ForeignKey("learners.id"), nullable=False)
    concept_id: Mapped[str] = mapped_column(String, ForeignKey("concepts.id"), nullable=False)
    session_id: Mapped[str] = mapped_column(String, ForeignKey("learning_sessions.id"), nullable=False)
    recall_priority_score: Mapped[float] = mapped_column(Float, nullable=False)
    reasoning: Mapped[str] = mapped_column(String, nullable=False)  # JSON
    loop_status: Mapped[str] = mapped_column(String, nullable=False)
    triggered_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
