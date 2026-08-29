"""
Session-scoped Loop routes.

Phase 3 added SCAN: POST /session/{id}/scan filters and scores candidates
against the session's current topic and persists a RecallEvent for each
surfaced concept. That endpoint is unchanged here.

Phase 4 adds SURFACE: GET /session/{id}/explain/{concept_id} reads back a
prior SCAN decision and assembles a human-readable explanation for it —
see app/services/why_now.py. It performs no new scoring or graph logic of
its own.

CHALLENGE, RESPOND, EVALUATE, and INTERVENE are still not built — see
docs/recall_engine.md, docs/why_now.md, and the phase plan.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.db.repositories.concept_repo import get_concept, list_concepts, list_relationships
from app.db.repositories.knowledge_health_repo import save_health_snapshot, sync_status
from app.db.repositories.learner_repo import get_learner_state, list_learner_states
from app.db.repositories.recall_repo import create_recall_event, get_latest_recall_event
from app.db.repositories.session_repo import get_session
from app.db.repositories.why_now_repo import save_why_now_explanation
from app.schemas.recall import RecallCandidate, RecallScanResult
from app.schemas.why_now import WhyNowExplanation
from app.services.knowledge_graph import build_graph
from app.services.knowledge_health import compute_health
from app.services.recall_engine import scan_topic
from app.services.why_now import build_explanation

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


@router.get("/{session_id}/explain/{concept_id}", response_model=WhyNowExplanation)
def explain(session_id: str, concept_id: str, db: Session = Depends(get_db)) -> WhyNowExplanation:
    """
    SURFACE: "why am I seeing this?" for a concept previously surfaced by
    SCAN in this session. Reads back the persisted RecallEvent and calls
    the existing compute_health() — computes and reuses nothing new. See
    app/services/why_now.py for the assembly logic.
    """
    session = get_session(db, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"No session with id '{session_id}'")

    recall_event = get_latest_recall_event(
        db, learner_id=session.learner_id, session_id=session_id, concept_id=concept_id
    )
    if recall_event is None:
        raise HTTPException(
            status_code=404,
            detail=(
                f"No recall event found for concept '{concept_id}' in session '{session_id}'. "
                "This concept may not have been surfaced by a prior SCAN."
            ),
        )

    # Deserialize verbatim -- this is Phase 3's own output, not recomputed.
    candidate = RecallCandidate.model_validate_json(recall_event.reasoning)

    concept = get_concept(db, concept_id)
    if concept is None:
        raise HTTPException(status_code=404, detail=f"No concept with id '{concept_id}'")

    topic_concept = get_concept(db, session.current_topic_concept_id)
    topic_name = topic_concept.name if topic_concept else session.current_topic_concept_id

    state = get_learner_state(db, session.learner_id, concept_id)
    if state is None:
        raise HTTPException(
            status_code=404,
            detail=f"No learner state for concept '{concept_id}' -- cannot compute health.",
        )

    # Same function, same call shape Knowledge Health's own routes use.
    health_report = compute_health(state, concept)
    snapshot = save_health_snapshot(db, session.learner_id, health_report)
    sync_status(db, state, health_report)

    explanation = build_explanation(
        candidate, concept, session.current_topic_concept_id, topic_name, health_report
    )

    save_why_now_explanation(
        db,
        recall_event_id=recall_event.id,
        explanation=explanation,
        health_snapshot_id=snapshot.id,
    )
    db.commit()

    return explanation
