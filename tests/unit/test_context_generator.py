"""
Unit tests for app.services.context_generator.generate_challenge().

Uses a synthetic "widget" concept/topic pair (not networking or biology)
for the domain-blindness checks, matching the pattern already established
in test_knowledge_graph.py and test_recall_engine.py.
"""
from datetime import datetime

from app.ai.provider import AIProvider
from app.core.enums import ContextDistance, RecallReasonCode
from app.models.concept import Concept
from app.schemas.recall import RecallCandidate
from app.schemas.why_now import PriorityFactor
from app.services.context_generator import generate_challenge

NOW = datetime(2026, 8, 27, 12, 0, 0)


def _concept(id_, name, definition) -> Concept:
    return Concept(id=id_, name=name, definition=definition, importance=0.8, difficulty=0.5)


def _candidate(relation_path, hops) -> RecallCandidate:
    return RecallCandidate(
        concept_id="widget_alpha",
        priority_score=0.65,
        reason_code=RecallReasonCode.SURFACED,
        graph_hops=hops,
        relation_path=relation_path,
        factors=[
            PriorityFactor(
                name="forgetting_risk", weight=0.35, value=0.6,
                weighted_contribution=0.21, description="...",
            ),
        ],
    )


WIDGET_CONCEPT = _concept("widget_alpha", "Widget Alpha", "A mechanism that regulates flow between two states.")
WIDGET_TOPIC = _concept("widget_beta", "Widget Beta", "A larger system that coordinates several mechanisms.")


class _FakeProvider(AIProvider):
    def __init__(self, response: str):
        self.response = response
        self.call_count = 0

    def generate_json(self, system_prompt: str, user_prompt: str, max_tokens: int = 1000) -> str:
        self.call_count += 1
        return self.response


# --- Deterministic fallback path (provider=None) ---

def test_fallback_same_is_definitional():
    result = generate_challenge(
        concept=WIDGET_CONCEPT, topic=WIDGET_TOPIC, candidate=_candidate(["APPLIED_IN"], 1),
        context_distance=ContextDistance.SAME, recall_event_id="re-1", provider=None, now=NOW,
    )
    assert result.generation_method == "template_fallback"
    assert result.context_distance == ContextDistance.SAME
    assert "Widget Alpha" in result.question_text


def test_fallback_applied_never_names_concept_or_reveals_definition():
    """
    The core requirement: the learner must retrieve the concept themselves.
    question_text must reference the topic (so it's grounded), but must
    NOT contain the concept's name or its definition text.
    """
    result = generate_challenge(
        concept=WIDGET_CONCEPT, topic=WIDGET_TOPIC, candidate=_candidate(["APPLIED_IN"], 1),
        context_distance=ContextDistance.APPLIED, recall_event_id="re-1", provider=None, now=NOW,
    )
    assert "Widget Beta" in result.question_text  # grounded in the current topic
    assert "Widget Alpha" not in result.question_text  # concept name withheld
    assert WIDGET_CONCEPT.definition not in result.question_text  # definition withheld
    assert not result.question_text.lower().startswith("what is")  # requirement #4
    # Backend/grading fields are still fully informative -- they are never
    # shown to the learner before answering, so withholding information
    # there would only hurt Phase 6, not protect the retrieval test.
    assert "Widget Alpha" in result.correct_answer
    assert WIDGET_CONCEPT.definition in result.correct_answer


def test_fallback_novel_never_names_concept_or_reveals_definition():
    result = generate_challenge(
        concept=WIDGET_CONCEPT, topic=WIDGET_TOPIC, candidate=_candidate(["APPLIED_IN"], 1),
        context_distance=ContextDistance.NOVEL, recall_event_id="re-1", provider=None, now=NOW,
    )
    assert "Widget Alpha" not in result.question_text
    assert WIDGET_CONCEPT.definition not in result.question_text
    assert "unrelated" in result.question_text.lower()
    assert not result.question_text.lower().startswith("what is")
    assert "Widget Alpha" in result.correct_answer
    assert WIDGET_CONCEPT.definition in result.correct_answer


def test_fallback_same_is_allowed_to_name_the_concept():
    """SAME is direct recall by design -- naming the concept is expected
    and required (you can't ask 'what is X' without saying X)."""
    result = generate_challenge(
        concept=WIDGET_CONCEPT, topic=WIDGET_TOPIC, candidate=_candidate(["APPLIED_IN"], 1),
        context_distance=ContextDistance.SAME, recall_event_id="re-1", provider=None, now=NOW,
    )
    assert "Widget Alpha" in result.question_text


