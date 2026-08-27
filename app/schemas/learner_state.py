from datetime import datetime

from pydantic import BaseModel

from app.core.enums import KnowledgeStatus


class LearnerConceptStateSchema(BaseModel):
    """API representation of a learner's state for a single concept."""

    concept_id: str
    mastery: float
    confidence: float
    recall_count: int
    successful_recalls: int
    failed_recalls: int
    error_rate: float
    stability: float
    last_recall_at: datetime | None
    status: KnowledgeStatus

    model_config = {"from_attributes": True}
