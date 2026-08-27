"""
Knowledge Graph service.

Builds an in-memory NetworkX DiGraph from Concept/ConceptRelationship rows
and provides the graph-relevance traversal the Recall Engine (Phase 3) uses
to filter candidates BEFORE scoring.

DOMAIN-BLIND BY CONSTRUCTION: every function here operates purely on graph
topology — node ids, edge relation types, edge weights. Nothing reads a
concept's name, definition, or metadata to make a decision. Swapping the
cybersecurity seed for the biology seed changes only the data flowing
through these functions, never their logic. See
tests/unit/test_knowledge_graph.py for a test against a graph with entirely
synthetic node ids, which is the concrete proof of this property.
"""
from collections import deque
from dataclasses import dataclass, field

import networkx as nx

from app.models.concept import Concept
from app.models.relationship import ConceptRelationship


def build_graph(concepts: list[Concept], relationships: list[ConceptRelationship]) -> nx.DiGraph:
    """
    Build a directed graph: node = concept id (carrying importance/difficulty
    as node attributes), edge = a relationship, directed source -> target,
    carrying relation_type and weight as edge attributes.
    """
    graph = nx.DiGraph()
    for concept in concepts:
        graph.add_node(concept.id, importance=concept.importance, difficulty=concept.difficulty)
    for rel in relationships:
        # If a seed somehow authors the same (source, target) pair twice,
        # the later one wins. Acceptable for MVP; seed validation could
        # reject duplicates outright if this ever becomes a real problem.
        graph.add_edge(
            rel.source_concept_id,
            rel.target_concept_id,
            relation_type=rel.relation_type,
            weight=rel.weight,
        )
    return graph


@dataclass
class GraphPath:
    """
    The path found from a candidate concept to the current topic, walking
    edges in whatever direction they were authored (i.e. "this concept
    leads into the topic," regardless of relation type). Only one path per
    concept is recorded — the shortest one found by breadth-first search.
    If multiple paths of the same shortest length exist, an arbitrary one
    (BFS traversal order) is used; this does not search for the
    highest-weight path among equal-length alternatives. Documented as a
    known simplification in docs/recall_engine.md.
    """

    hops: int
    weight_product: float
    relation_types: list[str] = field(default_factory=list)


def find_relevant_concepts(
    graph: nx.DiGraph, topic_id: str, *, max_hops: int
) -> dict[str, GraphPath]:
    """
    Find every concept with a path leading INTO `topic_id` (i.e. concepts
    that are, directly or transitively, a prerequisite of / applied in /
    depended on by / part of / related to the topic), up to `max_hops`
    edges away. Returns a dict of concept_id -> GraphPath for every concept
    found; the topic itself and unreachable concepts are simply absent from
    the result — the caller (Recall Engine) decides what that absence means.

    This is a pure graph-topology traversal: it never inspects what kind of
    thing a node represents, only how nodes are connected.
    """
    if topic_id not in graph:
        return {}

    reversed_graph = graph.reverse(copy=False)
    relevant: dict[str, GraphPath] = {}
    visited = {topic_id}
    queue: deque[tuple[str, int, float, list[str]]] = deque([(topic_id, 0, 1.0, [])])

    while queue:
        node, hops, weight_product, rel_types = queue.popleft()
        if hops >= max_hops:
            continue
        for neighbor in reversed_graph.successors(node):
            if neighbor in visited:
                continue
            edge_data = reversed_graph.get_edge_data(node, neighbor)
            new_weight_product = weight_product * edge_data["weight"]
            # rel_types accumulates in topic-outward walking order internally
            # (needed so extending the BFS keeps appending correctly); it's
            # reversed below only at the point of storing into GraphPath, so
            # the externally-visible order reads naturally as
            # "concept -> ... -> topic" (e.g. PREREQUISITE_OF then
            # APPLIED_IN), which is what a "Why Now?" explanation (Phase 4)
            # wants to narrate.
            new_rel_types = rel_types + [edge_data["relation_type"]]
            new_hops = hops + 1

            visited.add(neighbor)
            relevant[neighbor] = GraphPath(
                hops=new_hops,
                weight_product=new_weight_product,
                relation_types=list(reversed(new_rel_types)),
            )
            queue.append((neighbor, new_hops, new_weight_product, new_rel_types))

    return relevant
