"""
Minimal read-only helpers over the Learner/LearnerConceptState tables.
Groundwork for Phase 2 (Knowledge Health) and Phase 3 (Recall Engine).
"""
from sqlalchemy.orm import Session

from app.models.learner import Learner
from app.models.learner_state import LearnerConceptState


def get_learner(db: Session, learner_id: str) -> Learner | None:
    return db.get(Learner, learner_id)


def get_learner_state(db: Session, learner_id: str, concept_id: str) -> LearnerConceptState | None:
    return (
        db.query(LearnerConceptState)
        .filter_by(learner_id=learner_id, concept_id=concept_id)
        .one_or_none()
    )


def list_learner_states(db: Session, learner_id: str) -> list[LearnerConceptState]:
    return db.query(LearnerConceptState).filter_by(learner_id=learner_id).all()
