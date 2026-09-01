"""
Unit tests for app.services.assessment_engine.

Structure:
  - Required test cases 1-4 (exact recall / applies-without-naming /
    names-without-applying / plausible-but-wrong)
  - PERMANENT KNOWN-LIMITATION benchmarks: the user's exact Case 2
    sentence, and a broader correct/wrong benchmark set gathered during
    the Phase 6 investigation, asserting REAL observed behavior
    (including a genuine false positive) rather than a rosier picture.
  - Bug-fix regression test for the missing APPLIED substance gate.
  - Explicit two-failure-mode distinction tests for APPLIED and NOVEL.
  - Graph-neighbor enrichment mechanics.
  - MCQ and SAME paths.

All reference concept/topic data below matches the real networking demo
seed exactly, so these numbers are directly reproducible against the live
API (see tests/integration/test_respond_api.py).
"""
from datetime import datetime

from app.core.enums import ContextDistance, OutcomeLabel, QuestionType
from app.models.concept import Concept
from app.models.relationship import ConceptRelationship
from app.services.assessment_engine import (
    CONCEPT_SIMILARITY_THRESHOLD,
    TOPIC_SIMILARITY_THRESHOLD,
    assess,
    get_neighbor_definitions,
)
from app.services.knowledge_graph import build_graph

NOW = datetime(2026, 8, 27, 12, 0, 0)

SUBNETTING = Concept(
    id="subnetting", name="Subnetting",
    definition="The practice of dividing a single IP network into smaller sub-networks (subnets) to improve routing efficiency and organization.",
    importance=0.85, difficulty=0.6,
)
FIREWALL = Concept(
    id="firewall_configuration", name="Firewall Configuration",
    definition="The process of defining rules that permit or deny network traffic based on criteria such as source, destination, and port, in order to enforce a security policy.",
    importance=0.9, difficulty=0.7,
)
IP_ADDRESSING = Concept(
    id="ip_addressing", name="IP Addressing",
    definition="A scheme for assigning unique numeric identifiers to devices on a network so that data can be routed to the correct destination.",
    importance=0.8, difficulty=0.3,
)
NETWORK_SEGMENTATION = Concept(
    id="network_segmentation", name="Network Segmentation",
    definition="The practice of splitting a network into distinct zones, often using subnets, so that traffic and access can be controlled between them.",
    importance=0.7, difficulty=0.5,
)

_ALL_CONCEPTS = [SUBNETTING, FIREWALL, IP_ADDRESSING, NETWORK_SEGMENTATION]
_ALL_RELATIONSHIPS = [
    ConceptRelationship(source_concept_id="ip_addressing", target_concept_id="subnetting", relation_type="PREREQUISITE_OF", weight=0.9),
    ConceptRelationship(source_concept_id="subnetting", target_concept_id="network_segmentation", relation_type="APPLIED_IN", weight=0.8),
    ConceptRelationship(source_concept_id="network_segmentation", target_concept_id="firewall_configuration", relation_type="PREREQUISITE_OF", weight=0.85),
    ConceptRelationship(source_concept_id="subnetting", target_concept_id="firewall_configuration", relation_type="APPLIED_IN", weight=0.75),
]


def _subnetting_neighbor_definitions() -> list[str]:
    """The real graph-neighbor enrichment set for Subnetting/Firewall
    Configuration, computed exactly as the live route computes it."""
    concepts_by_id = {c.id: c for c in _ALL_CONCEPTS}
    graph = build_graph(_ALL_CONCEPTS, _ALL_RELATIONSHIPS)
    return get_neighbor_definitions(
        graph, concepts_by_id, "subnetting", exclude_id="firewall_configuration"
    )


NEIGHBOR_DEFS = _subnetting_neighbor_definitions()


def _assess_applied(answer: str, *, neighbor_definitions=NEIGHBOR_DEFS):
    return assess(
        question_type=QuestionType.SHORT_ANSWER, context_distance=ContextDistance.APPLIED,
        correct_answer="n/a", concept=SUBNETTING, topic=FIREWALL, raw_answer=answer,
        neighbor_definitions=neighbor_definitions, now=NOW,
    )


