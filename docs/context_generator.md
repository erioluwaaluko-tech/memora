# Context Generator (CHALLENGE)

## What this is

The Context Generator implements the `CHALLENGE` stage of the Memora
Learning Loop: turning an already-surfaced concept into a question the
learner must actually answer.

**Its purpose is not generic question generation — it's knowledge
transfer.** The core objective is taking a concept SCAN + Why Now already
decided is at risk, and forcing the learner to *apply* it within (or
beyond) their current topic, not just recite it back.

## Most important architectural rule

**The Context Generator does not decide whether a concept should have
been surfaced.** That decision belongs entirely to SCAN (Phase 3) and is
already recorded in a `RecallEvent`. `POST /session/{id}/challenge/{concept_id}`
requires that event to already exist — it looks it up via the exact same
`get_latest_recall_event()` function Phase 4 uses, and 404s if it's
missing, with an explicit message: *"CHALLENGE will not generate a
question for a concept SCAN has not already decided to surface."*

The graph relationship used to build the question (`relation_path`,
`graph_hops`) is read from the `RecallCandidate` Phase 3 already computed
— deserialized verbatim from `RecallEvent.reasoning`, the same pattern
Phase 4 established. Nothing here re-runs graph traversal or re-scores
relevance.

## Pipeline

```
current topic + surfaced concept + graph relationship + learner context
                              ↓
                    ChallengeQuestion
```

Concretely: `topic` and `concept` (both `Concept` rows), the
`RecallCandidate` (graph relationship), and `recent_question_texts` (so
the same concept isn't asked about identically twice in a session) all
feed `generate_challenge()`.

## Context distances

| Distance | What it asks | Default? |
|---|---|---|
| `SAME` | Direct recall, similar to how the concept was originally taught. Definitional framing is explicitly allowed here. | No |
| `APPLIED` | The concept must be applied *within the current topic*. The question explicitly names the current topic. | **Yes** — this is the core demonstration of Memora's value |
| `NOVEL` | The concept must be applied in a scenario that is neither the current topic nor how it was originally taught. | No |

`APPLIED` is the default because it's the direct answer to Memora's
central claim: previously-learned knowledge should stay connected to what
you're learning *now*, not float in isolation.

## Avoiding disguised definition-recall (requirement: APPLIED/NOVEL must not be answerable by rote definition)

Two layers, not one:

1. **The deterministic fallback is structurally scenario-based by
   construction** for APPLIED/NOVEL — it is never phrased as "What is
   X?", so it satisfies this requirement by design, not by post-hoc
   filtering.
2. **The AI path has an explicit heuristic guard**
   (`_looks_like_definition_recall`): if a schema-valid AI response for a
   non-`SAME` distance starts with "What is/are", "Define", or "What
   does", it's treated as a failed generation and the deterministic
   fallback is used instead. This is a heuristic, not a semantic
   guarantee — it catches the most common failure pattern (a model
   ignoring the instruction) without attempting real natural-language
   understanding.

## Reliability: AI provider, validation, and fallback

New in Phase 5: `app/ai/` (previously an empty placeholder).

- `app/ai/provider.py` — the `AIProvider` interface and a concrete
  `AnthropicProvider`. This is the *only* file allowed to import the
  `anthropic` SDK, so the model/provider can be swapped later without
  touching any service.
- `app/ai/validators.py` — `generate_validated()`: calls the provider,
  parses and validates the JSON against a Pydantic schema, retries once
  with an error-correction prompt on failure, and returns `None` (never
  raises) if every attempt fails. Generic and reusable by any future
  phase needing validated AI output.
- `app/ai/prompts/context_generator.py` — the prompt templates.
  **Domain-blind by construction**: the fixed instruction text contains
  zero domain vocabulary; concept/topic names and definitions are
  injected only as data at call time. Tested directly (see
  `tests/unit/test_context_generator_prompts.py`) against the actual
  runtime template constants, not just the file's raw source (which would
  also flag illustrative comments as false positives).

`app.ai.provider.get_default_provider()` returns `None` — forcing the
deterministic fallback — whenever `DEMO_MODE=true` (the default) or no
`ANTHROPIC_API_KEY` is configured. **This is why every question generated
in this repository's test suite and default local setup is
`generation_method: "template_fallback"`** — that's the correct,
reliable, demo-safe behavior, not a limitation being worked around.

## MVP scope decision: SHORT_ANSWER only

Phase 5 always generates `SHORT_ANSWER` questions, for both the AI and
fallback paths. `QuestionType.MCQ` remains on the schema for forward
compatibility, but generating meaningfully-wrong, domain-blind MCQ
distractors without any domain-specific code is a materially harder
problem than short-answer generation, and MCQ-vs-short-answer grading
strategy is really a Phase 6 (Assessment) concern. This is a deliberate,
disclosed scope decision, not a silent omission.

## What Phase 6 gets

Every `ChallengeQuestion` is self-contained: `concept_id`/`concept_name`
(source), `topic_id`/`topic_name` (current topic), `context_distance`,
`question_type`, `correct_answer`, and `evaluation_criteria` (grading
guidance) — everything the original spec asked Phase 5 to hand off, with
no need for Phase 6 to look anything else up. `source_recall_event_id`
provides full provenance back to the SCAN decision that triggered it.

**Assessment and Intervention are explicitly not implemented in this
phase.**

## What's persisted

A `Question` row (table scaffolded in Phase 1, unused until now) is saved
for every generated challenge — AI or fallback — including the new
`evaluation_criteria`, `generation_method`, and `source_recall_event_id`
columns added in this phase. Recent question text for a concept is read
back to avoid repeating the same question in the same session.
