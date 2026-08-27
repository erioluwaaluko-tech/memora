"""
Recall Engine — Phase 3 (SCAN).

Decides which previously-learned concepts, if any, should be surfaced right
now given the learner's current topic. This is the entire "SCAN" stage of
the Memora Learning Loop. CHALLENGE (question generation) is explicitly out
of scope here — see docs/recall_engine.md.

DOMAIN-BLIND BY CONSTRUCTION: scoring uses only graph topology (from
knowledge_graph.py), tracked learner state (mastery, stability, recall
history, error_rate), and concept.importance — fields that exist
identically regardless of domain. Nothing here reads a concept's name,
definition, or metadata.

SHARED SIGNAL CONTRACT: forgetting risk is computed by
app.services.decay.compute_forgetting_risk — the exact same function
Knowledge Health uses, with the exact same inputs (days_since_last_recall,
stability). This module defines no competing notion of "at risk." See the
contract comment at the top of decay.py.

GRAPH RELEVANCE FILTERS BEFORE SCORING: a concept is only scored at all if
it has a path to the current topic within MAX_RELEVANCE_HOPS. Concepts with
no such path are excluded outright (NOT_GRAPH_RELEVANT) — the Recall
Priority formula is never even evaluated for them. This is deliberate: an
importance-weighted score computed for an unrelated concept would be
meaningless noise, not a low-confidence signal.

Every candidate's full scoring breakdown and every excluded concept's
reason code are returned — the complete recall decision is inspectable by
construction, which is what the future "Why Now?" explanation (Phase 4)
will read directly, with no recomputation needed.
"""
from datetime import datetime

import networkx as nx

from app.core.enums import RecallReasonCode
from app.models.concept import Concept
from app.models.learner_state import LearnerConceptState
from app.schemas.recall import (
    ExcludedConcept,
    PriorityFactor,
    RecallCandidate,
    RecallMethodology,
    RecallMethodologyFactor,
    RecallScanResult,
)
from app.services.decay import compute_forgetting_risk
from app.services.knowledge_graph import GraphPath, find_relevant_concepts

# Weighted-sum weights (same rationale as Knowledge Health: weighted sum,
# not multiplicative, so one low factor doesn't crush the whole score to
# near-zero). Weights sum to 1.0. These are the exact weights from the
# original Recall Priority design.
WEIGHT_FORGETTING_RISK = 0.35
WEIGHT_CURRENT_RELEVANCE = 0.25
WEIGHT_DEPENDENCY_IMPORTANCE = 0.25
WEIGHT_MASTERY_GAP = 0.15

# A concept scoring at or above this is surfaced (subject to top_n).
# Fixed cutoff chosen for demo calibration, not adaptive per learner/domain.
RECALL_THRESHOLD = 0.55

# How many edges away from the current topic a concept can be and still be
# considered graph-relevant at all.
MAX_RELEVANCE_HOPS = 3

# Per-hop multiplicative discount applied to current_relevance (but NOT to
# dependency_importance — see _score_candidate for the rationale).
HOP_DECAY = 0.7

# Canonical, single-sourced explanation text per reason code. Used both to
# build ExcludedConcept.explanation and to populate the methodology payload,
# so the two can never drift apart.
REASON_CODE_DESCRIPTIONS: dict[RecallReasonCode, str] = {
    RecallReasonCode.SURFACED: (
        "This concept scored at or above the recall threshold and was selected "
        "for the learner to see."
    ),
    RecallReasonCode.BELOW_THRESHOLD: (
        "This concept was scored, but its recall priority fell below the "
        "surfacing threshold."
    ),
    RecallReasonCode.IS_CURRENT_TOPIC: (
        "This is the concept currently being studied, not a candidate for recall."
    ),
    RecallReasonCode.NOT_GRAPH_RELEVANT: (
        f"No relationship path to the current topic within {MAX_RELEVANCE_HOPS} hop(s)."
    ),
    RecallReasonCode.NO_RECALL_HISTORY: (
        "This concept has not been recalled yet, so forgetting risk cannot be evaluated."
    ),
}

# Explicit, enumerated limitations — surfaced via GET /recall-model, not
# just buried in source comments.
MODEL_LIMITATIONS = [
    "Recall Priority is a heuristic decision signal for what to surface "
    "next, not a scientific measurement of forgetting or urgency.",
    "The forgetting-risk component reuses Knowledge Health's heuristic "
    "(see docs/knowledge_health_model.md) and inherits its limitations.",
    "Graph relevance depends entirely on the relation types and edge "
    "weights authored into the seed data; the engine has no independent "
    "way to judge conceptual relevance beyond what the graph encodes.",
    "The per-hop decay constant and hop limit are chosen for demo "
    "calibration, not derived empirically.",
    "The surfacing threshold is a fixed cutoff; it is not adaptive per "
    "learner or per domain.",
    "When multiple graph paths of the same shortest length connect a "
    "concept to the topic, only the first one found by breadth-first "
    "search is used for scoring — the highest-weight path is not "
    "specifically sought out.",
]