def test_fallback_never_produces_definition_recall_for_applied_or_novel():
    for distance in (ContextDistance.APPLIED, ContextDistance.NOVEL):
        result = generate_challenge(
            concept=WIDGET_CONCEPT, topic=WIDGET_TOPIC, candidate=_candidate(["APPLIED_IN"], 1),
            context_distance=distance, recall_event_id="re-1", provider=None, now=NOW,
        )
        lowered = result.question_text.strip().lower()
        assert not lowered.startswith(("what is", "what are", "define", "what does"))


def test_provenance_fields_trace_back_to_recall_event():
    """The most important architectural rule, checkable: source_recall_event_id
    must be exactly the id passed in, never something the generator invents."""
    result = generate_challenge(
        concept=WIDGET_CONCEPT, topic=WIDGET_TOPIC, candidate=_candidate(["APPLIED_IN"], 1),
        context_distance=ContextDistance.APPLIED, recall_event_id="specific-recall-event-id-123",
        provider=None, now=NOW,
    )
    assert result.source_recall_event_id == "specific-recall-event-id-123"
    assert result.concept_id == "widget_alpha"
    assert result.topic_id == "widget_beta"


def test_relationship_to_topic_matches_candidate_path():
    result = generate_challenge(
        concept=WIDGET_CONCEPT, topic=WIDGET_TOPIC,
        candidate=_candidate(["PREREQUISITE_OF", "APPLIED_IN"], 2),
        context_distance=ContextDistance.APPLIED, recall_event_id="re-1", provider=None, now=NOW,
    )
    assert result.relationship_to_topic == "PREREQUISITE_OF -> APPLIED_IN Widget Beta"


def test_question_id_is_unique_per_call():
    r1 = generate_challenge(
        concept=WIDGET_CONCEPT, topic=WIDGET_TOPIC, candidate=_candidate(["APPLIED_IN"], 1),
        context_distance=ContextDistance.APPLIED, recall_event_id="re-1", provider=None, now=NOW,
    )
    r2 = generate_challenge(
        concept=WIDGET_CONCEPT, topic=WIDGET_TOPIC, candidate=_candidate(["APPLIED_IN"], 1),
        context_distance=ContextDistance.APPLIED, recall_event_id="re-1", provider=None, now=NOW,
    )
    assert r1.question_id != r2.question_id


# --- AI path (fake provider, no real network) ---

def test_ai_path_used_when_provider_returns_valid_non_recall_output():
    valid_json = (
        '{"question_text": "While designing Widget Beta, you need a way to keep '
        'two internal states properly separated so they do not interfere with '
        'each other. What approach you learned previously would help you organize '
        'that separation, and how would it support Widget Beta?", '
        '"question_type": "SHORT_ANSWER", "options": null, '
        '"correct_answer": "It should sit between the two states it regulates.", '
        '"evaluation_criteria": "Must reference Widget Beta explicitly."}'
    )
    provider = _FakeProvider(valid_json)
    result = generate_challenge(
        concept=WIDGET_CONCEPT, topic=WIDGET_TOPIC, candidate=_candidate(["APPLIED_IN"], 1),
        context_distance=ContextDistance.APPLIED, recall_event_id="re-1", provider=provider, now=NOW,
    )
    assert result.generation_method == "ai_generated"
    assert "Widget Beta" in result.question_text
    assert "Widget Alpha" not in result.question_text
    assert provider.call_count == 1


def test_ai_path_falls_back_when_provider_names_the_concept_for_applied():
    """Schema-valid, doesn't match the 'what is' prefix guard, but still
    names the concept directly -- must be caught by the separate
    name/definition-reveal guard, not just the prefix check."""
    bad_json = (
        '{"question_text": "In Widget Beta, how does Widget Alpha reduce '
        'interference between components?", "question_type": "SHORT_ANSWER", '
        '"options": null, "correct_answer": "It separates the states.", '
        '"evaluation_criteria": "..."}'
    )
    provider = _FakeProvider(bad_json)
    result = generate_challenge(
        concept=WIDGET_CONCEPT, topic=WIDGET_TOPIC, candidate=_candidate(["APPLIED_IN"], 1),
        context_distance=ContextDistance.APPLIED, recall_event_id="re-1", provider=provider, now=NOW,
    )
    assert result.generation_method == "template_fallback"
    assert "Widget Alpha" not in result.question_text


