"""
Integration test: seed the demo graph through the real API, then run SCAN
through the real API, and verify both the response shape and that a
RecallEvent row was actually persisted for the surfaced concept.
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
from app.models.recall_event import RecallEvent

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


def test_seed_then_scan_surfaces_subnetting_and_persists_recall_event():
    seed_resp = client.post("/seed/demo-graph", params={"seed_name": "networking"})
    assert seed_resp.status_code == 200
    session_id = seed_resp.json()["session_id"]

    scan_resp = client.post(f"/session/{session_id}/scan")
    assert scan_resp.status_code == 200
    body = scan_resp.json()

    assert body["surfaced_concept_ids"] == ["subnetting"]
    assert body["topic_id"] == "firewall_configuration"
    assert body["model_type"] == "heuristic_decision_signal"

    # Every concept in the graph should be accounted for, either scored or excluded.
    scored_ids = {c["concept_id"] for c in body["candidates"]}
    excluded_ids = {e["concept_id"] for e in body["excluded"]}
    assert scored_ids | excluded_ids == {
        "ip_addressing", "subnetting", "network_segmentation", "firewall_configuration",
    }

    # Confirm a RecallEvent was actually persisted, not just returned in the response.
    db = _TestSessionLocal()
    try:
        events = db.query(RecallEvent).filter_by(session_id=session_id).all()
        assert len(events) == 1
        assert events[0].concept_id == "subnetting"
        assert events[0].loop_status == "SCANNED"
        assert "forgetting_risk" in events[0].reasoning  # serialized factor breakdown present
    finally:
        db.close()


def test_scan_unknown_session_returns_404():
    resp = client.post("/session/nonexistent-session-id/scan")
    assert resp.status_code == 404


def test_recall_model_methodology_endpoint():
    resp = client.get("/recall-model")
    assert resp.status_code == 200
    body = resp.json()
    assert body["model_type"] == "heuristic_decision_signal"
    assert len(body["factors"]) == 4
    assert len(body["reason_codes"]) == 5


def test_biology_seed_scan_through_full_api_stack():
    """Same portability property, exercised through the full API this time."""
    seed_resp = client.post("/seed/demo-graph", params={"seed_name": "biology_portability"})
    assert seed_resp.status_code == 200
    session_id = seed_resp.json()["session_id"]

    scan_resp = client.post(f"/session/{session_id}/scan")
    assert scan_resp.status_code == 200
    body = scan_resp.json()
    assert body["surfaced_concept_ids"] == ["osmosis"]
