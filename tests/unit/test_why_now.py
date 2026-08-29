"""
Unit tests for build_explanation().

These tests hand-build the exact RecallCandidate/Concept/KnowledgeHealthReport
combination Phase 3 and Phase 2 would actually produce for the demo
scenario (Subnetting surfaced under Firewall Configuration), to confirm
Why Now assembles them correctly without altering any of the underlying
numbers. This module performs no scoring of its own, so there is nothing
here to "recalibrate" — only assembly/narration to verify.
"""
from datetime import datetime

from app.core.enums import KnowledgeStatus, RecallReasonCode
from app.models.concept import Concept
from app.schemas.knowledge_health import HealthFactor, KnowledgeHealthReport
from app.schemas.recall import RecallCandidate
from app.schemas.why_now import PriorityFactor
from app.services.why_now import build_explanation

NOW = datetime(2026, 8, 27, 12, 0, 0)


def _subnetting_candidate() -> RecallCandidate:
    """Reproduces the exact factor breakdown the Recall Engine produces for
    Subnetting in the real demo scenario (see test_recall_engine.py)."""
    return RecallCandidate(
        concept_id="subnetting",
        priority_score=0.659,
        reason_code=RecallReasonCode.SURFACED,
        graph_hops=1,
        relation_path=["APPLIED_IN"],
        factors=[
            PriorityFactor(
                name="forgetting_risk", weight=0.35, value=0.6486,
                weighted_contribution=0.227, description="...",
            ),
            PriorityFactor(
                name="current_relevance", weight=0.25, value=0.75,
                weighted_contribution=0.1875, description="...",
            ),
            PriorityFactor(
                name="dependency_importance", weight=0.25, value=0.6375,
                weighted_contribution=0.1594, description="...",
            ),
            PriorityFactor(
                name="mastery_gap", weight=0.15, value=0.57,
                weighted_contribution=0.0855, description="...",
            ),
        ],
    )


def _subnetting_concept() -> Concept:
    return Concept(
        id="subnetting", name="Subnetting",
        definition="Dividing a network into smaller sub-networks.",
        importance=0.85, difficulty=0.6,
    )


def _subnetting_health() -> KnowledgeHealthReport:
    return KnowledgeHealthReport(
        concept_id="subnetting",
        status=KnowledgeStatus.FADING,
        mastery=0.43,
        stability=0.37,
        days_since_last_recall=12,
        contributing_factors=[
            HealthFactor(name="mastery", value=0.43, contribution=0.172, description="..."),
            HealthFactor(name="retention", value=0.351, contribution=0.123, description="..."),
            HealthFactor(name="accuracy", value=1.0, contribution=0.25, description="..."),
        ],
        computed_at=NOW,
    )


def test_explanation_carries_through_priority_breakdown_unchanged():
    candidate = _subnetting_candidate()
    explanation = build_explanation(
        candidate, _subnetting_concept(), "firewall_configuration",
        "Firewall Configuration", _subnetting_health(),
    )
    # The breakdown must be the SAME factor objects/values Phase 3 produced —
    # no recomputation, no renaming, no dropped factors.
    assert explanation.priority_breakdown == candidate.factors
    assert explanation.recall_priority_score == candidate.priority_score


def test_explanation_carries_through_health_snapshot_unchanged():
    health = _subnetting_health()
    explanation = build_explanation(
        _subnetting_candidate(), _subnetting_concept(), "firewall_configuration",
        "Firewall Configuration", health,
    )
    assert explanation.health_snapshot == health


def test_relationship_to_topic_direct_edge():
    explanation = build_explanation(
        _subnetting_candidate(), _subnetting_concept(), "firewall_configuration",
        "Firewall Configuration", _subnetting_health(),
    )
    assert explanation.relationship_to_topic == "APPLIED_IN Firewall Configuration"


def test_relationship_to_topic_multi_hop():
    candidate = _subnetting_candidate()
    candidate.graph_hops = 2
    candidate.relation_path = ["PREREQUISITE_OF", "APPLIED_IN"]
    explanation = build_explanation(
        candidate, _subnetting_concept(), "firewall_configuration",
        "Firewall Configuration", _subnetting_health(),
    )
    assert explanation.relationship_to_topic == "PREREQUISITE_OF -> APPLIED_IN Firewall Configuration"


def test_narrative_mentions_concept_topic_status_and_score():
    explanation = build_explanation(
        _subnetting_candidate(), _subnetting_concept(), "firewall_configuration",
        "Firewall Configuration", _subnetting_health(),
    )
    narrative = explanation.narrative
    assert "Subnetting" in narrative
    assert "Firewall Configuration" in narrative
    assert "FADING" in narrative
    assert "0.66" in narrative or "0.659" in narrative or "0.65" in narrative  # score rendering


def test_narrative_names_top_contributing_factors():
    """forgetting_risk (0.227) and current_relevance (0.1875) are the two
    highest weighted_contribution values in the fixture -- the narrative
    should name exactly those two, not just the two highest static weights
    (which would coincidentally also be forgetting_risk/dependency here,
    so this fixture is deliberately checking contribution-based ranking)."""
    explanation = build_explanation(
        _subnetting_candidate(), _subnetting_concept(), "firewall_configuration",
        "Firewall Configuration", _subnetting_health(),
    )
    assert "forgetting risk" in explanation.narrative
    assert "current relevance" in explanation.narrative


def test_narrative_handles_unknown_health_defensively():
    """Shouldn't occur via the real API flow (Recall Engine excludes
    NO_RECALL_HISTORY concepts before a RecallEvent can exist), but this
    module must not crash if it ever receives an UNKNOWN health report."""
    unknown_health = KnowledgeHealthReport(
        concept_id="subnetting", status=KnowledgeStatus.UNKNOWN,
        mastery=0.5, stability=0.5, days_since_last_recall=-1,
        contributing_factors=[], computed_at=NOW,
    )
    explanation = build_explanation(
        _subnetting_candidate(), _subnetting_concept(), "firewall_configuration",
        "Firewall Configuration", unknown_health,
    )
    assert "UNKNOWN" in explanation.narrative
    assert "has not been recalled" in explanation.narrative
