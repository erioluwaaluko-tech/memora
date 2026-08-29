"""
Context Generator service — Phase 5 (CHALLENGE).

MOST IMPORTANT ARCHITECTURAL RULE: this module does not decide whether a
concept should be recalled. That decision was already made by the Recall
Engine (SCAN) and is read back here via a required RecallEvent lookup (see
app/api/routes/session.py::challenge) — if no RecallEvent exists for the
requested (session, concept) pair, the route 404s before this module is
ever called. generate_challenge() takes the already-scored RecallCandidate
as an input; it never re-filters by graph relevance or re-scores anything.

PIPELINE: current topic + surfaced concept + graph relationship (from the
RecallCandidate Phase 3 already computed) + learner context (mastery,
recent question history) -> a ChallengeQuestion.

RELIABILITY: tries an injected AIProvider first (if one is given); on any
failure — schema validation failure, a definition-recall question where
one wasn't wanted, or the provider raising at all — falls back to a
deterministic template. The fallback is not a lesser citizen: it's
domain-blind, explicitly connects concept to topic for APPLIED/NOVEL, and
is exercised by its own dedicated tests, not just as an escape hatch.

DOMAIN-BLIND BY CONSTRUCTION: every function here uses only concept.name,
concept.definition, topic.name, topic.definition, and the relationship
path already computed by Phase 3 — never anything domain-specific baked
into code.
"""
import uuid
from datetime import datetime

from app.ai.prompts.context_generator import build_prompts
from app.ai.provider import AIProvider
from app.ai.validators import generate_validated
from app.core.enums import ContextDistance, QuestionType, RelationType
from app.core.logging import get_logger
from app.models.concept import Concept
from app.schemas.challenge import ChallengeQuestion, RawChallengeOutput
from app.schemas.recall import RecallCandidate

logger = get_logger(__name__)

# Phase 5 MVP scope decision: always generate SHORT_ANSWER questions, for
# both the AI and fallback paths. MCQ distractor generation that's both
# meaningfully wrong AND domain-blind (no hardcoded per-domain distractor
# logic) is a genuinely harder problem than short-answer generation, and
# MCQ vs. short-answer grading is really a Phase 6 (Assessment) concern.
# `QuestionType` stays on the schema for forward compatibility, but Phase 5
# does not attempt MCQ generation. Flagging this explicitly as a scope
# decision rather than a silent omission.
_QUESTION_TYPE = QuestionType.SHORT_ANSWER

# Structural (not semantic) guard against definition-recall questions
# disguised as APPLIED/NOVEL. This is a heuristic, not a guarantee — it
# catches the most common failure pattern (an LLM ignoring the instruction
# and asking "What is X?" anyway) without attempting real NLU.
_DEFINITION_RECALL_PREFIXES = ("what is ", "what are ", "define ", "what does ")

# Natural-language phrasing for retrieval-cue sentences, e.g. "something
# you learned that is *a prerequisite of* Firewall Configuration." Mirrors
# the same mapping style as the private _RELATION_PHRASES dict in
# app.services.why_now — kept as an independent copy here rather than
# importing a private name from that protected module. This is a small,
# static lookup table, not decision-making logic, so the duplication is
# the same kind of disclosed, non-substantive overlap as
# _build_relationship_description below.
_RELATION_PHRASES: dict[str, str] = {
    RelationType.PREREQUISITE_OF.value: "a prerequisite of",
    RelationType.DEPENDS_ON.value: "a dependency of",
    RelationType.APPLIED_IN.value: "applied in",
    RelationType.PART_OF.value: "part of",
    RelationType.RELATED_TO.value: "related to",
}


