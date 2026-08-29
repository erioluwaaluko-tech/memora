from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Question(Base):
    """
    A generated CHALLENGE question. `context_concept_ids` and `options` are
    stored as JSON-encoded strings (SQLite has no native array/JSON column
    type worth adding complexity for at this scale).

    `context_distance` is set at generation time (see app.core.enums.ContextDistance)
    and is what makes Transfer Analysis a deterministic lookup rather than an
    inferred judgment.

    `evaluation_criteria`, `generation_method`, and `source_recall_event_id`
    were added in Phase 5 (Context Generator) -- this table was scaffolded
    in Phase 1 and had no reader/writer until now, so extending its
    columns does not touch any existing behavior.
    """

    __tablename__ = "questions"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    session_id: Mapped[str] = mapped_column(String, ForeignKey("learning_sessions.id"), nullable=False)
    target_concept_id: Mapped[str] = mapped_column(String, ForeignKey("concepts.id"), nullable=False)
    context_concept_ids: Mapped[str] = mapped_column(String, default="[]")  # JSON list
    question_text: Mapped[str] = mapped_column(String, nullable=False)
    question_type: Mapped[str] = mapped_column(String, nullable=False)
    options: Mapped[str | None] = mapped_column(String, nullable=True)  # JSON list, MCQ only
    correct_answer: Mapped[str] = mapped_column(String, nullable=False)
    context_distance: Mapped[str] = mapped_column(String, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    evaluation_criteria: Mapped[str] = mapped_column(String, nullable=False, default="")
    generation_method: Mapped[str] = mapped_column(String, nullable=False, default="template_fallback")
    source_recall_event_id: Mapped[str | None] = mapped_column(
        String, ForeignKey("recall_events.id"), nullable=True
    )
