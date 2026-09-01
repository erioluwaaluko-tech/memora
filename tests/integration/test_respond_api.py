"""
Integration test: seed -> scan -> challenge -> respond, through the real
API, confirming the full Phase 1-6 chain works end to end and that an
Assessment row is actually persisted.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_db
from app.main import app
from app.models import Base
from app.models.assessment import Assessment

_engine = create_engine(
    "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
)
Base.metadata.create_all(bind=_engine)
_TestSessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False)


def _override_get_db():
    db = _TestSessionLocal()
    try:
        yield db
    finally:
        db.close()


client = TestClient(app)


@pytest.fixture(autouse=True)
def _isolate_db():
    app.dependency_overrides[get_db] = _override_get_db
    yield
    app.dependency_overrides.pop(get_db, None)


def _seed_scan_challenge(context_distance: str = "APPLIED") -> tuple[str, str]:
    seed_resp = client.post("/seed/demo-graph", params={"seed_name": "networking"})
    session_id = seed_resp.json()["session_id"]
    scan_resp = client.post(f"/session/{session_id}/scan")
    concept_id = scan_resp.json()["surfaced_concept_ids"][0]
    challenge_resp = client.post(
        f"/session/{session_id}/challenge/{concept_id}",
        params={"context_distance": context_distance},
    )
    question_id = challenge_resp.json()["question_id"]
    return session_id, question_id


def test_full_seed_scan_challenge_respond_flow_correct_answer():
    session_id, question_id = _seed_scan_challenge()
    resp = client.post(
        f"/session/{session_id}/respond/{question_id}",
        json={"answer": (
            "You could divide the network into smaller pieces, giving each "
            "department its own separate range, so firewall rules can be "
            "written per range instead of per device."
        )},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_correct"] is True
    assert body["outcome"] == "APPLICATION_SUCCESS"
    assert body["needs_intervention"] is False
    assert body["question_id"] == question_id
    assert body["concept_name"] == "Subnetting"
    assert body["topic_name"] == "Firewall Configuration"

    db = _TestSessionLocal()
    try:
        rows = db.query(Assessment).filter_by(question_id=question_id).all()
        assert len(rows) == 1
        assert rows[0].is_correct is True
        assert rows[0].concept_understanding_score is not None
        assert rows[0].topic_engagement_score is not None
    finally:
        db.close()


def test_full_flow_names_concept_without_applying_fails():
    session_id, question_id = _seed_scan_challenge()
    resp = client.post(
        f"/session/{session_id}/respond/{question_id}",
        json={"answer": "The concept is Subnetting."},
    )
    body = resp.json()
    assert body["is_correct"] is False
    assert body["outcome"] == "APPLICATION_FAILURE"
    assert body["needs_intervention"] is True
    assert body["concept_understanding_score"] == 1.0
    assert body["topic_engagement_score"] < 0.06


def test_respond_unknown_question_returns_404():
    seed_resp = client.post("/seed/demo-graph", params={"seed_name": "networking"})
    session_id = seed_resp.json()["session_id"]
    resp = client.post(f"/session/{session_id}/respond/nonexistent-id", json={"answer": "anything"})
    assert resp.status_code == 404


def test_respond_unknown_session_returns_404():
    resp = client.post("/session/nonexistent/respond/nonexistent", json={"answer": "anything"})
    assert resp.status_code == 404


def test_novel_flow_through_full_api():
    session_id, question_id = _seed_scan_challenge(context_distance="NOVEL")
    resp = client.post(
        f"/session/{session_id}/respond/{question_id}",
        json={"answer": (
            "Imagine organizing hotel room numbers so each floor's rooms "
            "share a prefix -- you'd divide the overall numbering range "
            "into smaller blocks per floor, the same idea as splitting an "
            "address space into smaller ranges."
        )},
    )
    body = resp.json()
    assert body["outcome"] == "TRANSFER_SUCCESS"
    assert body["topic_engagement_score"] is None
    assert body["transfer_level"] is not None


def test_assessment_model_methodology_endpoint():
    resp = client.get("/assessment-model")
    assert resp.status_code == 200
    body = resp.json()
    assert body["model_type"] == "heuristic_deterministic"
    assert len(body["limitations"]) > 0
    assert any("zero-overlap" in lim.lower() or "cannot reliably recognize" in lim.lower()
               for lim in body["limitations"])


def test_biology_seed_respond_through_full_api_stack():
    """Same portability property, one phase further."""
    seed_resp = client.post("/seed/demo-graph", params={"seed_name": "biology_portability"})
    session_id = seed_resp.json()["session_id"]
    client.post(f"/session/{session_id}/scan")
    challenge_resp = client.post(f"/session/{session_id}/challenge/osmosis")
    question_id = challenge_resp.json()["question_id"]

    resp = client.post(
        f"/session/{session_id}/respond/{question_id}",
        json={"answer": "I'm not sure, maybe something about cells moving water around."},
    )
    assert resp.status_code == 200
    assert resp.json()["concept_name"] == "Osmosis"
