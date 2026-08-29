"""
Integration test: seed -> scan -> explain, all through the real API,
confirming the full Phase 1-4 chain works end to end and that a
WhyNowExplanationRecord row is actually persisted.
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
from app.models.why_now import WhyNowExplanationRecord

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
    """See tests/integration/test_learner_health_api.py::_isolate_db for
    why this fixture (rather than a bare module-level assignment) exists."""
    app.dependency_overrides[get_db] = _override_get_db
    yield
    app.dependency_overrides.pop(get_db, None)


def test_full_seed_scan_explain_flow():
    seed_resp = client.post("/seed/demo-graph", params={"seed_name": "networking"})
    session_id = seed_resp.json()["session_id"]

    scan_resp = client.post(f"/session/{session_id}/scan")
    assert scan_resp.json()["surfaced_concept_ids"] == ["subnetting"]

    explain_resp = client.get(f"/session/{session_id}/explain/subnetting")
    assert explain_resp.status_code == 200
    body = explain_resp.json()

    assert body["concept_id"] == "subnetting"
    assert body["concept_name"] == "Subnetting"
    assert body["current_topic_id"] == "firewall_configuration"
    assert body["health_snapshot"]["status"] == "FADING"
    assert len(body["priority_breakdown"]) == 4
    assert body["relationship_to_topic"] == "APPLIED_IN Firewall Configuration"
    assert "Subnetting" in body["narrative"]
    assert "FADING" in body["narrative"]

    # Confirm persistence, not just the response.
    db = _TestSessionLocal()
    try:
        records = db.query(WhyNowExplanationRecord).all()
        assert len(records) == 1
        assert records[0].narrative_text == body["narrative"]
        assert records[0].health_snapshot_id is not None
    finally:
        db.close()


def test_explain_without_prior_scan_returns_404():
    seed_resp = client.post("/seed/demo-graph", params={"seed_name": "networking"})
    session_id = seed_resp.json()["session_id"]
    # No scan() call this time.
    resp = client.get(f"/session/{session_id}/explain/subnetting")
    assert resp.status_code == 404
    assert "may not have been surfaced" in resp.json()["detail"]


def test_explain_unknown_session_returns_404():
    resp = client.get("/session/nonexistent/explain/subnetting")
    assert resp.status_code == 404


def test_biology_seed_explain_through_full_api_stack():
    """Same portability property, one phase further: seed -> scan -> explain
    for the unrelated cell-biology domain, through the identical code path."""
    seed_resp = client.post("/seed/demo-graph", params={"seed_name": "biology_portability"})
    session_id = seed_resp.json()["session_id"]

    client.post(f"/session/{session_id}/scan")
    explain_resp = client.get(f"/session/{session_id}/explain/osmosis")

    assert explain_resp.status_code == 200
    body = explain_resp.json()
    assert body["concept_name"] == "Osmosis"
    assert body["current_topic_id"] == "homeostasis"