def _assess_novel(answer: str, *, neighbor_definitions=NEIGHBOR_DEFS):
    return assess(
        question_type=QuestionType.SHORT_ANSWER, context_distance=ContextDistance.NOVEL,
        correct_answer="n/a", concept=SUBNETTING, topic=FIREWALL, raw_answer=answer,
        neighbor_definitions=neighbor_definitions, now=NOW,
    )


def _assess_same(answer: str):
    return assess(
        question_type=QuestionType.SHORT_ANSWER, context_distance=ContextDistance.SAME,
        correct_answer="n/a", concept=SUBNETTING, topic=FIREWALL, raw_answer=answer, now=NOW,
    )


# ============================================================================
# REQUIRED TEST CASES 1-4
# ============================================================================

def test_case_1_names_concept_but_does_not_apply_it():
    """Names the correct concept but never engages with the topic --
    must NOT count as successful application (the critical requirement)."""
    result = _assess_applied("The concept is Subnetting.")
    assert result.is_correct is False
    assert result.outcome == OutcomeLabel.APPLICATION_FAILURE
    assert result.concept_understanding_score == 1.0  # named -> full credit here
    assert result.topic_engagement_score < TOPIC_SIMILARITY_THRESHOLD
    assert "application gap" in result.reasoning_summary


def test_case_2_applies_correctly_without_naming_concept():
    """A real paraphrase that never says 'Subnetting' but shares enough
    vocabulary with the concept's definition to be recognized -- proves
    the OR-of-evidence design does not require the keyword."""
    result = _assess_applied(
        "You could divide the network into smaller pieces, giving each "
        "department its own separate range, so firewall rules can be "
        "written per range instead of per device."
    )
    assert result.is_correct is True
    assert result.outcome == OutcomeLabel.APPLICATION_SUCCESS
    assert "subnetting" not in result.raw_answer.lower()


def test_case_3_genuinely_correct_applied_answer():
    result = _assess_applied(
        "Subnetting would help here -- by dividing the company's IP address "
        "range into separate subnets for Finance and Engineering, you can "
        "write firewall rules that apply to each subnet as a whole instead "
        "of listing every individual device."
    )
    assert result.is_correct is True
    assert result.outcome == OutcomeLabel.APPLICATION_SUCCESS
    assert result.concept_understanding_score == 1.0
    assert result.topic_engagement_score == 1.0


def test_case_4_plausible_but_incorrect_answer():
    """Genuinely engages with firewalls/IP addresses but describes a
    completely different (and arguably worse) approach than subnetting --
    must fail on concept understanding, not topic engagement."""
    result = _assess_applied(
        "You should just add each new employee's IP address as a separate "
        "allow rule in the firewall whenever they join, so only approved "
        "devices can connect."
    )
    assert result.is_correct is False
    assert result.outcome == OutcomeLabel.APPLICATION_FAILURE
    assert result.topic_engagement_score == 1.0  # genuinely about firewalls
    assert result.concept_understanding_score < CONCEPT_SIMILARITY_THRESHOLD


# ============================================================================
# PERMANENT KNOWN-LIMITATION BENCHMARKS
#
# These are NOT bugs to fix quietly. They are the documented ceiling of a
# deterministic lexical approach (see docs/assessment_engine.md and the
# MODEL_LIMITATIONS list in assessment_engine.py). If a future change to
# the similarity method makes one of these pass, that's a genuine
# improvement worth celebrating -- but it must be a deliberate, tested
# change to this file, not something that silently starts passing.
# ============================================================================

