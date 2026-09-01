"""
Assessment Engine -- Phase 6 (EVALUATE).

Decides whether a learner's answer to a CHALLENGE question demonstrates
what its context_distance claims to test:
  SAME    -> can the learner recall/understand the concept?
  APPLIED -> can the learner retrieve the concept AND use it in the
             current topic/context?
  NOVEL   -> can the learner retrieve the concept AND transfer the
             underlying idea into a different context?

CRITICAL DESIGN CONSTRAINT: a naive approach -- comparing the learner's
answer against the whole `correct_answer` string as one blended similarity
score -- would systematically over-reward simply naming the concept,
because `correct_answer` (see app.services.context_generator) opens by
naming it, and a rare/distinctive word carries disproportionate weight in
almost any lexical similarity measure. THIS MODULE DOES NOT DO THAT.
concept_understanding is always computed against the Concept row's own
name/definition (fetched independently, never from correct_answer text),
and never requires the name to be present -- see
_estimate_concept_understanding: it is concept-name evidence OR lexical
similarity evidence, not concept-name AND similarity.

GRAPH-NEIGHBOR ENRICHMENT (added after empirical investigation -- see
docs/assessment_engine.md for the full writeup, including the raw
benchmark numbers). concept_understanding's similarity check compares the
answer against the concept's own definition PLUS the definitions of
concepts directly connected to it in the knowledge graph, EXCLUDING the
current topic (which is scored as its own independent signal -- including
it here would blur concept_understanding and topic_engagement back
together, exactly the conflation the two-signal design exists to avoid).

WHY THIS IS LEGITIMATE: it uses only structural graph data Phase 3
already computed (via app.services.knowledge_graph.build_graph, called
unmodified) and Concept rows already loaded -- no invented per-domain
vocabulary, no hardcoded synonyms, no new data source. It is a structural
fact about the curriculum ("these concepts are related") used as weak
supporting evidence, not a claim about word meaning.

WHY IT HELPS, AND WHY IT IS NOT SUFFICIENT ALONE: a correct application
answer often uses vocabulary closer to a NEIGHBORING concept's definition
than to the target concept's own formal definition -- e.g. an answer
describing "isolating traffic between departments" lexically resembles
Network Segmentation's definition ("splitting a network into distinct
zones... traffic... controlled between them") more than Subnetting's own
definition. Widening the reference text measurably improves some
correct-but-unnamed paraphrases. IT DOES NOT SOLVE THE GENERAL PROBLEM:
tested against a broader benchmark set (see docs/assessment_engine.md),
score ranges for genuinely-correct and genuinely-wrong answers still
overlap. A permanent, intentionally-failing test
(test_known_limitation_zero_overlap_paraphrase) keeps this honest rather
than letting the enrichment be mistaken for a general fix.

SIGNALS ARE KEPT SEPARATE, NOT COLLAPSED. concept_understanding_score,
topic_engagement_score, and transfer_level are independently computed and
independently visible in AssessmentResult, specifically so that these two
APPLIED failure modes remain distinguishable rather than both just
reading "FAIL":
  - low concept understanding + low topic engagement -> likely a
    recall/understanding problem.
  - high concept understanding + low topic engagement -> concept is
    remembered, but the learner could not connect it to the current
    context -- a different, more specific gap.
And likewise for NOVEL (concept understanding vs. transfer evidence). A
third, independent substance gate (minimum word count) rules out a bare
name-drop of both concept and topic satisfying both signals trivially --
this is enforced for BOTH APPLIED and NOVEL (an earlier draft of this
module only gated NOVEL; fixed here).

TRANSFER_LEVEL IS AN EXPLICIT MVP PROXY, NOT A VERIFIED MEASUREMENT.
This system cannot deterministically confirm that a learner's proposed
scenario is genuinely different from the concept's original teaching
context or the current topic -- that would require real scenario
understanding, not lexical comparison. transfer_level is therefore built
from concept_understanding_score, GATED (not scaled) by a minimum
word-count check that only rules out bare non-answers -- length is never
used as positive evidence that transfer occurred, and a long, on-topic,
but purely concept-restating answer will still be indistinguishable from
a genuine transfer attempt under this heuristic. This is a disclosed
limitation (see MODEL_LIMITATIONS and docs/assessment_engine.md), not
something this module claims to solve.

SWAPPABILITY: each signal is computed by its own small, independently
named function (_estimate_concept_understanding, _estimate_topic_engagement,
_estimate_transfer_level). A stronger implementation of any one of them
(e.g. a real embedding-based or LLM-judge scenario evaluator) can replace
that function's body without touching assess(), the other signal
functions, or the AssessmentResult schema. Graph-neighbor enrichment is
passed in as plain `list[str]` data (not a graph object), so a future
implementation is free to ignore it, use it differently, or replace it
with a richer semantic retrieval step -- the interface does not assume
TF-IDF is the only possible consumer.

SHARED-STRUCTURE CONTRACT: outcome labeling is a deterministic lookup
table keyed on (context_distance, is_correct) -- never an inferred
judgment -- mirroring the same "single source of truth, no competing
definitions" discipline already established for forgetting risk
(app.services.decay) and graph relevance (app.services.knowledge_graph).
"""
import uuid
from datetime import datetime

