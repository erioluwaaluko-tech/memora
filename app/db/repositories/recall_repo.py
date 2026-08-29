"""
Persistence for recall_events.

A RecallEvent row is created only for concepts that were actually
SURFACED by SCAN — a candidate that was merely scored-but-not-surfaced, or
excluded outright, isn't a Loop iteration, it's an internal SCAN detail
(fully visible in the RecallScanResult response, just not persisted as its
own loop-tracked event). `reasoning` stores the full RecallCandidate as
JSON so Phase 4 (Why Now) can build a WhyNowExplanation directly from this
row without recomputing anything.
"""
import uuid

from sqlalchemy.orm import Session

from app.core.enums import LoopStatus
from app.models.recall_event import RecallEvent
from app.schemas.recall import RecallCandidate


def create_recall_event(
    db: Session, *, learner_id: str, session_id: str, candidate: RecallCandidate
) -> RecallEvent:
    event = RecallEvent(
        id=str(uuid.uuid4()),
        learner_id=learner_id,
        concept_id=candidate.concept_id,
        session_id=session_id,
        recall_priority_score=candidate.priority_score,
        reasoning=candidate.model_dump_json(),
        loop_status=LoopStatus.SCANNED.value,
    )
    db.add(event)
    db.flush()
    return event


def get_latest_recall_event(
    db: Session, *, learner_id: str, session_id: str, concept_id: str
) -> RecallEvent | None:
    """
    Look up the most recent SCAN decision for this (learner, session,
    concept) triple. Used by Phase 4 (Why Now) to read back exactly what
    Phase 3 already decided and stored — never to recompute it.
    """
    return (
        db.query(RecallEvent)
        .filter_by(learner_id=learner_id, session_id=session_id, concept_id=concept_id)
        .order_by(RecallEvent.triggered_at.desc())
        .first()
    )