def generate_challenge(
    *,
    concept: Concept,
    topic: Concept,
    candidate: RecallCandidate,
    context_distance: ContextDistance,
    recall_event_id: str,
    recent_question_texts: list[str] | None = None,
    provider: AIProvider | None = None,
    now: datetime | None = None,
) -> ChallengeQuestion:
    """
    Build one ChallengeQuestion. `candidate` must be the RecallCandidate
    Phase 3 already produced for this concept (typically deserialized from
    a persisted RecallEvent.reasoning — see the API route). `provider`
    should come from app.ai.provider.get_default_provider(), which already
    encodes the DEMO_MODE/no-API-key policy; passing None here always uses
    the deterministic fallback.
    """
    now = now or datetime.utcnow()
    recent_question_texts = recent_question_texts or []
    relationship_description = _build_relationship_description(candidate, topic.name)

    raw_output: RawChallengeOutput | None = None
    generation_method: str = "template_fallback"

    if provider is not None:
        raw_output = _try_ai_generation(
            provider, concept, topic, relationship_description, context_distance,
            recent_question_texts,
        )
        if raw_output is not None:
            generation_method = "ai_generated"

    if raw_output is None:
        raw_output = _generate_template_fallback(
            concept, topic, candidate.relation_path, context_distance
        )
        generation_method = "template_fallback"

    return ChallengeQuestion(
        question_id=str(uuid.uuid4()),
        concept_id=concept.id,
        concept_name=concept.name,
        topic_id=topic.id,
        topic_name=topic.name,
        context_distance=context_distance,
        question_type=raw_output.question_type,
        question_text=raw_output.question_text,
        options=raw_output.options,
        correct_answer=raw_output.correct_answer,
        evaluation_criteria=raw_output.evaluation_criteria,
        relationship_to_topic=relationship_description,
        generation_method=generation_method,
        source_recall_event_id=recall_event_id,
        generated_at=now,
    )


def _try_ai_generation(
    provider: AIProvider,
    concept: Concept,
    topic: Concept,
    relationship_description: str,
    context_distance: ContextDistance,
    recent_question_texts: list[str],
) -> RawChallengeOutput | None:
    system_prompt, user_prompt = build_prompts(
        concept_name=concept.name,
        concept_definition=concept.definition,
        topic_name=topic.name,
        topic_definition=topic.definition,
        relationship_description=relationship_description,
        context_distance=context_distance,
        question_type=_QUESTION_TYPE.value,
        recent_question_texts=recent_question_texts,
    )

    result = generate_validated(provider, RawChallengeOutput, system_prompt, user_prompt)
    if result is None:
        return None

    if context_distance != ContextDistance.SAME:
        if _looks_like_definition_recall(result.question_text):
            logger.warning(
                "AI-generated %s question looked like definition recall; falling back. text=%r",
                context_distance.value, result.question_text,
            )
            return None
        if _reveals_concept(result.question_text, concept):
            logger.warning(
                "AI-generated %s question revealed the concept name/definition; "
                "falling back. text=%r",
                context_distance.value, result.question_text,
            )
            return None

    return result


def _looks_like_definition_recall(question_text: str) -> bool:
    lowered = question_text.strip().lower()
    return any(lowered.startswith(prefix) for prefix in _DEFINITION_RECALL_PREFIXES)


def _reveals_concept(question_text: str, concept: Concept) -> bool:
    """
    Heuristic (not a semantic guarantee — a paraphrase could still slip
    through) check for whether a question text names the target concept or
    pastes in its definition. This is what enforces "the learner should
    retrieve the concept themselves" for APPLIED/NOVEL: the question is
    allowed to describe the current topic in as much detail as it likes,
    but must not name or define the very thing being tested for recall.
    """
    lowered = question_text.lower()
    if concept.name.lower() in lowered:
        return True
    if len(concept.definition) > 15 and concept.definition.lower() in lowered:
        return True
    return False


def _build_relationship_description(candidate: RecallCandidate, topic_name: str) -> str:
    """
    Mirrors the same simple literal-label style as the private helper in
    app.services.why_now (`_build_relationship_to_topic`). Kept as an
    independent one-line formatting helper here rather than importing a
    private function from that protected module — this duplicates pure
    string formatting, not any decision-making logic (nothing about
    whether/how to score is repeated).
    """
    return " -> ".join(candidate.relation_path) + f" {topic_name}"


