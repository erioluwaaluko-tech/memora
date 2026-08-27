"""
Session-scoped Loop routes.

Phase 3 adds exactly one endpoint: SCAN. CHALLENGE, RESPOND, EVALUATE, and
INTERVENE are deliberately not built yet — see docs/recall_engine.md and
the phase plan. Calling POST /session/{id}/scan runs only the SCAN stage
of the Loop: it filters and scores candidates against the session's
current topic and persists a RecallEvent for each surfaced concept, but it
does not generate a question or do anything else downstream.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.db.repositories.concept_repo import list_concepts, list_relationships
from app.db.repositories.learner_repo import list_learner_states
from app.db.repositories.recall_repo import create_recall_event
from app.db.repositories.session_repo import get_session
from app.schemas.recall import RecallScanResult
from app.services.knowledge_graph import build_graph
from app.services.recall_engine import scan_topic

router = APIRouter(prefix="/session", tags=["loop"])


@router.post("/{session_id}/scan", response_model=RecallScanResult)
def scan(
    session_id: str,
    top_n: int = Query(default=1, ge=1, le=10),
    db: Session = Depends(get_db),
) -> RecallScanResult:
    """
    Run SCAN for a session's current topic. Returns the complete,
    inspectable recall decision (every candidate's factor breakdown, every
    excluded concept's reason) and persists a RecallEvent for each
    surfaced concept.
    """
    session = get_session(db, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"No session with id '{session_id}'")

    concepts = list_concepts(db)
    relationships = list_relationships(db)
    concepts_by_id = {c.id: c for c in concepts}
    graph = build_graph(concepts, relationships)

    learner_states = list_learner_states(db, session.learner_id)
    states_by_id = {s.concept_id: s for s in learner_states}

    try:
        result = scan_topic(
            graph,
            concepts_by_id,
            states_by_id,
            session.current_topic_concept_id,
            top_n=top_n,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    surfaced_ids = set(result.surfaced_concept_ids)
    for candidate in result.candidates:
        if candidate.concept_id in surfaced_ids:
            create_recall_event(
                db, learner_id=session.learner_id, session_id=session.id, candidate=candidate
            )
    db.commit()

    return result
