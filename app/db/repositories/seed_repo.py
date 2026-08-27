"""
Generic seed-graph loader.

This is the single code path used to load ANY seed file — the networking
demo graph and the cell-biology portability-test graph both go through this
exact function with zero branching between them. That's the concrete proof
of the domain-generality constraint: swapping domains means swapping the
JSON file passed in, nothing else.

Behavior: a seed load is a full reset-and-load for the tables it owns
(concepts, relationships, learner state, the one learning session). This is
the correct semantic for a hackathon demo/dev tool — not for a production
content-ingestion pipeline — and is documented here explicitly so it isn't
mistaken for one later.
"""
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.core.enums import KnowledgeStatus
from app.core.logging import get_logger
from app.db.repositories.knowledge_health_repo import save_health_snapshot, sync_status
from app.models.concept import Concept
from app.models.learner import Learner
from app.models.learner_state import LearnerConceptState
from app.models.relationship import ConceptRelationship
from app.models.session import LearningSession
from app.schemas.seed import SeedGraph
from app.services.knowledge_health import compute_health
import uuid
import json

logger = get_logger(__name__)

# Defaults applied to every concept's learner state before seed-specified
# overrides are layered on top. Status starts UNKNOWN (not LEARNING):
# with recall_count=0 there is no track record to judge health from, and
# UNKNOWN is superseded the moment compute_health() runs below anyway.
_DEFAULT_STATE = {
    "mastery": 0.5,
    "confidence": 0.5,
    "recall_count": 0,
    "successful_recalls": 0,
    "failed_recalls": 0,
    "error_rate": 0.0,
    "stability": 0.5,
    "status": KnowledgeStatus.UNKNOWN.value,
}


def load_seed_graph(db: Session, seed: SeedGraph, *, reset: bool = True) -> dict:
    """
    Load a validated SeedGraph into the database.

    Returns a summary dict (concept/relationship counts, learner id, session
    id) — useful both as an API response and for test assertions.
    """
    if reset:
        _reset_tables(db)

    learner = _upsert_learner(db, seed.initial_learner_state.learner_id,
                               seed.initial_learner_state.learner_name)

    for concept_in in seed.concepts:
        concept = Concept(
            id=concept_in.id,
            name=concept_in.name,
            definition=concept_in.definition,
            importance=concept_in.importance,
            difficulty=concept_in.difficulty,
            metadata_json=json.dumps(concept_in.metadata) if concept_in.metadata else None,
        )
        db.add(concept)

    for rel_in in seed.relationships:
        relationship = ConceptRelationship(
            source_concept_id=rel_in.source,
            target_concept_id=rel_in.target,
            relation_type=rel_in.type.value,
            weight=rel_in.weight,
        )
        db.add(relationship)

    db.flush()  # ensure concepts/relationships have IDs before FK-dependent rows

    for concept_in in seed.concepts:
        override = seed.initial_learner_state.overrides.get(concept_in.id)
        state_kwargs = dict(_DEFAULT_STATE)
        last_recall_at = None

        if override is not None:
            if override.mastery is not None:
                state_kwargs["mastery"] = override.mastery
            if override.stability is not None:
                state_kwargs["stability"] = override.stability
            if override.status is not None:
                # NOTE: this is advisory only. It's a convenience for whoever
                # is hand-authoring the seed file to read ("I intend for this
                # concept to start FADING"). It is immediately superseded
                # below by compute_health(), which is the sole source of
                # truth for status once any learner state exists.
                state_kwargs["status"] = override.status.value
            if override.last_recall_days_ago is not None:
                last_recall_at = datetime.utcnow() - timedelta(days=override.last_recall_days_ago)
                state_kwargs["recall_count"] = 1
                state_kwargs["successful_recalls"] = 1

        state = LearnerConceptState(
            learner_id=learner.id,
            concept_id=concept_in.id,
            last_recall_at=last_recall_at,
            **state_kwargs,
        )
        db.add(state)
        db.flush()

        # Immediately recompute authoritative health so the demo starts from
        # real numbers, not the seed's advisory label.
        concept_row = db.get(Concept, concept_in.id)
        report = compute_health(state, concept_row)
        save_health_snapshot(db, learner.id, report)
        sync_status(db, state, report)

    session = LearningSession(
        id=str(uuid.uuid4()),
        learner_id=learner.id,
        current_topic_concept_id=seed.initial_learner_state.current_topic,
    )
    db.add(session)

    db.commit()

    logger.info(
        "Loaded seed graph domain=%r concepts=%d relationships=%d learner=%s session=%s",
        seed.domain_label, len(seed.concepts), len(seed.relationships), learner.id, session.id,
    )

    return {
        "domain_label": seed.domain_label,
        "concept_count": len(seed.concepts),
        "relationship_count": len(seed.relationships),
        "learner_id": learner.id,
        "session_id": session.id,
        "current_topic": seed.initial_learner_state.current_topic,
    }


def _upsert_learner(db: Session, learner_id: str, name: str) -> Learner:
    learner = db.get(Learner, learner_id)
    if learner is None:
        learner = Learner(id=learner_id, name=name)
        db.add(learner)
        db.flush()
    return learner


def _reset_tables(db: Session) -> None:
    """
    Wipe the tables a seed load owns. Deliberately scoped to what a demo
    reload needs to be clean — not a generic "drop everything" operation.
    """
    db.query(LearnerConceptState).delete()
    db.query(ConceptRelationship).delete()
    db.query(LearningSession).delete()
    db.query(Concept).delete()
    db.commit()
