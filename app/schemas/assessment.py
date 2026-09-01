from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.core.enums import ContextDistance, OutcomeLabel, QuestionType

ASSESSMENT_DISCLAIMER = (
    "Heuristic, deterministic assessment using lexical (TF-IDF) similarity "
    "and structural checks — NOT true semantic/embedding-based understanding "
    "or human grading. transfer_level in particular is an MVP proxy, not a "
    "verified measurement of genuine transfer — see /assessment-model for "
    "the full methodology and limitations."
)


class SubmitAnswerRequest(BaseModel):
    """Request body for POST /session/{id}/respond/{question_id}."""

    answer: str


class AssessmentFactor(BaseModel):
    """
    One named, inspectable input to the assessment decision — same
    transparency pattern as HealthFactor (Knowledge Health) and
    PriorityFactor (Recall Engine): every number behind a pass/fail call is
    named and exposed, not collapsed into a single opaque score.
    """

    name: str
    value: float
    threshold: float
    passed: bool
    description: str


class AssessmentResult(BaseModel):
    """
    The complete, inspectable output of one EVALUATE step.

    Deliberately keeps concept_understanding_score, topic_engagement_score,
    and transfer_level as SEPARATE, independently-populated fields rather
    than collapsing them into one number. This is what lets "understood
    the concept but didn't apply it" and "never understood the concept at
    all" remain visibly different results — not just different labels on
    identical underlying data — which Phase 7 (Intervention) will need to
    respond to differently.

    Field population by context_distance (see app.services.assessment_engine
    for why):
      SAME    -> concept_understanding_score only.
      APPLIED -> concept_understanding_score AND topic_engagement_score.
      NOVEL   -> concept_understanding_score AND transfer_level.
    Unused fields for a given distance are left None rather than 0.0, so
    "not applicable" is never confused with "scored zero."

    `outcome` is a deterministic lookup from (context_distance, is_correct)
    — see app.services.assessment_engine — never an inferred judgment.
    `needs_intervention` is `True` whenever `outcome` is any *_FAILURE
    value — the single, unambiguous trigger Phase 7 is expected to key off.
    """

    assessment_id: str
    question_id: str
    concept_id: str
    concept_name: str
    topic_id: str
    topic_name: str
    context_distance: ContextDistance
    question_type: QuestionType
    raw_answer: str

    is_correct: bool
    outcome: OutcomeLabel
    needs_intervention: bool

    correctness_score: float
    concept_understanding_score: float
    topic_engagement_score: float | None = None
    transfer_level: float | None = None

    assessment_method: Literal["mcq_exact_match", "lexical_similarity"]
    reasoning_summary: str
    factors: list[AssessmentFactor] = Field(default_factory=list)

    model_type: Literal["heuristic_deterministic"] = "heuristic_deterministic"
    disclaimer: str = ASSESSMENT_DISCLAIMER
    evaluated_at: datetime


class AssessmentMethodologyFactor(BaseModel):
    name: str
    threshold: float
    description: str


class AssessmentMethodology(BaseModel):
    """
    Static description of the Assessment Engine — mirrors
    app.schemas.knowledge_health.HealthMethodology and
    app.schemas.recall.RecallMethodology. Returned by GET /assessment-model.
    """

    model_type: Literal["heuristic_deterministic"] = "heuristic_deterministic"
    summary: str
    factors: list[AssessmentMethodologyFactor]
    outcome_mapping: dict[str, str]
    limitations: list[str] = Field(default_factory=list)
