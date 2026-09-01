"""
Persistence for the questions table.

This table was scaffolded in Phase 1 and had no reader/writer until now.
`get_recent_question_texts` feeds the Context Generator's "avoid repeating
a previous question" input; `save_question` persists what was actually
generated (AI or fallback) so Phase 6 can look it up by id.
"""
import json

from sqlalchemy.orm import Session

from app.models.question import Question
from app.schemas.challenge import ChallengeQuestion


def get_recent_question_texts(
    db: Session, *, session_id: str, concept_id: str, limit: int = 3
) -> list[str]:
    rows = (
        db.query(Question)
        .filter_by(session_id=session_id, target_concept_id=concept_id)
        .order_by(Question.generated_at.desc())
        .limit(limit)
        .all()
    )
    return [row.question_text for row in rows]


def get_question(db: Session, question_id: str) -> Question | None:
    """Used by Phase 6 (Assessment) to look up what was actually asked."""
    return db.get(Question, question_id)


def save_question(db: Session, *, session_id: str, challenge: ChallengeQuestion) -> Question:
    question = Question(
        id=challenge.question_id,
        session_id=session_id,
        target_concept_id=challenge.concept_id,
        context_concept_ids=json.dumps([challenge.topic_id]),
        question_text=challenge.question_text,
        question_type=challenge.question_type.value,
        options=json.dumps(challenge.options) if challenge.options else None,
        correct_answer=challenge.correct_answer,
        context_distance=challenge.context_distance.value,
        evaluation_criteria=challenge.evaluation_criteria,
        generation_method=challenge.generation_method,
        source_recall_event_id=challenge.source_recall_event_id,
    )
    db.add(question)
    db.flush()
    return question
