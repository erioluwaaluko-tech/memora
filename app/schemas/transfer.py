from datetime import datetime

from pydantic import BaseModel, Field

from app.core.enums import ContextDistance, OutcomeLabel, TransferRung


class TransferEvent(BaseModel):
    """One EVALUATE outcome, as it contributes to a concept's transfer history."""

    question_id: str
    context_distance: ContextDistance
    outcome: OutcomeLabel
    timestamp: datetime


class TransferLadder(BaseModel):
    """Raw attempt/success counts at each rung of the recall -> application -> transfer ladder."""

    recall_attempts: int = 0
    recall_successes: int = 0
    application_attempts: int = 0
    application_successes: int = 0
    transfer_attempts: int = 0
    transfer_successes: int = 0


class TransferProfile(BaseModel):
    """
    First-class Transfer Analysis object: a learner's trajectory on a single
    concept across the recall/application/transfer ladder, not just a single
    pass/fail label. This is what makes "remembering != applying !=
    transferring" demonstrable as progression rather than asserted.

    Computed on read from `assessments` rows for MVP scale (one learner,
    a handful of concepts) rather than materialized as its own table.
    """

    concept_id: str
    learner_id: str
    ladder: TransferLadder
    history: list[TransferEvent] = Field(default_factory=list)
    current_rung: TransferRung
    narrative: str
