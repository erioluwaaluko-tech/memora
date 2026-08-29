"""
Why Now service — Phase 4 (SURFACE).

PURE ASSEMBLY, NOT COMPUTATION. This module builds a WhyNowExplanation
entirely from values already produced elsewhere:

  - priority_breakdown, relationship_to_topic: taken directly from the
    RecallCandidate that Phase 3 already scored and persisted (deserialized
    verbatim from RecallEvent.reasoning — see app.db.repositories.recall_repo).
  - health_snapshot: produced by calling app.services.knowledge_health.
    compute_health() — the exact same function, same signature, that
    Knowledge Health's own API routes call. Not reimplemented here.

Phase 1-3 are a protected architectural baseline. This module must never
duplicate or diverge from app.services.recall_engine or
app.services.knowledge_health. If a number needed here doesn't already
exist in one of those two places, that's a sign the request belongs in a
different phase, not a license to compute a second version of it here.

The only genuinely new logic in this file is human-readable narration:
turning already-computed numbers into a sentence. The narrative is fully
deterministic (string templates over structured data) — never an LLM call
— so the same recall event produces the exact same explanation every time
it's replayed. See the original design rationale: this is a
reliability-critical, judge-facing surface.
"""
from app.core.enums import RelationType
from app.models.concept import Concept
from app.schemas.knowledge_health import KnowledgeHealthReport
from app.schemas.recall import RecallCandidate
from app.schemas.why_now import WhyNowExplanation

_RELATION_PHRASES: dict[str, str] = {
    RelationType.PREREQUISITE_OF.value: "a prerequisite of",
    RelationType.DEPENDS_ON.value: "a dependency of",
    RelationType.APPLIED_IN.value: "applied in",
    RelationType.PART_OF.value: "part of",
    RelationType.RELATED_TO.value: "related to",
}


def build_explanation(
    candidate: RecallCandidate,
    concept: Concept,
    topic_id: str,
    topic_name: str,
    health_report: KnowledgeHealthReport,
) -> WhyNowExplanation:
    """
    Assemble a WhyNowExplanation. `candidate` must be the RecallCandidate
    Phase 3 already produced for this concept (typically deserialized from
    a persisted RecallEvent.reasoning). `health_report` must come from
    app.services.knowledge_health.compute_health() — not recomputed here.
    """
    relationship_to_topic = _build_relationship_to_topic(candidate, topic_name)
    narrative = _build_narrative(candidate, concept, topic_name, health_report)

    return WhyNowExplanation(
        concept_id=concept.id,
        concept_name=concept.name,
        current_topic_id=topic_id,
        recall_priority_score=candidate.priority_score,
        priority_breakdown=candidate.factors,
        health_snapshot=health_report,
        relationship_to_topic=relationship_to_topic,
        narrative=narrative,
    )


def _build_relationship_to_topic(candidate: RecallCandidate, topic_name: str) -> str:
    """
    Short, literal label — e.g. 'APPLIED_IN Firewall Configuration' for a
    direct edge. For multi-hop connections, the full relation chain,
    e.g. 'PREREQUISITE_OF -> APPLIED_IN Firewall Configuration'.
    `relation_path` is already in concept-to-topic order (see Phase 3's
    knowledge_graph.find_relevant_concepts), so no reordering is needed here.
    """
    return " -> ".join(candidate.relation_path) + f" {topic_name}"


def _build_narrative(
    candidate: RecallCandidate,
    concept: Concept,
    topic_name: str,
    health_report: KnowledgeHealthReport,
) -> str:
    # Relationship clause
    if candidate.graph_hops == 1:
        phrase = _RELATION_PHRASES.get(candidate.relation_path[0], "connected to")
        relationship_clause = f"{concept.name} is {phrase} {topic_name}."
    else:
        relationship_clause = (
            f"{concept.name} is connected to {topic_name} through a "
            f"{candidate.graph_hops}-step relationship "
            f"({' -> '.join(candidate.relation_path)})."
        )

    # Health clause. days_since_last_recall == -1 is compute_health()'s
    # sentinel for "no recall history" (KnowledgeStatus.UNKNOWN); this
    # shouldn't occur in practice since the Recall Engine already excludes
    # NO_RECALL_HISTORY concepts before a RecallEvent can even be created,
    # but is handled defensively rather than assumed away.
    if health_report.days_since_last_recall < 0:
        health_clause = f"Its status is {health_report.status.value} — it has not been recalled yet."
    else:
        health_clause = (
            f"Its status is {health_report.status.value} (mastery {health_report.mastery:.2f}, "
            f"stability {health_report.stability:.2f}, last recalled "
            f"{health_report.days_since_last_recall} day(s) ago)."
        )

    # Priority clause: name the two factors that actually drove this score
    # the most (by weighted_contribution), not just the two with the
    # highest static weight — more informative when values diverge from
    # the default ordering.
    top_factors = sorted(candidate.factors, key=lambda f: f.weighted_contribution, reverse=True)[:2]
    factor_phrases = [
        f"{f.name.replace('_', ' ')} (contributing {f.weighted_contribution:.2f})"
        for f in top_factors
    ]
    priority_clause = (
        f"It scored {candidate.priority_score:.2f} recall priority, driven mainly by "
        f"{' and '.join(factor_phrases)}."
    )

    return f"{relationship_clause} {health_clause} {priority_clause}"
