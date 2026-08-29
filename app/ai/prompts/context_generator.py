"""
Prompt templates for the Context Generator.

DOMAIN-BLIND BY CONSTRUCTION: this file must never contain vocabulary from
any specific seeded domain (no "subnet", "firewall", "osmosis", "cell",
etc.). All domain content enters only as data substituted into the
template at call time — see build_prompts(). This is the same constraint
already enforced on app/services/knowledge_graph.py and
app/services/recall_engine.py; tests/unit/test_context_generator.py
enforces it here too by scanning this file's own source for forbidden terms.
"""
from app.core.enums import ContextDistance

_DISTANCE_INSTRUCTIONS: dict[ContextDistance, str] = {
    ContextDistance.SAME: (
        "Ask a direct recall question about the target concept, similar to "
        "how it would originally be taught. A definitional or factual "
        "question is acceptable here."
    ),
    ContextDistance.APPLIED: (
        "Do NOT ask the learner to define or recall the target concept "
        "directly, and do NOT mention the target concept's name or "
        "definition anywhere in the question text — the learner must "
        "retrieve it themselves from memory. Do NOT describe or paraphrase "
        "the solving mechanism itself (for example, do not hint at actions "
        "like \"splitting,\" \"dividing,\" or \"partitioning\" if that is the "
        "technique the concept describes) — describe only the problem, "
        "constraints, or desired outcome, and let the learner supply the "
        "mechanism. Instead, describe a situation or problem set explicitly "
        "within the CURRENT TOPIC's context that REQUIRES the learner to "
        "recall and apply the (unnamed, unhinted) target concept to solve "
        "it. The question text must explicitly reference the current topic "
        "and describe enough concrete detail about the situation that "
        "recalling and applying the right concept is necessary to answer "
        "well."
    ),
    ContextDistance.NOVEL: (
        "Do NOT ask the learner to define or recall the target concept "
        "directly, and do NOT mention the target concept's name or "
        "definition anywhere in the question text — the learner must "
        "retrieve it themselves from memory. Do NOT describe or paraphrase "
        "the solving mechanism itself (for example, do not hint at actions "
        "like \"splitting,\" \"dividing,\" or \"partitioning\" if that is the "
        "technique the concept describes) — describe only the problem, "
        "constraints, or desired outcome, and let the learner supply the "
        "mechanism. Do NOT set the scenario in the current topic's context "
        "either. Instead, describe a plausible situation in a DIFFERENT "
        "context from both the target concept's original subject area and "
        "the current topic, with enough concrete detail that recalling and "
        "applying the (unnamed, unhinted) target concept is necessary to "
        "solve it."
    ),
}

_SYSTEM_PROMPT = (
    "You generate educational assessment questions for a spaced-recall "
    "learning system. You must respond with ONLY a single valid JSON "
    "object matching the schema described in the user message — no "
    "markdown code fences, no commentary, no extra text before or after "
    "the JSON."
)


def build_prompts(
    *,
    concept_name: str,
    concept_definition: str,
    topic_name: str,
    topic_definition: str,
    relationship_description: str,
    context_distance: ContextDistance,
    question_type: str,
    recent_question_texts: list[str],
) -> tuple[str, str]:
    """
    Returns (system_prompt, user_prompt). All domain content (names,
    definitions, relationship description) is injected here purely as
    f-string substitution — the surrounding instructions are fixed,
    domain-blind English that never changes based on what domain is
    seeded.
    """
    avoid_repeat = ""
    if recent_question_texts:
        joined = "\n".join(f"- {q}" for q in recent_question_texts)
        avoid_repeat = (
            "\n\nAvoid repeating or closely rephrasing these previously asked "
            f"questions about this concept:\n{joined}"
        )

    user_prompt = f"""Target concept: {concept_name}
Target concept definition: {concept_definition}

Current topic: {topic_name}
Current topic definition: {topic_definition}

Relationship between them: {relationship_description}

Context distance: {context_distance.value}
{_DISTANCE_INSTRUCTIONS[context_distance]}
{avoid_repeat}

Return a JSON object with exactly these fields:
{{
  "question_text": "...",
  "question_type": "{question_type}",
  "options": null,
  "correct_answer": "...",
  "evaluation_criteria": "a short note on what a correct answer must include"
}}"""

    return _SYSTEM_PROMPT, user_prompt
