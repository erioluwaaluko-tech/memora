"""
Minimal read-only helpers over the Concept/ConceptRelationship tables.

Deliberately thin for Phase 1 — just enough for the seed-status endpoint and
for later phases (Recall Engine, Knowledge Graph builder) to build on
without duplicating query logic. No loop logic lives here.
"""
from sqlalchemy.orm import Session

from app.models.concept import Concept
from app.models.relationship import ConceptRelationship


def get_concept(db: Session, concept_id: str) -> Concept | None:
    return db.get(Concept, concept_id)


def list_concepts(db: Session) -> list[Concept]:
    return db.query(Concept).all()


def list_relationships(db: Session) -> list[ConceptRelationship]:
    return db.query(ConceptRelationship).all()
