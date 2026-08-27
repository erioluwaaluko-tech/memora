from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Intervention(Base):
    """One INTERVENE step: a short explanation + example, followed by a re-challenge."""

    __tablename__ = "interventions"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    assessment_id: Mapped[str] = mapped_column(String, ForeignKey("assessments.id"), nullable=False)
    concept_id: Mapped[str] = mapped_column(String, ForeignKey("concepts.id"), nullable=False)
    explanation_text: Mapped[str] = mapped_column(String, nullable=False)
    example_text: Mapped[str] = mapped_column(String, nullable=False)
    followup_question_id: Mapped[str | None] = mapped_column(
        String, ForeignKey("questions.id"), nullable=True
    )
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
