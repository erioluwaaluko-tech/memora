"""
Tests for the explicit heuristic-framing additions to Knowledge Health:
the self-documenting disclaimer field on every report, and the standalone
methodology payload/endpoint.

These deliberately do NOT re-test the underlying formula (see
test_knowledge_health.py) — the algorithm is unchanged. This file only
covers the new documentation/framing surface.
"""
from datetime import datetime, timedelta

from app.core.enums import KnowledgeStatus
from app.models.concept import Concept
from app.models.learner_state import LearnerConceptState
from app.schemas.knowledge_health import HEURISTIC_DISCLAIMER
from app.services.knowledge_health import (
    MODEL_LIMITATIONS,
    WEIGHT_ACCURACY,
    WEIGHT_MASTERY,
    WEIGHT_RETENTION,
    compute_health,
    get_methodology,
)

NOW = datetime(2026, 8, 27, 12, 0, 0)


def _concept(**overrides) -> Concept:
    defaults = dict(id="c1", name="Concept", definition="...", importance=0.7, difficulty=0.5)
    defaults.update(overrides)
    return Concept(**defaults)


def _state(**overrides) -> LearnerConceptState:
    defaults = dict(
        learner_id="l1", concept_id="c1", mastery=0.5, confidence=0.5, recall_count=1,
        successful_recalls=1, failed_recalls=0, error_rate=0.0, stability=0.5,
        last_recall_at=NOW - timedelta(days=5), status=KnowledgeStatus.UNKNOWN.value,
    )
    defaults.update(overrides)
    return LearnerConceptState(**defaults)


def test_report_carries_heuristic_disclaimer_by_default():
    report = compute_health(_state(), _concept(), now=NOW)
    assert report.model_type == "heuristic_estimate"
    assert report.disclaimer == HEURISTIC_DISCLAIMER
    assert "not" in report.disclaimer.lower()
    assert "measurement" in report.disclaimer.lower()


def test_unknown_status_report_also_carries_disclaimer():
    """Even the zero-recall-history (UNKNOWN) path must be self-documenting."""
    report = compute_health(_state(recall_count=0, last_recall_at=None), _concept(), now=NOW)
    assert report.status == KnowledgeStatus.UNKNOWN
    assert report.model_type == "heuristic_estimate"
    assert report.disclaimer == HEURISTIC_DISCLAIMER


def test_retention_factor_description_is_explicitly_hedged():
    report = compute_health(_state(), _concept(), now=NOW)
    retention_factor = next(f for f in report.contributing_factors if f.name == "retention")
    desc_lower = retention_factor.description.lower()
    assert "modeled assumption" in desc_lower
    assert "not a measured value" in desc_lower


def test_methodology_weights_sum_to_one():
    assert round(WEIGHT_MASTERY + WEIGHT_RETENTION + WEIGHT_ACCURACY, 6) == 1.0


def test_methodology_payload_is_well_formed():
    methodology = get_methodology()
    assert methodology.model_type == "heuristic_estimate"
    assert len(methodology.factors) == 3
    factor_weights = sum(f.weight for f in methodology.factors)
    assert round(factor_weights, 6) == 1.0

    assert set(methodology.status_thresholds.keys()) == {"STRONG", "STABLE", "FADING", "WEAK"}
    assert methodology.decay_window_days > 0

    assert len(methodology.limitations) == len(MODEL_LIMITATIONS)
    assert all(isinstance(item, str) and item for item in methodology.limitations)
    # Spot-check the core epistemic claim is actually present, not just any text
    joined = " ".join(methodology.limitations).lower()
    assert "not a scientifically validated" in joined
