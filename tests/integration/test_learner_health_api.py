"""
Integration test: seed a graph through the real API, then read Knowledge
Health back through the real API — exercising the full stack (routes ->
services -> repositories -> DB) rather than calling functions directly.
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
    """
    Scope this module's DB override to only be active while this module's
    own tests run. Without this, a bare module-level
    `app.dependency_overrides[get_db] = ...` persists for the rest of the
    pytest session (dependency_overrides is a plain dict on the shared
    `app` instance), so whichever integration test file happens to be
    imported last during collection silently "wins" for every other file's
    tests too — a pre-existing test-infrastructure bug, unrelated to any
    Phase 1-3 application logic, exposed once a third integration test
    file was added in Phase 4.
    """
    app.dependency_overrides[get_db] = _override_get_db
    yield
    app.dependency_overrides.pop(get_db, None)


def test_full_seed_then_health_flow():
    resp = client.post("/seed/demo-graph", params={"seed_name": "networking"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["learner_id"] == "demo_learner"

    # Summary view
    resp = client.get("/learner/demo_learner/health")
    assert resp.status_code == 200
    summary = resp.json()
    assert summary["concept_count"] == 4
    statuses = {c["concept_id"]: c["status"] for c in summary["concepts"]}
    assert statuses["subnetting"] == "FADING"
    assert statuses["firewall_configuration"] == "UNKNOWN"

    # Detail view, with full factor breakdown
    resp = client.get("/learner/demo_learner/health/subnetting")
    assert resp.status_code == 200
    detail = resp.json()
    assert detail["status"] == "FADING"
    assert len(detail["contributing_factors"]) == 3
    factor_names = {f["name"] for f in detail["contributing_factors"]}
    assert factor_names == {"mastery", "retention", "accuracy"}


def test_health_detail_404_for_unknown_learner():
    resp = client.get("/learner/nonexistent_learner/health/subnetting")
    assert resp.status_code == 404


def test_health_summary_404_for_unknown_learner():
    resp = client.get("/learner/totally_made_up/health")
    assert resp.status_code == 404


def test_health_model_methodology_endpoint():
    """
    The static, non-learner-specific methodology endpoint — Memora's own
    'show your work' surface for the Knowledge Health heuristic.
    """
    resp = client.get("/health-model")
    assert resp.status_code == 200
    body = resp.json()
    assert body["model_type"] == "heuristic_estimate"
    assert len(body["factors"]) == 3
    assert abs(sum(f["weight"] for f in body["factors"]) - 1.0) < 1e-6
    assert len(body["limitations"]) > 0


def test_health_detail_response_includes_disclaimer():
    client.post("/seed/demo-graph", params={"seed_name": "networking"})
    resp = client.get("/learner/demo_learner/health/subnetting")
    assert resp.status_code == 200
    body = resp.json()
    assert body["model_type"] == "heuristic_estimate"
    assert "not" in body["disclaimer"].lower()