import networkx as nx

from app.core.enums import ContextDistance, OutcomeLabel, QuestionType
from app.models.concept import Concept
from app.schemas.assessment import (
    AssessmentFactor,
    AssessmentMethodology,
    AssessmentMethodologyFactor,
    AssessmentResult,
)
from app.services.similarity import compute_similarity, mentions_any_word

# Calibrated empirically against hand-written realistic answers, including
# a broader correct/wrong benchmark set gathered specifically to check
# whether apparent separation generalizes (see docs/assessment_engine.md
# for the full data). Heuristic cutoffs for an MVP, not
# empirically-validated-at-scale constants -- flagged as a limitation.
#
# SAME_SIMILARITY_THRESHOLD is deliberately higher and has no name-based
# escape hatch: a SAME question literally asks the learner to define the
# concept, so the answer's TEXT must actually resemble the definition --
# naming the concept without defining it is not sufficient evidence here,
# unlike the APPLIED/NOVEL concept-identification check below, where
# naming IS legitimate evidence of correct retrieval (the learner isn't
# being asked to restate the definition, only to show they retrieved the
# right concept as part of a larger explanation). SAME deliberately does
# NOT use graph-neighbor enrichment either -- it is testing recall of
# THIS specific concept, and widening the reference would make it easier
# to pass without actually defining the target concept itself.
SAME_SIMILARITY_THRESHOLD = 0.20
CONCEPT_SIMILARITY_THRESHOLD = 0.06
TOPIC_SIMILARITY_THRESHOLD = 0.06
MIN_ANSWER_WORDS = 8

# Graph-neighbor enrichment: how many directly-connected concepts (beyond
# the target concept itself) to fold into the concept-identification
# reference text. Small and fixed for MVP simplicity; if there are more
# neighbors than this, which ones are included is chosen by sorted
# concept_id order -- deterministic, but an arbitrary MVP simplification,
# not a "most relevant neighbors" selection.
MAX_NEIGHBOR_CONCEPTS = 3

_OUTCOME_MAP: dict[tuple[ContextDistance, bool], OutcomeLabel] = {
    (ContextDistance.SAME, True): OutcomeLabel.RECALL_SUCCESS,
    (ContextDistance.SAME, False): OutcomeLabel.RECALL_FAILURE,
    (ContextDistance.APPLIED, True): OutcomeLabel.APPLICATION_SUCCESS,
    (ContextDistance.APPLIED, False): OutcomeLabel.APPLICATION_FAILURE,
    (ContextDistance.NOVEL, True): OutcomeLabel.TRANSFER_SUCCESS,
    (ContextDistance.NOVEL, False): OutcomeLabel.TRANSFER_FAILURE,
}

