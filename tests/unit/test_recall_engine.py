"""
Unit tests for scan_topic().

Reproduces the exact demo scenario values from data/seeds/networking.json
by hand-building Concept/LearnerConceptState/graph objects (no DB), to lock
in the calibration: with the seeded values, Subnetting should be the only
concept surfaced when the current topic is Firewall Configuration.

Also reproduces the biology portability seed at this layer (not just the
seed-loader layer) to prove the Recall Engine itself is domain-blind: the
identical scan_topic() function, unmodified, must surface Osmosis under
homeostasis using the same formula.
"""
from datetime import datetime, timedelta

import networkx as nx
import pytest

from app.core.enums import RecallReasonCode
from app.models.concept import Concept
from app.models.learner_state import LearnerConceptState
from app.services.recall_engine import RECALL_THRESHOLD, scan_topic

NOW = datetime(2026, 8, 27, 12, 0, 0)


def _concept(id_, importance, difficulty=0.5) -> Concept:
    return Concept(id=id_, name=id_, definition="...", importance=importance, difficulty=difficulty)


def _state(concept_id, mastery, stability, days_ago, error_rate=0.0) -> LearnerConceptState:
    return LearnerConceptState(
        learner_id="l1",
        concept_id=concept_id,
        mastery=mastery,
        confidence=0.5,
        recall_count=1,
        successful_recalls=1,
        failed_recalls=0,
        error_rate=error_rate,
        stability=stability,
        last_recall_at=NOW - timedelta(days=days_ago),
        status="UNKNOWN",
    )


def _networking_graph_and_concepts():
    concepts = {
        "ip_addressing": _concept("ip_addressing", 0.8),
        "subnetting": _concept("subnetting", 0.85),
        "network_segmentation": _concept("network_segmentation", 0.7),
        "firewall_configuration": _concept("firewall_configuration", 0.9),
    }
    graph = nx.DiGraph()
    for c in concepts.values():
        graph.add_node(c.id, importance=c.importance, difficulty=c.difficulty)
    graph.add_edge("ip_addressing", "subnetting", relation_type="PREREQUISITE_OF", weight=0.9)
    graph.add_edge("subnetting", "network_segmentation", relation_type="APPLIED_IN", weight=0.8)
    graph.add_edge(
        "network_segmentation", "firewall_configuration", relation_type="PREREQUISITE_OF", weight=0.85
    )
    graph.add_edge("subnetting", "firewall_configuration", relation_type="APPLIED_IN", weight=0.75)
    return graph, concepts


def test_demo_scenario_surfaces_only_subnetting():
    graph, concepts = _networking_graph_and_concepts()
    states = {
        "ip_addressing": _state("ip_addressing", mastery=0.8, stability=0.75, days_ago=3),
        "subnetting": _state("subnetting", mastery=0.43, stability=0.37, days_ago=12),
        "network_segmentation": _state(
            "network_segmentation", mastery=0.6, stability=0.55, days_ago=2
        ),
        # firewall_configuration deliberately has no state at all: it's the
        # current topic and has never been recalled.
    }

    result = scan_topic(graph, concepts, states, "firewall_configuration", top_n=1, now=NOW)

    assert result.surfaced_concept_ids == ["subnetting"]

    by_id = {c.concept_id: c for c in result.candidates}
    assert by_id["subnetting"].reason_code == RecallReasonCode.SURFACED
    assert by_id["subnetting"].priority_score >= RECALL_THRESHOLD
    assert by_id["subnetting"].priority_score == pytest.approx(0.659, abs=0.005)

    assert by_id["ip_addressing"].reason_code == RecallReasonCode.BELOW_THRESHOLD
    assert by_id["network_segmentation"].reason_code == RecallReasonCode.BELOW_THRESHOLD

    excluded_by_id = {e.concept_id: e for e in result.excluded}
    assert excluded_by_id["firewall_configuration"].reason_code == RecallReasonCode.IS_CURRENT_TOPIC


def test_subnetting_factor_breakdown_is_fully_populated():
    graph, concepts = _networking_graph_and_concepts()
    states = {"subnetting": _state("subnetting", mastery=0.43, stability=0.37, days_ago=12)}

    result = scan_topic(graph, concepts, states, "firewall_configuration", now=NOW)
    subnetting = next(c for c in result.candidates if c.concept_id == "subnetting")

    factor_names = {f.name for f in subnetting.factors}
    assert factor_names == {
        "forgetting_risk",
        "current_relevance",
        "dependency_importance",
        "mastery_gap",
    }
    # Every factor must carry a human-readable explanation for Why Now (Phase 4).
    assert all(f.description for f in subnetting.factors)
    # subnetting -> firewall_configuration is a direct (1-hop) edge.
    assert subnetting.graph_hops == 1
    assert subnetting.relation_path == ["APPLIED_IN"]


