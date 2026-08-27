from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.core.enums import RecallReasonCode
from app.schemas.why_now import PriorityFactor

# Single canonical disclaimer, mirroring the pattern established by
# Knowledge Health (see app.schemas.knowledge_health.HEURISTIC_DISCLAIMER).
# Referenced by RecallScanResult's default and by get_methodology()'s
# summary, so the wording is authored once.
RECALL_DISCLAIMER = (
    "Heuristic decision signal for what to surface next. Its forgetting-risk "
    "component reuses Knowledge Health's heuristic and inherits its "
    "limitations (see /health-model). This is NOT a scientific measurement "
    "of forgetting or urgency — see /recall-model for the full methodology "
    "and limitations."
)


class RecallCandidate(BaseModel):
    """
    One concept that was actually scored (i.e. it passed the graph-relevance
    and recall-history filters). Every factor that contributed to its
    priority score is included, so this object alone is enough to answer
    "why did/didn't this concept get surfaced?" without recomputation —
    which is exactly what will back the "Why Now?" explanation (Phase 4).
    """

    concept_id: str
    priority_score: float
    factors: list[PriorityFactor]
    reason_code: RecallReasonCode
    graph_hops: int
    relation_path: list[str]


class ExcludedConcept(BaseModel):
    """
    A concept that was NOT scored at all, with the reason why. Every
    concept in the graph ends up in either `candidates` or `excluded` in
    the RecallScanResult — nothing is silently dropped.
    """

    concept_id: str
    reason_code: RecallReasonCode
    explanation: str


class RecallScanResult(BaseModel):
    """
    The complete, inspectable output of one SCAN pass: every concept
    considered, how it was scored (or why it wasn't), and which concept(s)
    were actually surfaced. This is the full "recall decision," not just
    its conclusion.
    """

    topic_id: str
    threshold: float
    candidates: list[RecallCandidate]  # scored, sorted descending by priority_score
    excluded: list[ExcludedConcept]
    surfaced_concept_ids: list[str]
    computed_at: datetime
    model_type: Literal["heuristic_decision_signal"] = "heuristic_decision_signal"
    disclaimer: str = RECALL_DISCLAIMER


class RecallMethodologyFactor(BaseModel):
    name: str
    weight: float
    description: str


class RecallMethodology(BaseModel):
    """
    Static description of the Recall Engine itself — factors, weights,
    threshold, graph-relevance rule, and every reason code with its
    meaning. Returned by GET /recall-model, independent of any learner or
    session. Mirrors app.schemas.knowledge_health.HealthMethodology.
    """

    model_type: Literal["heuristic_decision_signal"] = "heuristic_decision_signal"
    summary: str
    factors: list[RecallMethodologyFactor]
    threshold: float
    max_relevance_hops: int
    hop_decay: float
    reason_codes: dict[str, str]
    limitations: list[str] = Field(default_factory=list)