MODEL_LIMITATIONS = [
    "This is a heuristic, deterministic assessment for an MVP, not a "
    "validated model of human understanding or a substitute for expert "
    "grading.",
    "CORE LIMITATION, investigated and confirmed empirically (see "
    "docs/assessment_engine.md): this system can assess LEXICAL and "
    "STRUCTURAL evidence of understanding -- shared vocabulary, name "
    "mentions, graph-neighbor context -- but it CANNOT reliably "
    "recognize a genuinely correct answer that shares zero vocabulary "
    "or substrings with the concept's definition and its graph "
    "neighbors. This was tested with real word-embedding vectors too "
    "(spaCy, obtained without any embedding model download, purely to "
    "investigate whether the constraint was specific to TF-IDF) and the "
    "same failure mode persisted -- this is a genuine ceiling of "
    "sentence-level lexical/averaged-vector comparison, not a threshold "
    "tuning gap. A permanent test "
    "(test_known_limitation_zero_overlap_paraphrase) keeps this visible.",
    "Graph-neighbor enrichment (comparing against directly-connected "
    "concepts' definitions, not just the target concept's own "
    "definition) measurably helps some correct-but-unnamed paraphrases, "
    "but does not close the gap above -- broader benchmark testing "
    "showed genuinely-correct and genuinely-wrong answers' score ranges "
    "still overlap.",
    "transfer_level (NOVEL only) is an explicit MVP proxy, NOT a "
    "verified measurement of genuine transfer. This system cannot "
    "reliably determine whether a learner's proposed scenario is "
    "actually different from the concept's original context or the "
    "current topic. transfer_level is concept_understanding_score gated "
    "by a minimum word count that only rules out bare non-answers -- a "
    "long, on-topic answer that merely restates or elaborates on the "
    "concept's own definition, without describing any new scenario, "
    "will score the same as a genuine transfer attempt under this "
    "heuristic. Word count is never used as positive evidence that "
    "transfer occurred.",
    "The concept-name/topic-name mention check is a loose per-word "
    "match, not phrase-level natural language understanding -- it can "
    "be fooled by a word appearing in an unrelated sense.",
    "Thresholds were calibrated against a small set of hand-written "
    "example answers, not a large validated dataset.",
    "MISCONCEPTION is not detected in this phase -- outcomes are binary "
    "success/failure per context distance, not classified into specific "
    "wrong-understanding patterns.",
    "MCQ assessment is exact-string-match only; Phase 5 does not "
    "currently generate MCQ questions, so this path is implemented for "
    "forward compatibility but is not exercised by the current demo.",
    "Future work (explicitly out of scope for this MVP): an LLM-as-judge "
    "using the Phase 5 Anthropic provider infrastructure would likely "
    "handle zero-overlap paraphrases far better than lexical comparison "
    "-- but that is a deliberate scope decision for a later phase, not "
    "an oversight.",
]


def assess(
    *,
    question_type: QuestionType,
    context_distance: ContextDistance,
    correct_answer: str,
    concept: Concept,
    topic: Concept,
    raw_answer: str,
    neighbor_definitions: list[str] | None = None,
    now: datetime | None = None,
) -> AssessmentResult:
    """
    Pure computation: no DB access. The caller (API route) is responsible
    for loading the Question row, both Concept rows, and (for
    graph-neighbor enrichment) the definitions of concepts directly
    connected to `concept` in the knowledge graph, excluding `topic`.
    `neighbor_definitions` is plain data (a list of strings) precisely so
    this function's interface does not assume any particular graph
    library or enrichment strategy -- see get_neighbor_definitions().
    """
    now = now or datetime.utcnow()

    if question_type == QuestionType.MCQ:
        result_kwargs = _assess_mcq(correct_answer, raw_answer)
    elif context_distance == ContextDistance.SAME:
        result_kwargs = _assess_same(concept, raw_answer)
    elif context_distance == ContextDistance.APPLIED:
        result_kwargs = _assess_applied(concept, topic, raw_answer, neighbor_definitions)
    else:
        result_kwargs = _assess_novel(concept, raw_answer, neighbor_definitions)

    is_correct = result_kwargs["is_correct"]
    outcome = _OUTCOME_MAP[(context_distance, is_correct)]

    return AssessmentResult(
        assessment_id=str(uuid.uuid4()),
        question_id="",
        concept_id=concept.id,
        concept_name=concept.name,
        topic_id=topic.id,
        topic_name=topic.name,
        context_distance=context_distance,
        question_type=question_type,
        raw_answer=raw_answer,
        is_correct=is_correct,
        outcome=outcome,
        needs_intervention=not is_correct,
        correctness_score=result_kwargs["correctness_score"],
        concept_understanding_score=result_kwargs["concept_understanding_score"],
        topic_engagement_score=result_kwargs.get("topic_engagement_score"),
        transfer_level=result_kwargs.get("transfer_level"),
        assessment_method=result_kwargs["assessment_method"],
        reasoning_summary=result_kwargs["reasoning_summary"],
        factors=result_kwargs["factors"],
        evaluated_at=now,
    )