def scan_topic(
    graph: nx.DiGraph,
    concepts_by_id: dict[str, Concept],
    learner_states_by_id: dict[str, LearnerConceptState],
    topic_id: str,
    *,
    top_n: int = 1,
    now: datetime | None = None,
) -> RecallScanResult:
    """
    Run one SCAN pass: filter every concept in the graph by relevance to
    `topic_id`, score whatever remains, and select up to `top_n` concepts
    at or above RECALL_THRESHOLD to surface.

    Pure function — no DB access. The caller is responsible for loading
    concepts/relationships/learner-state and building the graph (see
    app/api/routes/session.py for the orchestration).
    """
    if topic_id not in graph:
        raise ValueError(f"topic_id '{topic_id}' not found in the knowledge graph.")

    now = now or datetime.utcnow()
    excluded: list[ExcludedConcept] = []
    scored: list[tuple[str, float, list[PriorityFactor], GraphPath]] = []

    relevant_paths = find_relevant_concepts(graph, topic_id, max_hops=MAX_RELEVANCE_HOPS)

    for concept_id, concept in concepts_by_id.items():
        if concept_id == topic_id:
            excluded.append(
                ExcludedConcept(
                    concept_id=concept_id,
                    reason_code=RecallReasonCode.IS_CURRENT_TOPIC,
                    explanation=REASON_CODE_DESCRIPTIONS[RecallReasonCode.IS_CURRENT_TOPIC],
                )
            )
            continue

        path = relevant_paths.get(concept_id)
        if path is None:
            excluded.append(
                ExcludedConcept(
                    concept_id=concept_id,
                    reason_code=RecallReasonCode.NOT_GRAPH_RELEVANT,
                    explanation=REASON_CODE_DESCRIPTIONS[RecallReasonCode.NOT_GRAPH_RELEVANT],
                )
            )
            continue

        state = learner_states_by_id.get(concept_id)
        if state is None or state.recall_count == 0 or state.last_recall_at is None:
            excluded.append(
                ExcludedConcept(
                    concept_id=concept_id,
                    reason_code=RecallReasonCode.NO_RECALL_HISTORY,
                    explanation=REASON_CODE_DESCRIPTIONS[RecallReasonCode.NO_RECALL_HISTORY],
                )
            )
            continue

        priority_score, factors = _score_candidate(concept, state, path, now)
        scored.append((concept_id, priority_score, factors, path))

    scored.sort(key=lambda t: t[1], reverse=True)

    surfaced_ids = [concept_id for concept_id, score, _, _ in scored if score >= RECALL_THRESHOLD]
    surfaced_ids = surfaced_ids[:top_n]
    surfaced_set = set(surfaced_ids)

    candidates = [
        RecallCandidate(
            concept_id=concept_id,
            priority_score=round(score, 4),
            factors=factors,
            reason_code=(
                RecallReasonCode.SURFACED
                if concept_id in surfaced_set
                else RecallReasonCode.BELOW_THRESHOLD
            ),
            graph_hops=path.hops,
            relation_path=path.relation_types,
        )
        for concept_id, score, factors, path in scored
    ]

    return RecallScanResult(
        topic_id=topic_id,
        threshold=RECALL_THRESHOLD,
        candidates=candidates,
        excluded=excluded,
        surfaced_concept_ids=surfaced_ids,
        computed_at=now,
    )


