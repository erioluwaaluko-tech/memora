from fastapi import FastAPI

from app.api.routes import assessment_methodology, health_methodology, learner, recall_methodology, seed, session
from app.core.config import settings
from app.core.logging import setup_logging
from app.db.database import init_db

setup_logging()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="Memora — an AI learning system built around the Learning Loop.",
)


@app.on_event("startup")
def on_startup() -> None:
    init_db()


@app.get("/healthz", tags=["meta"])
def healthz() -> dict:
    """API liveness check. Not to be confused with learner Knowledge Health."""
    return {"status": "ok"}


app.include_router(seed.router)
app.include_router(learner.router)
app.include_router(health_methodology.router)
app.include_router(session.router)
app.include_router(recall_methodology.router)
app.include_router(assessment_methodology.router)