def get_neighbor_definitions(
    graph: "nx.DiGraph | None",
    concepts_by_id: dict[str, Concept],
    concept_id: str,
    *,
    exclude_id: str | None = None,
    max_neighbors: int = MAX_NEIGHBOR_CONCEPTS,
) -> list[str]:
    """
    GRAPH-NEIGHBOR ENRICHMENT (see module docstring for the full
    rationale). Returns the definitions of concepts directly connected to
    `concept_id` in the knowledge graph -- both directions (things it
    depends on/derives from, and things it's applied in/leads to) --
    excluding `exclude_id` (the current topic, scored as its own
    independent signal) and `concept_id` itself.

    Pure function over an already-built graph (see
    app.services.knowledge_graph.build_graph, called unmodified by the
    route) and an already-loaded concepts dict -- no DB access, no new
    graph-traversal logic beyond plain NetworkX predecessor/successor
    lookups.
    """
    if graph is None or concept_id not in graph:
        return []
    neighbor_ids = set(graph.predecessors(concept_id)) | set(graph.successors(concept_id))
    neighbor_ids.discard(exclude_id)
    neighbor_ids.discard(concept_id)

    definitions = []
    for neighbor_id in sorted(neighbor_ids)[:max_neighbors]:
        neighbor = concepts_by_id.get(neighbor_id)
        if neighbor is not None:
            definitions.append(neighbor.definition)
    return definitions


# --- Signal functions: each independently named and swappable --------------
#
# A stronger implementation of any one of these can replace its body
# without changing assess(), the other signal functions, or the
# AssessmentResult schema -- the (concept/topic/answer[/context]) in,
# (score, passed, evidence) out interface is intentionally stable.

def _estimate_concept_understanding(
    concept: Concept, raw_answer: str, neighbor_definitions: list[str] | None = None
) -> tuple[float, bool, bool, float]:
    """
    Returns (value, passed, name_mentioned, raw_similarity).
    OR-of-evidence by design: concept-name evidence OR lexical similarity
    evidence -- never a required AND. Naming the concept is sufficient on
    its own; so is a sufficiently similar paraphrase with no name at all.

    `neighbor_definitions`, if given, are appended to the reference text
    (graph-neighbor enrichment) -- see get_neighbor_definitions() and the
    module docstring for what this does and does not solve.
    """
    named = mentions_any_word(concept.name, raw_answer)
    reference_text = concept.definition
    if neighbor_definitions:
        reference_text = reference_text + " " + " ".join(neighbor_definitions)
    similarity = compute_similarity(raw_answer, reference_text)
    passed = named or similarity >= CONCEPT_SIMILARITY_THRESHOLD
    value = max(1.0 if named else 0.0, similarity)
    return value, passed, named, similarity


