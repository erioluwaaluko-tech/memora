"""
Learner-facing routes.

Knowledge Health is deliberately exposed as its own standalone surface,
independent of any active Loop session — you can inspect a learner's full
health picture, or the detailed factor breakdown for one concept, without
ever calling /session/*. This is what lets the demo open on "here's what
Memora currently believes about this learner" before the Loop runs at all.
"""
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.db.repositories.concept_repo import get_concept
from app.db.repositories.knowledge_health_repo import save_health_snapshot, sync_status
from app.db.repositories.learner_repo import get_learner, get_learner_state, list_learner_states
from app.schemas.knowledge_health import KnowledgeHealthReport
from app.services.knowledge_health import compute_health

router = APIRouter(prefix="/learner", tags=["learner"])


@router.get("/{learner_id}/health")
def learner_health_summary(learner_id: str, db: Session = Depends(get_db)) -> dict:
    """
    Recomputes Knowledge Health for every concept this learner has state
    for, persists a snapshot of each, syncs status back onto the state row,
    and returns a summary. This is the "here's everything Memora currently
    believes about this learner" view.
    """
    learner = get_learner(db, learner_id)
    if learner is None:
        raise HTTPException(status_code=404, detail=f"No learner with id '{learner_id}'")

    states = list_learner_states(db, learner_id)
    reports: list[KnowledgeHealthReport] = []
    for state in states:
        concept = get_concept(db, state.concept_id)
        if concept is None:
            continue  # orphaned state row; skip rather than fail the whole summary
        report = compute_health(state, concept)
        save_health_snapshot(db, learner_id, report)
        sync_status(db, state, report)
        reports.append(report)

    db.commit()

    status_counts = Counter(r.status.value for r in reports)

    return {
        "learner_id": learner_id,
        "concept_count": len(reports),
        "status_counts": dict(status_counts),
        "concepts": [
            {"concept_id": r.concept_id, "status": r.status.value, "mastery": r.mastery}
            for r in reports
        ],
    }


@router.get("/{learner_id}/health/{concept_id}", response_model=KnowledgeHealthReport)
def learner_health_detail(
    learner_id: str, concept_id: str, db: Session = Depends(get_db)
) -> KnowledgeHealthReport:
    """Full factor breakdown for one concept — the "why FADING and not WEAK?" view."""
    state = get_learner_state(db, learner_id, concept_id)
    if state is None:
        raise HTTPException(
            status_code=404,
            detail=f"No learner state for learner '{learner_id}' / concept '{concept_id}'",
        )

    concept = get_concept(db, concept_id)
    if concept is None:
        raise HTTPException(status_code=404, detail=f"No concept with id '{concept_id}'")

    report = compute_health(state, concept)
    save_health_snapshot(db, learner_id, report)
    sync_status(db, state, report)
    db.commit()

    return report