def test_known_limitation_zero_overlap_paraphrase():
    """
    THE USER'S EXACT BENCHMARK SENTENCE, kept permanently, unmodified.

    "A company needs to isolate traffic between several departments while
    keeping its network manageable. How would you approach this?"

    "I would allocate different address ranges to each department so their
    traffic can be separated and managed independently."

    This is a textbook-correct application of subnetting and should,
    ideally, pass. It currently does NOT, because it shares essentially
    zero lexical vocabulary or substrings with Subnetting's formal
    definition or its graph neighbors' definitions -- confirmed
    empirically (see docs/assessment_engine.md), including a control test
    with real word-embedding vectors (spaCy, obtained without any
    HuggingFace model download) which exhibited the SAME failure mode.
    This is a genuine ceiling of sentence-level lexical/averaged-vector
    comparison, not a threshold-tuning gap: no single threshold value
    could separate this sentence's score from a genuinely wrong answer's
    score in the broader benchmark below (see the VPN case in
    test_broader_benchmark_wrong_answers_including_one_documented_false_positive).

    Solving this reliably would require either network access to a real
    sentence-embedding model, or an LLM-as-judge (both explicitly out of
    scope for this MVP).
    """
    result = _assess_applied(
        "I would allocate different address ranges to each department so "
        "their traffic can be separated and managed independently."
    )
    assert result.concept_understanding_score < CONCEPT_SIMILARITY_THRESHOLD
    assert result.is_correct is False  # KNOWN LIMITATION -- see docstring above


def test_broader_benchmark_correct_paraphrases():
    """
    Broader correct-paraphrase benchmark from the Phase 6 investigation.
    All three of these were found empirically to pass with graph-neighbor
    enrichment -- included so the "it can recognize some real paraphrases"
    claim has evidence beyond a single cherry-picked example.
    """
    correct_paraphrases = [
        "Give each team a separate block of addresses so their traffic stays "
        "isolated and easier to manage in the firewall.",
        "You could split the address space into smaller chunks per group, "
        "which keeps firewall rules organized and easier to control.",
        "Assign each group its own numeric range within the network so "
        "firewall activity can be tracked and limited independently.",
    ]
    outcomes = [_assess_applied(a).is_correct for a in correct_paraphrases]
    assert outcomes == [True, True, True]


def test_broader_benchmark_wrong_answers_including_one_documented_false_positive():
    """
    Broader wrong-answer benchmark. Two of three are correctly rejected.
    THE THIRD (encryption/VPN) IS A DOCUMENTED FALSE POSITIVE: it scores
    HIGHER on concept_understanding (~0.08) than the lowest-scoring
    correct paraphrase in test_broader_benchmark_correct_paraphrases
    (~0.06), meaning no single threshold could fix both simultaneously.
    This is kept as an explicit, asserted-true limitation rather than
    dropped from the benchmark, per the instruction to report real
    separation performance, not a cherry-picked one.
    """
    correctly_rejected = [
        "Just install antivirus software on every firewall-connected computer "
        "so malicious traffic gets blocked automatically.",
        "Set up a stronger password policy on the firewall so unauthorized "
        "employees cannot access other departments computers.",
    ]
    for answer in correctly_rejected:
        assert _assess_applied(answer).is_correct is False

    # KNOWN FALSE POSITIVE -- documented, not hidden.
    vpn_answer = (
        "You should encrypt all traffic between departments using a VPN "
        "tunnel in the firewall so nobody can intercept it."
    )
    result = _assess_applied(vpn_answer)
    assert result.is_correct is True  # INCORRECT in reality; see docstring.
    assert result.concept_understanding_score > CONCEPT_SIMILARITY_THRESHOLD


# ============================================================================
# BUG-FIX REGRESSION: APPLIED substance gate
# ============================================================================

def test_bare_name_drop_of_both_terms_fails_substance_gate():
    """
    BUG FIX regression test. An earlier draft of _assess_applied had no
    substance gate, so this would have incorrectly scored
    APPLICATION_SUCCESS (concept named, topic named, nothing explained).
    """
    result = _assess_applied("Subnetting. Firewall Configuration.")
    assert result.concept_understanding_score == 1.0
    assert result.topic_engagement_score == 1.0
    assert result.is_correct is False  # must fail despite both signals passing
    assert "too brief" in result.reasoning_summary