def _estimate_topic_engagement(topic: Concept, raw_answer: str) -> tuple[float, bool, bool, float]:
    """APPLIED only. Same OR-of-evidence pattern as concept understanding,
    checked independently against the topic's own name/definition. Does
    NOT use graph-neighbor enrichment -- topic_engagement is deliberately
    a narrower, more literal check than concept_understanding."""
    named = mentions_any_word(topic.name, raw_answer)
    similarity = compute_similarity(raw_answer, topic.definition)
    passed = named or similarity >= TOPIC_SIMILARITY_THRESHOLD
    value = max(1.0 if named else 0.0, similarity)
    return value, passed, named, similarity


def _estimate_transfer_level(concept_understanding_score: float, raw_answer: str) -> tuple[float, bool]:
    """
    NOVEL only. EXPLICIT MVP PROXY -- see module docstring and
    MODEL_LIMITATIONS. Does not verify the proposed scenario is genuinely
    novel; word count is used ONLY as a minimum anti-non-answer gate
    (never as positive evidence, never scaling the score upward with
    length). Returns (transfer_level, substance_gate_passed).
    """
    substance_gate_passed = len(raw_answer.split()) >= MIN_ANSWER_WORDS
    transfer_level = concept_understanding_score if substance_gate_passed else 0.0
    return transfer_level, substance_gate_passed


# --- Per-distance assessors --------------------------------------------------

def _assess_mcq(correct_answer: str, raw_answer: str) -> dict:
    is_correct = raw_answer.strip().lower() == correct_answer.strip().lower()
    factor = AssessmentFactor(
        name="exact_match",
        value=1.0 if is_correct else 0.0,
        threshold=1.0,
        passed=is_correct,
        description=(
            f"Submitted answer {'exactly matches' if is_correct else 'does not match'} "
            "the correct option (case-insensitive, whitespace-trimmed)."
        ),
    )
    return {
        "is_correct": is_correct,
        "correctness_score": 1.0 if is_correct else 0.0,
        "concept_understanding_score": 1.0 if is_correct else 0.0,
        "assessment_method": "mcq_exact_match",
        "reasoning_summary": factor.description,
        "factors": [factor],
    }


def _assess_same(concept: Concept, raw_answer: str) -> dict:
    similarity = compute_similarity(raw_answer, concept.definition)
    passed = similarity >= SAME_SIMILARITY_THRESHOLD

    factor = AssessmentFactor(
        name="recall_similarity",
        value=round(similarity, 4),
        threshold=SAME_SIMILARITY_THRESHOLD,
        passed=passed,
        description=(
            f"Lexical similarity between the answer and {concept.name}'s definition "
            f"is {similarity:.2f} (threshold {SAME_SIMILARITY_THRESHOLD})."
        ),
    )
    summary = (
        f"Answer {'sufficiently resembles' if passed else 'does not sufficiently resemble'} "
        f"the definition of {concept.name} (similarity {similarity:.2f})."
    )

    return {
        "is_correct": passed,
        "correctness_score": round(similarity, 4),
        "concept_understanding_score": round(similarity, 4),
        "assessment_method": "lexical_similarity",
        "reasoning_summary": summary,
        "factors": [factor],
    }