def _human_relation_phrase(relation_path: list[str]) -> str:
    """Natural-language retrieval cue for a single-hop relationship. For
    multi-hop chains, a generic phrase is used rather than an awkward
    chained sentence (e.g. "a prerequisite of a prerequisite of...")."""
    if len(relation_path) == 1:
        return _RELATION_PHRASES.get(relation_path[0], "connected to")
    return "connected to"


def _lowercase_first(text: str) -> str:
    """Used to fold a concept/topic's own definition into an appositive
    clause (e.g. "Widget Beta — a system that does X.") without an
    awkward capital letter mid-sentence."""
    return text[:1].lower() + text[1:] if text else text


def _generate_template_fallback(
    concept: Concept, topic: Concept, topic_relation_path: list[str], context_distance: ContextDistance
) -> RawChallengeOutput:
    """
    Deterministic, domain-blind fallback. For APPLIED/NOVEL, `question_text`
    deliberately never contains `concept.name` or `concept.definition` —
    the learner must retrieve which previously-learned concept applies
    themselves, using only a structural retrieval cue (its relationship to
    the current topic) and the topic's own description. `correct_answer`
    and `evaluation_criteria` remain fully informative: they are backend
    grading metadata, never shown to the learner before they answer, and
    Phase 6 (Assessment) needs the concept named explicitly there.

    KNOWN LIMITATION: without any domain knowledge, this template cannot
    construct a rich, concrete scenario the way a comparable AI path (or a
    human) could (e.g. "you're configuring rules for separate Finance and
    Engineering networks..."). It relies on the topic's own definition plus
    a structural relationship cue instead. This is an honest trade-off of a
    zero-domain-knowledge deterministic fallback, not a hidden shortcut —
    see docs/context_generator.md.
    """
    if context_distance == ContextDistance.SAME:
        return RawChallengeOutput(
            question_text=f"In your own words, what is {concept.name}?",
            question_type=_QUESTION_TYPE,
            options=None,
            correct_answer=concept.definition,
            evaluation_criteria=f"Answer should capture the core idea: {concept.definition}",
        )

    phrase = _human_relation_phrase(topic_relation_path)

    if context_distance == ContextDistance.APPLIED:
        return RawChallengeOutput(
            question_text=(
                f"You are currently working on {topic.name} — "
                f"{_lowercase_first(topic.definition)} Think back to something "
                f"you learned earlier that is {phrase} {topic.name}. Without "
                "stating its definition, name that concept and explain "
                f"specifically how you would use it to address {topic.name}."
            ),
            question_type=_QUESTION_TYPE,
            options=None,
            correct_answer=(
                f"The expected concept is {concept.name}: {concept.definition} "
                f"A correct answer names {concept.name} and explains how it "
                f"applies to {topic.name}."
            ),
            evaluation_criteria=(
                f"Answer must correctly identify {concept.name} (not just any "
                f"related-sounding idea) and explicitly explain its application "
                f"to {topic.name}. Do not give credit for a vague answer that "
                f"never names the concept, or one that names it but never "
                f"connects it to {topic.name}."
            ),
        )

    # NOVEL
    return RawChallengeOutput(
        question_text=(
            f"Recall a concept you learned earlier that is {phrase} "
            f"{topic.name}. Without stating its definition, name that "
            "concept. Then, thinking of a situation completely unrelated to "
            f"{topic.name}, describe how that same concept would still "
            "apply there, and explain why."
        ),
        question_type=_QUESTION_TYPE,
        options=None,
        correct_answer=(
            f"The expected concept is {concept.name}: {concept.definition} "
            f"A correct answer names {concept.name}, proposes a plausible "
            f"scenario outside {topic.name}, and explains {concept.name}'s "
            "relevance there."
        ),
        evaluation_criteria=(
            f"Answer must correctly identify {concept.name}, describe a "
            f"genuinely different scenario from {topic.name}, and correctly "
            f"apply {concept.name} to it."
        ),
    )
