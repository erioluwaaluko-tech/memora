"""
Persistence for Knowledge Health.

Two responsibilities, kept separate from the pure computation in
app.services.knowledge_health:
  1. Save every computed report as a KnowledgeHealthSnapshot row (history —
     nothing is overwritten, so a learner's health trajectory over time is
     inspectable later).
  2. Sync the computed status back onto LearnerConceptState.status, so
     other components (Recall Engine in Phase 3, API reads of learner
     state) always see the authoritative, freshly computed status rather
     than a stale or seed-time placeholder value.
"""
import json

from sqlalchemy.orm import Session

from app.models.knowledge_health import KnowledgeHealthSnapshot
from app.models.learner_state import LearnerConceptState
from app.schemas.knowledge_health import KnowledgeHealthReport


def save_health_snapshot(
    db: Session, learner_id: str, report: KnowledgeHealthReport
) -> KnowledgeHealthSnapshot:
    snapshot = KnowledgeHealthSnapshot(
        learner_id=learner_id,
        concept_id=report.concept_id,
        status=report.status.value,
        mastery=report.mastery,
        stability=report.stability,
        days_since_last_recall=report.days_since_last_recall,
        factors=json.dumps([f.model_dump() for f in report.contributing_factors]),
        computed_at=report.computed_at,
    )
    db.add(snapshot)
    db.flush()
    return snapshot


def sync_status(db: Session, state: LearnerConceptState, report: KnowledgeHealthReport) -> None:
    """Write the freshly computed status back onto the learner's state row."""
    state.status = report.status.value
    db.flush()