def _assess_applied(
    concept: Concept, topic: Concept, raw_answer: str, neighbor_definitions: list[str] | None = None
) -> dict:
    concept_value, concept_passed, concept_named, concept_sim = _estimate_concept_understanding(
        concept, raw_answer, neighbor_definitions
    )
    topic_value, topic_passed, topic_named, topic_sim = _estimate_topic_engagement(topic, raw_answer)

    word_count = len(raw_answer.split())
    substance_passed = word_count >= MIN_ANSWER_WORDS

    # BUG FIX (Phase 6 revision): an earlier draft of this function had no
    # substance gate, so a bare "Subnetting. Firewall Configuration."
    # (naming both terms, explaining neither) would incorrectly pass both
    # concept_passed and topic_passed. Substance is a GATE, not a score
    # contributor -- consistent with how NOVEL's transfer_level already
    # treats word count (see _estimate_transfer_level).
    is_correct = concept_passed and topic_passed and substance_passed
    correctness_score = min(concept_value, topic_value)

    factors = [
        AssessmentFactor(
            name="concept_understanding",
            value=round(concept_value, 4),
            threshold=CONCEPT_SIMILARITY_THRESHOLD,
            passed=concept_passed,
            description=(
                f"Checks whether the answer identifies {concept.name}, either by name "
                f"(mentioned: {concept_named}) or by lexical similarity to its "
                f"definition and directly-connected concepts ({concept_sim:.2f}, "
                f"threshold {CONCEPT_SIMILARITY_THRESHOLD})."
            ),
        ),
        AssessmentFactor(
            name="topic_engagement",
            value=round(topic_value, 4),
            threshold=TOPIC_SIMILARITY_THRESHOLD,
            passed=topic_passed,
            description=(
                f"Checks whether the answer substantively engages with {topic.name}, "
                f"either by name (mentioned: {topic_named}) or by lexical similarity "
                f"to its definition ({topic_sim:.2f}, threshold {TOPIC_SIMILARITY_THRESHOLD})."
            ),
        ),
        AssessmentFactor(
            name="answer_substance",
            value=float(word_count),
            threshold=float(MIN_ANSWER_WORDS),
            passed=substance_passed,
            description=(
                f"Word count: {word_count} (minimum {MIN_ANSWER_WORDS}). A bare name-drop "
                "of the concept and/or topic is not sufficient to demonstrate application."
            ),
        ),
    ]

    # Explicitly distinguish the failure modes -- this is what Phase 7
    # needs, not just a pass/fail bit. Priority order: concept gap is the
    # most fundamental failure and is reported first if present.
    if not concept_passed and not topic_passed:
        summary = (
            f"Neither the target concept ({concept_value:.2f}) nor the current topic "
            f"({topic_value:.2f}) are clearly demonstrated -- likely a recall/"
            "understanding gap."
        )
    elif not concept_passed:
        summary = (
            f"The answer engages with the current topic ({topic_value:.2f}) but does "
            f"not demonstrate understanding of the target concept itself "
            f"({concept_value:.2f})."
        )
    elif not topic_passed:
        summary = (
            f"Concept appears understood ({concept_value:.2f}) but the answer does "
            f"not connect it to the current topic ({topic_value:.2f}) -- likely an "
            "application gap, not a recall failure."
        )
    elif not substance_passed:
        summary = (
            f"Both the concept ({concept_value:.2f}) and the current topic "
            f"({topic_value:.2f}) are mentioned, but the answer ({word_count} words) "
            "is too brief to demonstrate genuine application, not just a name-drop "
            "of both terms."
        )
    else:
        summary = (
            f"Concept understood ({concept_value:.2f}) and correctly connected to "
            f"the current topic ({topic_value:.2f})."
        )

    return {
        "is_correct": is_correct,
        "correctness_score": round(correctness_score, 4),
        "concept_understanding_score": round(concept_value, 4),
        "topic_engagement_score": round(topic_value, 4),
        "assessment_method": "lexical_similarity",
        "reasoning_summary": summary,
        "factors": factors,
    }