def test_ai_path_falls_back_when_provider_pastes_definition_for_novel():
    """Doesn't name the concept, but pastes its definition verbatim --
    should also be caught by the substring check in _reveals_concept."""
    bad_json = (
        '{"question_text": "Somewhere far from Widget Beta, you need '
        f'{WIDGET_CONCEPT.definition} Describe where.", '
        '"question_type": "SHORT_ANSWER", "options": null, '
        '"correct_answer": "...", "evaluation_criteria": "..."}'
    )
    provider = _FakeProvider(bad_json)
    result = generate_challenge(
        concept=WIDGET_CONCEPT, topic=WIDGET_TOPIC, candidate=_candidate(["APPLIED_IN"], 1),
        context_distance=ContextDistance.NOVEL, recall_event_id="re-1", provider=provider, now=NOW,
    )
    assert result.generation_method == "template_fallback"
    assert WIDGET_CONCEPT.definition not in result.question_text


def test_reveals_concept_guard_does_not_catch_paraphrases():
    """
    Honest limitation, documented and tested rather than hidden: a
    near-verbatim paraphrase (not an exact substring match) will NOT be
    caught by this heuristic. This test exists to make that limitation
    explicit and regression-checked, not to celebrate it.
    """
    paraphrased_json = (
        '{"question_text": "Somewhere far from Widget Beta, a mechanism '
        'that regulates the flow between a pair of states is required. '
        'Describe where.", "question_type": "SHORT_ANSWER", "options": null, '
        '"correct_answer": "...", "evaluation_criteria": "..."}'
    )
    provider = _FakeProvider(paraphrased_json)
    result = generate_challenge(
        concept=WIDGET_CONCEPT, topic=WIDGET_TOPIC, candidate=_candidate(["APPLIED_IN"], 1),
        context_distance=ContextDistance.NOVEL, recall_event_id="re-1", provider=provider, now=NOW,
    )
    # This documents the limitation rather than asserting desired behavior:
    # the paraphrase slips through as "ai_generated" despite substantively
    # revealing the concept, because the guard is a substring check, not
    # semantic understanding. See docs/context_generator.md.
    assert result.generation_method == "ai_generated"


def test_ai_path_falls_back_when_provider_returns_definition_recall_for_applied():
    """Even schema-valid AI output should be rejected if it's a disguised
    definition-recall question for a non-SAME distance (requirement #4)."""
    bad_json = (
        '{"question_text": "What is Widget Alpha?", "question_type": "SHORT_ANSWER", '
        '"options": null, "correct_answer": "A mechanism.", "evaluation_criteria": "..."}'
    )
    provider = _FakeProvider(bad_json)
    result = generate_challenge(
        concept=WIDGET_CONCEPT, topic=WIDGET_TOPIC, candidate=_candidate(["APPLIED_IN"], 1),
        context_distance=ContextDistance.APPLIED, recall_event_id="re-1", provider=provider, now=NOW,
    )
    assert result.generation_method == "template_fallback"
    assert "Widget Beta" in result.question_text  # the fallback's own topic-connection guarantee


def test_ai_path_falls_back_on_malformed_output():
    provider = _FakeProvider("not valid json at all, and stays that way")
    result = generate_challenge(
        concept=WIDGET_CONCEPT, topic=WIDGET_TOPIC, candidate=_candidate(["APPLIED_IN"], 1),
        context_distance=ContextDistance.APPLIED, recall_event_id="re-1", provider=provider, now=NOW,
    )
    assert result.generation_method == "template_fallback"
    # provider is retried once by generate_validated before giving up
    assert provider.call_count == 2


def test_definition_recall_allowed_for_same_distance_from_ai():
    """SAME distance explicitly permits definitional framing -- the guard
    only applies to APPLIED/NOVEL."""
    valid_json = (
        '{"question_text": "What is Widget Alpha?", "question_type": "SHORT_ANSWER", '
        '"options": null, "correct_answer": "A mechanism.", "evaluation_criteria": "..."}'
    )
    provider = _FakeProvider(valid_json)
    result = generate_challenge(
        concept=WIDGET_CONCEPT, topic=WIDGET_TOPIC, candidate=_candidate(["APPLIED_IN"], 1),
        context_distance=ContextDistance.SAME, recall_event_id="re-1", provider=provider, now=NOW,
    )
    assert result.generation_method == "ai_generated"
