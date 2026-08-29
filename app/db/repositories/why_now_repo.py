"""
Persistence for why_now_explanations.

Stores the assembled WhyNowExplanation so a past "why was I shown this?"
can be replayed later without rebuilding it. This table was scaffolded in
Phase 1 and unused until now — this is its first consumer.
"""
import json

from sqlalchemy.orm import Session

from app.models.why_now import WhyNowExplanationRecord
from app.schemas.why_now import WhyNowExplanation


def save_why_now_explanation(
    db: Session,
    *,
    recall_event_id: str,
    explanation: WhyNowExplanation,
    health_snapshot_id: int | None,
) -> WhyNowExplanationRecord:
    record = WhyNowExplanationRecord(
        recall_event_id=recall_event_id,
        priority_score=explanation.recall_priority_score,
        breakdown=json.dumps([f.model_dump() for f in explanation.priority_breakdown]),
        health_snapshot_id=health_snapshot_id,
        narrative_text=explanation.narrative,
    )
    db.add(record)
    db.flush()
    return record