def _assess_novel(
    concept: Concept, raw_answer: str, neighbor_definitions: list[str] | None = None
) -> dict:
    concept_value, concept_passed, concept_named, concept_sim = _estimate_concept_understanding(
        concept, raw_answer, neighbor_definitions
    )
    transfer_level, substance_gate_passed = _estimate_transfer_level(concept_value, raw_answer)

    is_correct = concept_passed and substance_gate_passed
    correctness_score = transfer_level

    factors = [
        AssessmentFactor(
            name="concept_understanding",
            value=round(concept_value, 4),
            threshold=CONCEPT_SIMILARITY_THRESHOLD,
            passed=concept_passed,
            description=(
                f"Checks whether the answer identifies {concept.name}, either by name "
                f"(mentioned: {concept_named}) or by lexical similarity to its "
                f"definition and directly-connected concepts ({concept_sim:.2f}, "
                f"threshold {CONCEPT_SIMILARITY_THRESHOLD})."
            ),
        ),
        AssessmentFactor(
            name="transfer_level",
            value=round(transfer_level, 4),
            threshold=0.0,  # gated, not thresholded on its own value -- see description
            passed=substance_gate_passed,
            description=(
                "MVP PROXY, not a verified measurement of genuine transfer: equals "
                f"concept_understanding ({concept_value:.2f}) if the answer clears a "
                f"minimum length gate ({len(raw_answer.split())} words, minimum "
                f"{MIN_ANSWER_WORDS}), otherwise 0. Does not verify the proposed "
                "scenario is actually novel; length is a gate only, never positive "
                "evidence of transfer."
            ),
        ),
    ]

    if concept_passed and substance_gate_passed:
        summary = (
            f"Concept understood ({concept_value:.2f}) and the answer is substantial "
            "enough to plausibly describe a transfer attempt (this MVP heuristic does "
            "not verify the scenario is genuinely novel)."
        )
    elif concept_passed and not substance_gate_passed:
        summary = (
            f"Concept appears understood ({concept_value:.2f}) but the answer is too "
            "brief to demonstrate an attempt at transfer -- likely an elaboration/"
            "transfer gap, not a recall failure."
        )
    else:
        summary = (
            f"The answer does not clearly demonstrate understanding of the target "
            f"concept ({concept_value:.2f}) -- likely a recall/understanding gap, "
            "independent of transfer."
        )

    return {
        "is_correct": is_correct,
        "correctness_score": round(correctness_score, 4),
        "concept_understanding_score": round(concept_value, 4),
        "transfer_level": round(transfer_level, 4),
        "assessment_method": "lexical_similarity",
        "reasoning_summary": summary,
        "factors": factors,
    }


def get_methodology() -> AssessmentMethodology:
    """Machine-readable model description, backing GET /assessment-model."""
    return AssessmentMethodology(
        summary=(
            "Assessment is a heuristic, deterministic evaluator. SAME checks direct-"
            "recall similarity against the concept's own definition. APPLIED requires "
            "three independently-gated signals (concept understanding AND topic "
            "engagement AND minimum substance). NOVEL requires concept understanding "
            "gated by a minimum-length check standing in for (but not verifying) "
            "genuine transfer. Concept identification is enriched with directly-"
            "connected graph-neighbor definitions; it never requires the concept's "
            "name to be present -- name evidence OR similarity evidence, never both "
            "required."
        ),
        factors=[
            AssessmentMethodologyFactor(
                name="recall_similarity", threshold=SAME_SIMILARITY_THRESHOLD,
                description="SAME only: lexical similarity between the answer and the concept's own definition (no graph enrichment).",
            ),
            AssessmentMethodologyFactor(
                name="concept_understanding", threshold=CONCEPT_SIMILARITY_THRESHOLD,
                description="APPLIED/NOVEL: name mention OR lexical similarity to the concept's definition plus directly-connected graph-neighbor definitions.",
            ),
            AssessmentMethodologyFactor(
                name="topic_engagement", threshold=TOPIC_SIMILARITY_THRESHOLD,
                description="APPLIED only: name mention OR lexical similarity to the topic's definition.",
            ),
            AssessmentMethodologyFactor(
                name="answer_substance", threshold=float(MIN_ANSWER_WORDS),
                description="APPLIED only: minimum word count, blocking bare name-drops of both terms.",
            ),
            AssessmentMethodologyFactor(
                name="transfer_level", threshold=float(MIN_ANSWER_WORDS),
                description=(
                    "NOVEL only: MVP proxy equal to concept_understanding, gated by a "
                    "minimum word count. Does NOT verify genuine scenario novelty."
                ),
            ),
        ],
        outcome_mapping={
            f"{cd.value}+{'correct' if ok else 'incorrect'}": label.value
            for (cd, ok), label in _OUTCOME_MAP.items()
        },
        limitations=MODEL_LIMITATIONS,
    )
