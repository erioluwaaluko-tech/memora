from datetime import datetime
from typing import Literal

from pydantic import BaseModel, model_validator

from app.core.enums import ContextDistance, QuestionType


class RawChallengeOutput(BaseModel):
    """
    The minimal shape an AI provider must return for a CHALLENGE question.
    Deliberately narrow — everything else in ChallengeQuestion (concept_id,
    topic_id, relationship_to_topic, generation_method, timestamps,
    provenance) is metadata the Context Generator already has and attaches
    itself; the model is only responsible for the question content.
    """

    question_text: str
    question_type: QuestionType
    options: list[str] | None = None
    correct_answer: str
    evaluation_criteria: str


class ChallengeQuestion(BaseModel):
    """
    Structured output of the Context Generator (CHALLENGE). This object is
    self-contained: everything Phase 6 (Assessment) will need to evaluate a
    learner's answer is here, without requiring Phase 6 to look anything
    else up.

    `generation_method` is honest, learner/judge-visible transparency about
    whether this came from a live AI call or the deterministic fallback —
    same epistemic-honesty pattern as `model_type`/`disclaimer` in the
    Knowledge Health and Recall Engine schemas.

    `source_recall_event_id` is the traceability link back to the SCAN
    decision this question was generated FROM — it is what makes
    "Context Generator does not decide relevance itself" checkable, not
    just claimed: every ChallengeQuestion must point to a RecallEvent that
    Phase 3 already created.
    """

    question_id: str
    concept_id: str
    concept_name: str
    topic_id: str
    topic_name: str
    context_distance: ContextDistance
    question_type: QuestionType
    question_text: str
    options: list[str] | None = None
    correct_answer: str
    evaluation_criteria: str
    relationship_to_topic: str
    generation_method: Literal["ai_generated", "template_fallback"]
    source_recall_event_id: str
    generated_at: datetime

    @model_validator(mode="after")
    def check_mcq_has_options(self) -> "ChallengeQuestion":
        if self.question_type == QuestionType.MCQ:
            if not self.options:
                raise ValueError("MCQ questions must include options.")
            if self.correct_answer not in self.options:
                raise ValueError("correct_answer must be one of the provided options for MCQ.")
        return self