def test_never_recalled_concept_is_excluded_not_scored():
    graph, concepts = _networking_graph_and_concepts()
    states = {}  # no learner state for anything

    result = scan_topic(graph, concepts, states, "firewall_configuration", now=NOW)

    assert result.candidates == []
    excluded_codes = {e.concept_id: e.reason_code for e in result.excluded}
    assert excluded_codes["subnetting"] == RecallReasonCode.NO_RECALL_HISTORY
    assert excluded_codes["ip_addressing"] == RecallReasonCode.NO_RECALL_HISTORY
    assert excluded_codes["network_segmentation"] == RecallReasonCode.NO_RECALL_HISTORY


def test_ungraph_relevant_concept_is_excluded_before_scoring():
    graph, concepts = _networking_graph_and_concepts()
    # Add an isolated concept with no path to the topic at all.
    concepts["unrelated_concept"] = _concept("unrelated_concept", 0.5)
    graph.add_node("unrelated_concept", importance=0.5, difficulty=0.5)
    states = {
        "subnetting": _state("subnetting", mastery=0.43, stability=0.37, days_ago=12),
        "unrelated_concept": _state("unrelated_concept", mastery=0.2, stability=0.2, days_ago=100),
    }

    result = scan_topic(graph, concepts, states, "firewall_configuration", now=NOW)

    scored_ids = {c.concept_id for c in result.candidates}
    assert "unrelated_concept" not in scored_ids
    excluded_codes = {e.concept_id: e.reason_code for e in result.excluded}
    assert excluded_codes["unrelated_concept"] == RecallReasonCode.NOT_GRAPH_RELEVANT


def test_unknown_topic_raises_value_error():
    graph, concepts = _networking_graph_and_concepts()
    with pytest.raises(ValueError, match="not found in the knowledge graph"):
        scan_topic(graph, concepts, {}, "nonexistent_topic", now=NOW)


def test_top_n_limits_surfaced_count():
    """Two concepts both clear the threshold; top_n=1 should surface only
    the higher-scoring one, while the other still appears in `candidates`
    (fully inspectable) tagged BELOW_THRESHOLD rather than SURFACED."""
    graph = nx.DiGraph()
    for cid in ("topic", "x", "y"):
        graph.add_node(cid)
    graph.add_edge("x", "topic", relation_type="APPLIED_IN", weight=0.9)
    graph.add_edge("y", "topic", relation_type="APPLIED_IN", weight=0.9)
    concepts = {
        "topic": _concept("topic", 0.9),
        "x": _concept("x", 0.9),
        "y": _concept("y", 0.9),
    }
    states = {
        "x": _state("x", mastery=0.1, stability=0.1, days_ago=40),  # very at-risk
        "y": _state("y", mastery=0.2, stability=0.15, days_ago=35),  # also at-risk, slightly less
    }

    result = scan_topic(graph, concepts, states, "topic", top_n=1, now=NOW)

    assert len(result.surfaced_concept_ids) == 1
    assert result.surfaced_concept_ids[0] == "x"  # x should score higher than y
    by_id = {c.concept_id: c for c in result.candidates}
    assert by_id["y"].reason_code == RecallReasonCode.BELOW_THRESHOLD


def test_biology_portability_scenario_surfaces_osmosis():
    """
    Identical scan_topic() function, completely different domain: proves
    the Recall Engine itself (not just the seed loader) is domain-blind.
    """
    graph = nx.DiGraph()
    for cid in ("cell_membrane", "osmosis", "homeostasis"):
        graph.add_node(cid)
    graph.add_edge("cell_membrane", "osmosis", relation_type="PREREQUISITE_OF", weight=0.85)
    graph.add_edge("osmosis", "homeostasis", relation_type="APPLIED_IN", weight=0.8)

    concepts = {
        "cell_membrane": _concept("cell_membrane", 0.7),
        "osmosis": _concept("osmosis", 0.75),
        "homeostasis": _concept("homeostasis", 0.85),
    }
    states = {
        "osmosis": _state("osmosis", mastery=0.4, stability=0.3, days_ago=10),
        # cell_membrane has no state -> never recalled -> excluded
    }

    result = scan_topic(graph, concepts, states, "homeostasis", now=NOW)

    assert result.surfaced_concept_ids == ["osmosis"]
    excluded_codes = {e.concept_id: e.reason_code for e in result.excluded}
    assert excluded_codes["cell_membrane"] == RecallReasonCode.NO_RECALL_HISTORY
    assert excluded_codes["homeostasis"] == RecallReasonCode.IS_CURRENT_TOPIC