def test_substance_gate_does_not_trigger_on_reasonably_sized_correct_answer():
    result = _assess_applied(
        "Subnetting would help here -- by dividing the company's IP address "
        "range into separate subnets for Finance and Engineering, you can "
        "write firewall rules that apply to each subnet as a whole."
    )
    assert result.is_correct is True


# ============================================================================
# TWO-FAILURE-MODE DISTINCTIONS (the core structural requirement)
# ============================================================================

def test_applied_distinguishes_no_understanding_from_no_application():
    """
    The critical structural requirement: "understood but didn't apply"
    must NOT look identical to "never understood at all" -- both fields
    must independently reflect this, not just the pass/fail bit.
    """
    understood_not_applied = _assess_applied("The concept is Subnetting.")
    never_understood = _assess_applied(
        "You should just add each new employee's IP address as a separate "
        "allow rule in the firewall whenever they join."
    )
    assert understood_not_applied.is_correct is False
    assert never_understood.is_correct is False
    # Same outcome label, but the underlying signals are visibly different:
    assert understood_not_applied.concept_understanding_score == 1.0
    assert never_understood.concept_understanding_score < CONCEPT_SIMILARITY_THRESHOLD
    assert understood_not_applied.reasoning_summary != never_understood.reasoning_summary


def test_novel_distinguishes_no_understanding_from_weak_transfer_evidence():
    """Same structural requirement for NOVEL: 'remembered but too brief to
    show transfer' must differ visibly from 'never understood at all'."""
    remembered_too_brief = _assess_novel("Subnetting again.")
    never_understood = _assess_novel(
        "I would just ask my manager what to do in this situation since I "
        "am not sure how to proceed here."
    )
    assert remembered_too_brief.is_correct is False
    assert never_understood.is_correct is False
    assert remembered_too_brief.concept_understanding_score == 1.0
    assert remembered_too_brief.transfer_level == 0.0  # gated to zero, not scaled down
    assert never_understood.concept_understanding_score < CONCEPT_SIMILARITY_THRESHOLD
    assert remembered_too_brief.reasoning_summary != never_understood.reasoning_summary


def test_novel_word_count_never_inflates_transfer_score_for_pure_restatement():
    """
    Explicit test of the constraint: a long answer that merely restates
    the concept's own definition (no proposed scenario at all) still
    scores transfer_level == concept_understanding_score, NOT boosted by
    its length -- word count is a gate, never positive evidence.
    """
    verbose_restatement = _assess_novel(
        "Subnetting is a very important networking concept that I remember "
        "studying carefully. It involves dividing an IP network into "
        "smaller sub-networks, which really helps with organizing routing "
        "efficiently across a large system over time."
    )
    short_but_same_concept_value = _assess_novel("Subnetting.")
    assert verbose_restatement.concept_understanding_score == 1.0
    assert short_but_same_concept_value.concept_understanding_score == 1.0
    assert verbose_restatement.transfer_level == verbose_restatement.concept_understanding_score
    assert short_but_same_concept_value.transfer_level == 0.0


def test_novel_genuine_transfer_attempt_succeeds():
    result = _assess_novel(
        "Imagine organizing hotel room numbers so each floor's rooms share a "
        "prefix -- you'd divide the overall numbering range into smaller "
        "blocks per floor, the same idea as splitting an address space into "
        "smaller ranges."
    )
    assert result.is_correct is True
    assert result.outcome == OutcomeLabel.TRANSFER_SUCCESS


# ============================================================================
# Graph-neighbor enrichment mechanics
# ============================================================================

def test_get_neighbor_definitions_excludes_topic_and_self():
    concepts_by_id = {c.id: c for c in _ALL_CONCEPTS}
    graph = build_graph(_ALL_CONCEPTS, _ALL_RELATIONSHIPS)
    neighbors = get_neighbor_definitions(
        graph, concepts_by_id, "subnetting", exclude_id="firewall_configuration"
    )
    assert FIREWALL.definition not in neighbors
    assert SUBNETTING.definition not in neighbors
    assert IP_ADDRESSING.definition in neighbors
    assert NETWORK_SEGMENTATION.definition in neighbors


