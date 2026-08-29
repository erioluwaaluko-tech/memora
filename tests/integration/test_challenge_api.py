"""
Integration test: seed -> scan -> challenge, through the real API, using
the established test-isolation fixture pattern (see
test_learner_health_api.py::_isolate_db for why this exists).

In this environment DEMO_MODE=true and no ANTHROPIC_API_KEY is configured
(see .env.example / app/core/config.py defaults), so get_default_provider()
returns None and every challenge generated here goes through the
deterministic fallback path. That's the correct, reliable behavior for a
CI/test environment and matches the hackathon demo's reliability
requirement -- see docs/context_generator.md.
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
from app.models.question import Question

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


def _seed_and_scan(seed_name: str) -> tuple[str, str]:
    seed_resp = client.post("/seed/demo-graph", params={"seed_name": seed_name})
    session_id = seed_resp.json()["session_id"]
    scan_resp = client.post(f"/session/{session_id}/scan")
    concept_id = scan_resp.json()["surfaced_concept_ids"][0]
    return session_id, concept_id


def test_challenge_defaults_to_applied():
    session_id, concept_id = _seed_and_scan("networking")
    resp = client.post(f"/session/{session_id}/challenge/{concept_id}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["context_distance"] == "APPLIED"
    assert body["concept_id"] == concept_id
    assert body["topic_id"] == "firewall_configuration"
    # Deterministic fallback in this environment (no AI key configured).
    assert body["generation_method"] == "template_fallback"
    assert "Firewall Configuration" in body["question_text"]  # explicit topic connection


def test_challenge_applied_and_novel_do_not_leak_concept_name_or_definition():
    """The core retrieval requirement, verified end-to-end on the real
    demo scenario: the learner must retrieve 'Subnetting' themselves."""
    session_id, concept_id = _seed_and_scan("networking")
    concept_resp = client.get(f"/learner/demo_learner/health/{concept_id}")
    assert concept_resp.status_code == 200

    for distance in ("APPLIED", "NOVEL"):
        resp = client.post(
            f"/session/{session_id}/challenge/{concept_id}",
            params={"context_distance": distance},
        )
        assert resp.status_code == 200
        body = resp.json()
        question_text_lower = body["question_text"].lower()
        assert "subnetting" not in question_text_lower, (
            f"{distance} question leaked the concept name: {body['question_text']}"
        )
        assert "dividing a single ip network" not in question_text_lower, (
            f"{distance} question leaked the concept definition: {body['question_text']}"
        )
        # Backend grading fields are still fully informative.
        assert "Subnetting" in body["correct_answer"]


def test_challenge_same_distance():
    session_id, concept_id = _seed_and_scan("networking")
    resp = client.post(f"/session/{session_id}/challenge/{concept_id}", params={"context_distance": "SAME"})
    assert resp.status_code == 200
    assert resp.json()["context_distance"] == "SAME"


def test_challenge_novel_distance():
    session_id, concept_id = _seed_and_scan("networking")
    resp = client.post(f"/session/{session_id}/challenge/{concept_id}", params={"context_distance": "NOVEL"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["context_distance"] == "NOVEL"


def test_challenge_without_prior_scan_returns_404():
    seed_resp = client.post("/seed/demo-graph", params={"seed_name": "networking"})
    session_id = seed_resp.json()["session_id"]
    # No scan() call -- subnetting was never surfaced in this session.
    resp = client.post(f"/session/{session_id}/challenge/subnetting")
    assert resp.status_code == 404
    assert "SCAN" in resp.json()["detail"]


def test_challenge_persists_question_row():
    session_id, concept_id = _seed_and_scan("networking")
    resp = client.post(f"/session/{session_id}/challenge/{concept_id}")
    question_id = resp.json()["question_id"]

    db = _TestSessionLocal()
    try:
        row = db.query(Question).filter_by(id=question_id).one()
        assert row.target_concept_id == concept_id
        assert row.session_id == session_id
        assert row.context_distance == "APPLIED"
        assert row.generation_method == "template_fallback"
        assert row.source_recall_event_id is not None
        assert row.evaluation_criteria  # non-empty
    finally:
        db.close()


def test_biology_seed_challenge_through_full_api_stack():
    """Same portability property, one phase further."""
    session_id, concept_id = _seed_and_scan("biology_portability")
    assert concept_id == "osmosis"
    resp = client.post(f"/session/{session_id}/challenge/{concept_id}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["concept_name"] == "Osmosis"
    assert body["topic_name"] == "Homeostasis"
    assert "Homeostasis" in body["question_text"]
