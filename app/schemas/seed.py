"""
Schema for the generic seed-graph loader.

This is the ONLY thing that differs between the cybersecurity/networking
demo seed and the cell-biology portability-test seed: the JSON payload.
No code path branches on `domain_label` or on which concepts are present —
that field is display metadata only, returned in API responses but never
read by any conditional logic. If you ever find yourself writing
`if seed.domain_label == "..."` anywhere, that's a domain-generality bug.
"""
from pydantic import BaseModel, model_validator

from app.core.enums import KnowledgeStatus
from app.schemas.concept import ConceptIn
from app.schemas.relationship import RelationshipIn


class SeedLearnerOverride(BaseModel):
    """Optional per-concept overrides applied on top of default learner state.
    All fields optional — a seed only needs to specify what it wants to force
    (e.g. making one concept start FADING for a demo)."""

    mastery: float | None = None
    stability: float | None = None
    status: KnowledgeStatus | None = None
    last_recall_days_ago: int | None = None


class SeedInitialLearnerState(BaseModel):
    learner_id: str
    learner_name: str = "Demo Learner"
    current_topic: str
    overrides: dict[str, SeedLearnerOverride] = {}


class SeedGraph(BaseModel):
    """Top-level shape of a seed file consumed by POST /seed/demo-graph."""

    domain_label: str
    concepts: list[ConceptIn]
    relationships: list[RelationshipIn]
    initial_learner_state: SeedInitialLearnerState

    @model_validator(mode="after")
    def check_referential_integrity(self) -> "SeedGraph":
        concept_ids = {c.id for c in self.concepts}

        if len(concept_ids) != len(self.concepts):
            raise ValueError("Duplicate concept ids found in seed file.")

        for rel in self.relationships:
            if rel.source not in concept_ids:
                raise ValueError(
                    f"Relationship references unknown source concept id: '{rel.source}'"
                )
            if rel.target not in concept_ids:
                raise ValueError(
                    f"Relationship references unknown target concept id: '{rel.target}'"
                )

        if self.initial_learner_state.current_topic not in concept_ids:
            raise ValueError(
                "initial_learner_state.current_topic references an unknown concept id: "
                f"'{self.initial_learner_state.current_topic}'"
            )

        for overridden_id in self.initial_learner_state.overrides:
            if overridden_id not in concept_ids:
                raise ValueError(
                    f"Learner state override references an unknown concept id: '{overridden_id}'"
                )

        return self