def test_get_neighbor_definitions_empty_for_unknown_concept():
    concepts_by_id = {c.id: c for c in _ALL_CONCEPTS}
    graph = build_graph(_ALL_CONCEPTS, _ALL_RELATIONSHIPS)
    assert get_neighbor_definitions(graph, concepts_by_id, "nonexistent", exclude_id=None) == []


def test_enrichment_improves_but_does_not_fully_solve_concept_2():
    """Concrete evidence that enrichment helps (higher score than without
    it) even though it isn't sufficient to flip the outcome for the exact
    known-limitation sentence."""
    answer = (
        "I would allocate different address ranges to each department so "
        "their traffic can be separated and managed independently."
    )
    with_enrichment = _assess_applied(answer, neighbor_definitions=NEIGHBOR_DEFS)
    without_enrichment = _assess_applied(answer, neighbor_definitions=None)
    assert with_enrichment.concept_understanding_score > without_enrichment.concept_understanding_score
    assert without_enrichment.is_correct is False  # still fails without enrichment
    assert with_enrichment.is_correct is False  # AND still fails even with enrichment


# ============================================================================
# SAME distance
# ============================================================================

def test_same_correct_recall_paraphrase_without_naming():
    result = _assess_same(
        "It's the practice of splitting one IP network up into several "
        "smaller sub-networks so routing is more efficient and organized."
    )
    assert result.is_correct is True
    assert result.outcome == OutcomeLabel.RECALL_SUCCESS
    assert result.topic_engagement_score is None
    assert result.transfer_level is None


def test_same_wrong_recall_fails():
    result = _assess_same("It's a rule that blocks traffic between two departments on a network.")
    assert result.is_correct is False
    assert result.outcome == OutcomeLabel.RECALL_FAILURE


def test_same_bare_name_without_definition_does_not_pass():
    """Unlike APPLIED/NOVEL, SAME has no name-based escape hatch -- the
    question IS 'define this,' so naming it isn't sufficient."""
    result = _assess_same("Subnetting.")
    assert result.is_correct is False


# ============================================================================
# MCQ path (forward-compatible; not exercised by the current demo)
# ============================================================================

def test_mcq_exact_match_correct():
    result = assess(
        question_type=QuestionType.MCQ, context_distance=ContextDistance.SAME,
        correct_answer="Option B", concept=SUBNETTING, topic=FIREWALL,
        raw_answer="Option B", now=NOW,
    )
    assert result.is_correct is True
    assert result.assessment_method == "mcq_exact_match"
    assert result.outcome == OutcomeLabel.RECALL_SUCCESS


def test_mcq_exact_match_case_and_whitespace_insensitive():
    result = assess(
        question_type=QuestionType.MCQ, context_distance=ContextDistance.APPLIED,
        correct_answer="Option B", concept=SUBNETTING, topic=FIREWALL,
        raw_answer="  option b  ", now=NOW,
    )
    assert result.is_correct is True


def test_mcq_wrong_option():
    result = assess(
        question_type=QuestionType.MCQ, context_distance=ContextDistance.NOVEL,
        correct_answer="Option B", concept=SUBNETTING, topic=FIREWALL,
        raw_answer="Option C", now=NOW,
    )
    assert result.is_correct is False
    assert result.outcome == OutcomeLabel.TRANSFER_FAILURE


# ============================================================================
# needs_intervention derivation
# ============================================================================

def test_needs_intervention_true_iff_incorrect():
    correct = _assess_applied(
        "Subnetting would help here by dividing the company's IP address "
        "range into separate subnets, so firewall rules can apply to each "
        "subnet as a whole."
    )
    incorrect = _assess_applied("The concept is Subnetting.")
    assert correct.needs_intervention is False
    assert incorrect.needs_intervention is True
