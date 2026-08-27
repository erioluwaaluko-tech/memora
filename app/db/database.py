"""
Database engine and session management.

SQLite is used per the hackathon-scoping decision: zero-ops, trivial to
reset/reseed between demo runs. If a genuine reason to move to PostgreSQL
shows up later, it should be a deliberate, explained decision — not a
default upgrade.
"""
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

_connect_args = (
    {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
)

engine = create_engine(settings.database_url, connect_args=_connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def init_db() -> None:
    """Create all tables. Importing app.models first registers every ORM
    class on Base.metadata; see app/models/__init__.py."""
    from app.models import Base  # local import avoids import-order issues

    Base.metadata.create_all(bind=engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency: yields a session, always closes it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
