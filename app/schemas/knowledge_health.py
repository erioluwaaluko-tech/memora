from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.core.enums import KnowledgeStatus

# Single canonical disclaimer string. Referenced by the schema default below
# AND by services/knowledge_health.py's methodology payload, so there is
# exactly one place this wording is authored.
HEURISTIC_DISCLAIMER = (
    "Heuristic estimate derived from tracked learner behavior (mastery, "
    "stability, recall timing, answer accuracy). This is NOT a validated "
    "or objective measurement of memory, retention, or cognitive state — "
    "see /health-model for the full methodology and limitations."
)


class HealthFactor(BaseModel):
    """
    One named, inspectable input to the Knowledge Health heuristic.

    `contribution` is signed: positive values pushed the concept toward a
    healthier status, negative values pushed it toward a weaker one. This is
    what makes GET /learner/{id}/health/{concept_id} answer "why FADING and
    not WEAK?" with actual numbers instead of a black-box label.

    These values are modeled estimates, not measurements — see
    KnowledgeHealthReport.disclaimer and docs/knowledge_health_model.md.
    """

    name: str
    value: float
    contribution: float
    description: str


class KnowledgeHealthReport(BaseModel):
    """
    First-class Knowledge Health object.

    IMPORTANT — this is a heuristic learner-state model, not a scientific
    or objective measurement of memory or retention. It is built from
    behavioral proxies Memora already tracks (answers given, time elapsed,
    a self-referential "stability" parameter) combined through a fixed,
    explainable formula (see app.services.knowledge_health). It is useful
    for driving the Learning Loop and for giving the learner a transparent,
    inspectable signal — it is not a claim about what is actually happening
    in the learner's memory.

    Same underlying heuristic as a plain status field would give you — the
    elevation to a first-class object is purely in exposing the formula's
    terms as named, structured factors rather than collapsing them into a
    single number. Computed deterministically (Phase 2); never an LLM call.
    """

    concept_id: str
    status: KnowledgeStatus
    mastery: float
    stability: float
    days_since_last_recall: int
    contributing_factors: list[HealthFactor]
    computed_at: datetime
    model_type: Literal["heuristic_estimate"] = "heuristic_estimate"
    disclaimer: str = HEURISTIC_DISCLAIMER


class MethodologyFactor(BaseModel):
    """One term of the Knowledge Health formula, as described in the methodology payload."""

    name: str
    weight: float
    description: str


class HealthMethodology(BaseModel):
    """
    Static description of the Knowledge Health model itself — factors,
    weights, status thresholds, and explicit limitations. Returned by
    GET /health-model, independent of any learner or concept. This is the
    canonical machine-readable form of docs/knowledge_health_model.md.
    """

    model_type: Literal["heuristic_estimate"] = "heuristic_estimate"
    summary: str
    factors: list[MethodologyFactor]
    status_thresholds: dict[str, float]
    decay_window_days: float
    limitations: list[str] = Field(default_factory=list)
