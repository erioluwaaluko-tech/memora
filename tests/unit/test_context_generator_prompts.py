"""
Tests for app.ai.prompts.context_generator.

Includes a domain-blindness check on the actual runtime template content
(the fixed instruction strings that get sent to the model), mirroring the
functional-testing style already used for knowledge_graph.py's
domain-blindness proof: test what actually executes/gets sent, not the
file's raw source text (which would also flag illustrative comments
explaining the constraint itself as false positives).
"""
from app.ai.prompts.context_generator import _DISTANCE_INSTRUCTIONS, _SYSTEM_PROMPT, build_prompts
from app.core.enums import ContextDistance

_FORBIDDEN_DOMAIN_TERMS = [
    "subnet", "firewall", "ip address", "network segmentation", "cidr",
    "osmosis", "cell membrane", "homeostasis", "cybersecurity", "biology",
]


def test_fixed_template_content_is_domain_blind():
    """Checks only the actual fixed strings sent to the model (system
    prompt + per-distance instructions) -- not the module's docstrings or
    comments, which may legitimately name example domains for
    documentation purposes without that text ever reaching the model."""
    combined = (_SYSTEM_PROMPT + " " + " ".join(_DISTANCE_INSTRUCTIONS.values())).lower()
    found = [term for term in _FORBIDDEN_DOMAIN_TERMS if term in combined]
    assert found == [], f"Fixed prompt template content contains domain vocabulary: {found}"


def test_build_prompts_output_contains_no_domain_leakage_beyond_injected_data():
    """Functional check: call build_prompts() with synthetic (non-real-domain)
    concept/topic data across all three context distances, and confirm no
    real-domain vocabulary appears anywhere in the assembled prompt --
    proving the function itself introduces none, only what's passed in."""
    for distance in ContextDistance:
        _, user = build_prompts(
            concept_name="Widget Alpha", concept_definition="A thing that does X.",
            topic_name="Widget Beta", topic_definition="A thing that does Y.",
            relationship_description="APPLIED_IN Widget Beta",
            context_distance=distance, question_type="SHORT_ANSWER", recent_question_texts=[],
        )
        lowered = user.lower()
        found = [term for term in _FORBIDDEN_DOMAIN_TERMS if term in lowered]
        assert found == [], f"build_prompts() leaked domain vocabulary for {distance}: {found}"


def test_build_prompts_same_allows_definitional_framing():
    system, user = build_prompts(
        concept_name="Widget Alpha", concept_definition="A thing that does X.",
        topic_name="Widget Beta", topic_definition="A thing that does Y.",
        relationship_description="APPLIED_IN Widget Beta",
        context_distance=ContextDistance.SAME,
        question_type="SHORT_ANSWER", recent_question_texts=[],
    )
    assert "Widget Alpha" in user
    assert "SAME" in user
    assert "direct recall" in user.lower() or "recall question" in user.lower()


def test_build_prompts_applied_forbids_direct_definition_and_requires_topic_reference():
    _, user = build_prompts(
        concept_name="Widget Alpha", concept_definition="A thing that does X.",
        topic_name="Widget Beta", topic_definition="A thing that does Y.",
        relationship_description="APPLIED_IN Widget Beta",
        context_distance=ContextDistance.APPLIED,
        question_type="SHORT_ANSWER", recent_question_texts=[],
    )
    assert "do not" in user.lower()
    assert "current topic" in user.lower()
    assert "Widget Beta" in user  # topic name injected as data


def test_build_prompts_novel_requires_different_scenario():
    _, user = build_prompts(
        concept_name="Widget Alpha", concept_definition="A thing that does X.",
        topic_name="Widget Beta", topic_definition="A thing that does Y.",
        relationship_description="APPLIED_IN Widget Beta",
        context_distance=ContextDistance.NOVEL,
        question_type="SHORT_ANSWER", recent_question_texts=[],
    )
    assert "different" in user.lower()


def test_build_prompts_includes_recent_question_avoidance():
    _, user = build_prompts(
        concept_name="Widget Alpha", concept_definition="A thing that does X.",
        topic_name="Widget Beta", topic_definition="A thing that does Y.",
        relationship_description="APPLIED_IN Widget Beta",
        context_distance=ContextDistance.APPLIED,
        question_type="SHORT_ANSWER",
        recent_question_texts=["Previously asked question text?"],
    )
    assert "Previously asked question text?" in user
    assert "avoid" in user.lower()


def test_build_prompts_without_recent_questions_has_no_avoidance_section():
    _, user = build_prompts(
        concept_name="Widget Alpha", concept_definition="A thing that does X.",
        topic_name="Widget Beta", topic_definition="A thing that does Y.",
        relationship_description="APPLIED_IN Widget Beta",
        context_distance=ContextDistance.APPLIED,
        question_type="SHORT_ANSWER", recent_question_texts=[],
    )
    assert "avoid repeating" not in user.lower()
