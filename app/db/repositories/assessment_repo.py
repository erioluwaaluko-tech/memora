"""
Persistence for the assessments table.

This table was scaffolded in Phase 1 and had no reader/writer until now
(extended additively in Phase 6 -- see app/models/assessment.py).
"""
import json
import uuid

from sqlalchemy.orm import Session

from app.models.assessment import Assessment
from app.schemas.assessment import AssessmentResult


def save_assessment(
    db: Session, *, question_id: str, learner_id: str, result: AssessmentResult
) -> Assessment:
    assessment = Assessment(
        id=result.assessment_id or str(uuid.uuid4()),
        question_id=question_id,
        learner_id=learner_id,
        raw_answer=result.raw_answer,
        is_correct=result.is_correct,
        similarity_score=result.correctness_score,
        outcome_label=result.outcome.value,
        concept_understanding_score=result.concept_understanding_score,
        topic_engagement_score=result.topic_engagement_score,
        transfer_level=result.transfer_level,
        assessment_method=result.assessment_method,
        needs_intervention=result.needs_intervention,
        factors=json.dumps([f.model_dump() for f in result.factors]),
    )
    db.add(assessment)
    db.flush()
    return assessment
