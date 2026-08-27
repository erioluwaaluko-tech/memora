from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class LearningSession(Base):
    """A learner working on a current topic. The Loop always runs within one of these."""

    __tablename__ = "learning_sessions"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    learner_id: Mapped[str] = mapped_column(String, ForeignKey("learners.id"), nullable=False)
    current_topic_concept_id: Mapped[str] = mapped_column(
        String, ForeignKey("concepts.id"), nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
