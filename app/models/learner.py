from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Learner(Base):
    __tablename__ = "learners"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    # Naive UTC, consistent with every other timestamp column in this codebase
    # (see last_recall_at on LearnerConceptState). Deliberately not tz-aware:
    # Phase 2+ computes day-deltas by subtracting two of these directly, and
    # mixing naive/aware datetimes raises TypeError rather than a warning.
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
