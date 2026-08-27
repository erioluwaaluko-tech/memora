"""
Unit tests for build_graph() and find_relevant_concepts().

Includes a deliberately synthetic graph with nonsense node ids
("widget_a", "widget_b"...) to prove the traversal logic is genuinely
domain-blind — it has no idea whether it's looking at networking concepts,
biology concepts, or arbitrary widgets, because it never looks at anything
but node ids and edge attributes.
"""
import networkx as nx

from app.services.knowledge_graph import GraphPath, find_relevant_concepts


def _graph_from_edges(edges: list[tuple[str, str, str, float]]) -> nx.DiGraph:
    """edges: list of (source, target, relation_type, weight)"""
    g = nx.DiGraph()
    for source, target, relation_type, weight in edges:
        g.add_node(source)
        g.add_node(target)
        g.add_edge(source, target, relation_type=relation_type, weight=weight)
    return g


def test_direct_predecessor_is_one_hop():
    graph = _graph_from_edges([("a", "b", "PREREQUISITE_OF", 0.9)])
    result = find_relevant_concepts(graph, "b", max_hops=3)
    assert "a" in result
    assert result["a"].hops == 1
    assert result["a"].weight_product == 0.9
    assert result["a"].relation_types == ["PREREQUISITE_OF"]


def test_transitive_predecessor_multiplies_weights():
    graph = _graph_from_edges(
        [
            ("a", "b", "PREREQUISITE_OF", 0.9),
            ("b", "c", "APPLIED_IN", 0.8),
        ]
    )
    result = find_relevant_concepts(graph, "c", max_hops=3)
    assert result["b"].hops == 1
    assert result["a"].hops == 2
    assert result["a"].weight_product == 0.9 * 0.8
    assert result["a"].relation_types == ["PREREQUISITE_OF", "APPLIED_IN"]


def test_beyond_max_hops_is_excluded():
    graph = _graph_from_edges(
        [
            ("a", "b", "PREREQUISITE_OF", 0.9),
            ("b", "c", "APPLIED_IN", 0.8),
            ("c", "d", "APPLIED_IN", 0.7),
        ]
    )
    result = find_relevant_concepts(graph, "d", max_hops=2)
    assert "c" in result
    assert "b" in result
    assert "a" not in result  # 3 hops away, beyond max_hops=2


def test_unconnected_concept_is_absent():
    graph = _graph_from_edges([("a", "b", "PREREQUISITE_OF", 0.9)])
    graph.add_node("z")  # isolated node, no edges at all
    result = find_relevant_concepts(graph, "b", max_hops=3)
    assert "z" not in result


def test_successor_direction_is_not_relevant():
    """b -> c means b leads INTO c. When the topic is b, c should NOT be
    considered relevant (c is downstream of the topic, not feeding into it)."""
    graph = _graph_from_edges([("a", "b", "PREREQUISITE_OF", 0.9), ("b", "c", "APPLIED_IN", 0.8)])
    result = find_relevant_concepts(graph, "b", max_hops=3)
    assert "a" in result
    assert "c" not in result


def test_topic_not_in_graph_returns_empty():
    graph = _graph_from_edges([("a", "b", "PREREQUISITE_OF", 0.9)])
    assert find_relevant_concepts(graph, "nonexistent", max_hops=3) == {}


def test_domain_blind_with_synthetic_widget_graph():
    """
    The traversal logic has no idea these are 'widgets' rather than
    networking or biology concepts. Same shape as the real demo graph
    (a chain of 4 with one extra direct edge), entirely different labels.
    """
    graph = _graph_from_edges(
        [
            ("widget_alpha", "widget_beta", "PREREQUISITE_OF", 0.9),
            ("widget_beta", "widget_gamma", "APPLIED_IN", 0.8),
            ("widget_gamma", "widget_delta", "PREREQUISITE_OF", 0.85),
            ("widget_beta", "widget_delta", "APPLIED_IN", 0.75),
        ]
    )
    result = find_relevant_concepts(graph, "widget_delta", max_hops=3)

    assert result["widget_beta"] == GraphPath(
        hops=1, weight_product=0.75, relation_types=["APPLIED_IN"]
    )
    assert result["widget_gamma"] == GraphPath(
        hops=1, weight_product=0.85, relation_types=["PREREQUISITE_OF"]
    )
    assert result["widget_alpha"].hops == 2