def _score_candidate(
    concept: Concept, state: LearnerConceptState, path: GraphPath, now: datetime
) -> tuple[float, list[PriorityFactor]]:
    """
    Compute the Recall Priority score and its factor breakdown for one
    candidate. All four terms are 0-1 before weighting.
    """
    days_since_last_recall = max((now - state.last_recall_at).days, 0)

    # SHARED SIGNAL: identical call, identical inputs, as Knowledge Health.
    forgetting_risk = compute_forgetting_risk(days_since_last_recall, state.stability)

    mastery_gap = 1.0 - state.mastery

    # current_relevance: how graph-close and how strongly connected this
    # concept is to what's being studied right now. Hop-decayed: a 2-hop
    # connection is discounted relative to a direct edge of the same weight.
    hop_decay_factor = HOP_DECAY ** (path.hops - 1)
    current_relevance = _clamp(path.weight_product * hop_decay_factor)

    # dependency_importance: how important this concept is in general
    # (concept.importance), scaled by how directly it feeds the topic
    # (weight_product). Deliberately NOT hop-decayed a second time — this
    # term answers "how important is this dependency," not "how close is
    # it," so it shouldn't be discounted twice by the same hop distance
    # current_relevance already accounts for.
    dependency_importance = _clamp(concept.importance * path.weight_product)

    terms = [
        (
            "forgetting_risk",
            WEIGHT_FORGETTING_RISK,
            forgetting_risk,
            (
                f"Modeled estimate (not measured): {days_since_last_recall}d since last "
                f"recall vs. stability {state.stability:.2f} gives forgetting risk "
                f"{forgetting_risk:.2f} (weight {WEIGHT_FORGETTING_RISK:.0%}). Reuses "
                f"Knowledge Health's heuristic — see /health-model."
            ),
        ),
        (
            "current_relevance",
            WEIGHT_CURRENT_RELEVANCE,
            current_relevance,
            (
                f"{path.hops} hop(s) from the current topic via {path.relation_types}, "
                f"combined edge weight {path.weight_product:.2f}, hop-decayed to "
                f"{current_relevance:.2f} (weight {WEIGHT_CURRENT_RELEVANCE:.0%})."
            ),
        ),
        (
            "dependency_importance",
            WEIGHT_DEPENDENCY_IMPORTANCE,
            dependency_importance,
            (
                f"Concept importance {concept.importance:.2f} x connection strength "
                f"{path.weight_product:.2f} gives dependency importance "
                f"{dependency_importance:.2f} (weight {WEIGHT_DEPENDENCY_IMPORTANCE:.0%})."
            ),
        ),
        (
            "mastery_gap",
            WEIGHT_MASTERY_GAP,
            mastery_gap,
            (
                f"Current mastery {state.mastery:.2f} gives a mastery gap of "
                f"{mastery_gap:.2f} (weight {WEIGHT_MASTERY_GAP:.0%})."
            ),
        ),
    ]

    factors: list[PriorityFactor] = []
    total = 0.0
    for name, weight, value, description in terms:
        contribution = weight * value
        total += contribution
        factors.append(
            PriorityFactor(
                name=name,
                weight=weight,
                value=round(value, 4),
                weighted_contribution=round(contribution, 4),
                description=description,
            )
        )

    return total, factors


def _clamp(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return min(max(value, lo), hi)


def get_methodology() -> RecallMethodology:
    """
    Machine-readable description of the Recall Engine: its factors,
    weights, threshold, graph-relevance rule, every reason code, and
    explicit limitations. Backs GET /recall-model. Built from this
    module's own constants so the documentation cannot silently drift out
    of sync with the formula.
    """
    return RecallMethodology(
        summary=(
            "Recall Priority is a heuristic decision signal, not a scientific measurement. "
            "It combines a forgetting-risk estimate (shared with Knowledge Health), "
            "graph-based relevance to the current topic, the concept's general importance "
            "as a dependency, and the learner's mastery gap into a single weighted score. "
            "Concepts are only scored if they pass a graph-relevance filter first."
        ),
        factors=[
            RecallMethodologyFactor(
                name="forgetting_risk",
                weight=WEIGHT_FORGETTING_RISK,
                description=(
                    "Reuses app.services.decay.compute_forgetting_risk — the same function "
                    "and inputs Knowledge Health uses. Not computed independently."
                ),
            ),
            RecallMethodologyFactor(
                name="current_relevance",
                weight=WEIGHT_CURRENT_RELEVANCE,
                description=(
                    "Combined edge weight along the shortest graph path to the current "
                    f"topic, discounted {1 - HOP_DECAY:.0%} per additional hop beyond the first."
                ),
            ),
            RecallMethodologyFactor(
                name="dependency_importance",
                weight=WEIGHT_DEPENDENCY_IMPORTANCE,
                description="The concept's own importance value, scaled by connection strength to the topic.",
            ),
            RecallMethodologyFactor(
                name="mastery_gap",
                weight=WEIGHT_MASTERY_GAP,
                description="1 - mastery, from the same LearnerConceptState Knowledge Health reads.",
            ),
        ],
        threshold=RECALL_THRESHOLD,
        max_relevance_hops=MAX_RELEVANCE_HOPS,
        hop_decay=HOP_DECAY,
        reason_codes={code.value: description for code, description in REASON_CODE_DESCRIPTIONS.items()},
        limitations=MODEL_LIMITATIONS,
    )
