from sqlalchemy.orm import Session

from app.models.session import LearningSession


def get_session(db: Session, session_id: str) -> LearningSession | None:
    return db.get(LearningSession, session_id)
