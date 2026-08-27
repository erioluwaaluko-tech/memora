from pydantic import BaseModel

from app.schemas.knowledge_health import KnowledgeHealthReport


class PriorityFactor(BaseModel):
    """One named term of the Recall Priority weighted sum (see services/recall_engine.py, Phase 3)."""

    name: str
    weight: float
    value: float
    weighted_contribution: float
    description: str


class WhyNowExplanation(BaseModel):
    """
    First-class "Why Now?" object: the full, replayable justification for
    why SCAN surfaced a given concept at a given moment.

    `narrative` is assembled by a deterministic template over the structured
    fields below it — never an LLM call. This is a reliability-critical,
    judge-facing surface: the same recall_event must produce the exact same
    explanation every time it's replayed via
    GET /session/{id}/explain/{concept_id}.
    """

    concept_id: str
    concept_name: str
    current_topic_id: str
    recall_priority_score: float
    priority_breakdown: list[PriorityFactor]
    health_snapshot: KnowledgeHealthReport
    relationship_to_topic: str
    narrative: str
