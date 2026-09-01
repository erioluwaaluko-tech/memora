from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Assessment(Base):
    """
    The result of one EVALUATE step. `outcome_label` is one of
    app.core.enums.OutcomeLabel, derived deterministically from
    (is_correct, question.context_distance) -- see the Transfer Analysis
    lookup table in app.services.assessment_engine.

    `concept_understanding_score`, `topic_engagement_score`, `transfer_level`,
    `assessment_method`, `needs_intervention`, and `factors` were added in
    Phase 6 (Assessment Engine) -- this table was scaffolded in Phase 1 and
    had no reader/writer until now, so extending its columns does not touch
    any existing behavior. The three score columns are kept separate (not
    collapsed into `similarity_score` alone) specifically so that "understood
    the concept but didn't apply it" remains distinguishable from "never
    understood the concept at all" when this table is queried directly.
    """

    __tablename__ = "assessments"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    question_id: Mapped[str] = mapped_column(String, ForeignKey("questions.id"), nullable=False)
    learner_id: Mapped[str] = mapped_column(String, ForeignKey("learners.id"), nullable=False)
    raw_answer: Mapped[str] = mapped_column(String, nullable=False)
    is_correct: Mapped[bool] = mapped_column(nullable=False)
    similarity_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome_label: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    concept_understanding_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    topic_engagement_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    transfer_level: Mapped[float | None] = mapped_column(Float, nullable=True)
    assessment_method: Mapped[str] = mapped_column(String, nullable=False, default="lexical_similarity")
    needs_intervention: Mapped[bool] = mapped_column(nullable=False, default=False)
    factors: Mapped[str] = mapped_column(String, nullable=False, default="[]")  # JSON list[AssessmentFactor]
