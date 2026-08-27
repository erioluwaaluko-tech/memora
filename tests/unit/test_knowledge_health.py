"""
Unit tests for the Knowledge Health heuristic.

Tests call compute_health() directly with hand-built Concept/LearnerConceptState
objects (no DB needed) since it's a pure function — this is exactly the
design payoff of keeping computation separate from persistence.
"""
from datetime import datetime, timedelta

import pytest

from app.core.enums import KnowledgeStatus
from app.models.concept import Concept
from app.models.learner_state import LearnerConceptState
from app.services.knowledge_health import compute_health


def _concept(**overrides) -> Concept:
    defaults = dict(id="c1", name="Concept", definition="...", importance=0.7, difficulty=0.5)
    defaults.update(overrides)
    return Concept(**defaults)


def _state(**overrides) -> LearnerConceptState:
    defaults = dict(
        learner_id="l1",
        concept_id="c1",
        mastery=0.5,
        confidence=0.5,
        recall_count=0,
        successful_recalls=0,
        failed_recalls=0,
        error_rate=0.0,
        stability=0.5,
        last_recall_at=None,
        status=KnowledgeStatus.UNKNOWN.value,
    )
    defaults.update(overrides)
    return LearnerConceptState(**defaults)


NOW = datetime(2026, 8, 27, 12, 0, 0)


def test_zero_recall_count_is_unknown():
    report = compute_health(_state(recall_count=0, last_recall_at=None), _concept(), now=NOW)
    assert report.status == KnowledgeStatus.UNKNOWN
    assert report.days_since_last_recall == -1


def test_recent_high_mastery_is_strong():
    state = _state(
        mastery=0.9, stability=0.85, error_rate=0.0, recall_count=3,
        last_recall_at=NOW - timedelta(days=2),
    )
    report = compute_health(state, _concept(), now=NOW)
    assert report.status == KnowledgeStatus.STRONG
    assert len(report.contributing_factors) == 3
    assert {f.name for f in report.contributing_factors} == {"mastery", "retention", "accuracy"}


def test_demo_subnetting_scenario_is_fading():
    """
    Reproduces the exact demo scenario values from data/seeds/networking.json
    to lock in the calibration: mastery 0.43, stability 0.37, 12 days since
    last recall, no recorded errors -> FADING, matching the seed's intent.
    """
    state = _state(
        mastery=0.43, stability=0.37, error_rate=0.0, recall_count=1,
        last_recall_at=NOW - timedelta(days=12),
    )
    report = compute_health(state, _concept(id="subnetting"), now=NOW)
    assert report.status == KnowledgeStatus.FADING
    assert report.days_since_last_recall == 12


def test_long_decayed_low_mastery_is_weak():
    state = _state(
        mastery=0.2, stability=0.2, error_rate=0.5, recall_count=2,
        last_recall_at=NOW - timedelta(days=40),
    )
    report = compute_health(state, _concept(), now=NOW)
    assert report.status == KnowledgeStatus.WEAK


def test_recently_recalled_low_mastery_is_learning_not_fading():
    """
    Low mastery but very recently recalled and low forgetting risk should
    read as still-in-progress (LEARNING), not decayed (FADING/WEAK) — the
    temporal carve-out exists specifically to avoid this misclassification.
    """
    state = _state(
        mastery=0.3, stability=0.5, error_rate=0.0, recall_count=1,
        last_recall_at=NOW - timedelta(days=1),
    )
    report = compute_health(state, _concept(), now=NOW)
    assert report.status == KnowledgeStatus.LEARNING


def test_factor_contributions_sum_to_health_score_ordering():
    """The three factor contributions should sum to a value consistent with
    the resulting status tier (sanity check on the weighted-sum arithmetic)."""
    state = _state(
        mastery=0.6, stability=0.6, error_rate=0.1, recall_count=1,
        last_recall_at=NOW - timedelta(days=5),
    )
    report = compute_health(state, _concept(), now=NOW)
    total = sum(f.contribution for f in report.contributing_factors)
    assert 0.0 <= total <= 1.0
    # STABLE threshold is 0.60 -- this scenario should land at/above it
    assert report.status in (KnowledgeStatus.STABLE, KnowledgeStatus.STRONG)


def test_forgetting_risk_scales_with_stability():
    """Lower stability should mean higher forgetting risk for the same gap,
    which should never produce a HEALTHIER status than the higher-stability case."""
    low_stability = _state(
        mastery=0.5, stability=0.2, error_rate=0.0, recall_count=1,
        last_recall_at=NOW - timedelta(days=10),
    )
    high_stability = _state(
        mastery=0.5, stability=0.9, error_rate=0.0, recall_count=1,
        last_recall_at=NOW - timedelta(days=10),
    )
    low_report = compute_health(low_stability, _concept(), now=NOW)
    high_report = compute_health(high_stability, _concept(), now=NOW)

    low_retention = next(f.value for f in low_report.contributing_factors if f.name == "retention")
    high_retention = next(f.value for f in high_report.contributing_factors if f.name == "retention")
    assert high_retention > low_retention
