# Why Now (SURFACE)

## What this is

Why Now implements the `SURFACE` stage of the Memora Learning Loop:
answering "why am I seeing this concept, right now?" for anything the
Recall Engine (`SCAN`) has surfaced.

**This module computes nothing new.** It is pure assembly over two things
that already exist:

1. The `RecallCandidate` Phase 3 already scored — deserialized verbatim
   from the persisted `RecallEvent.reasoning` JSON. Same factors, same
   weights, same values SCAN produced. Not recalculated.
2. A `KnowledgeHealthReport` from a direct call to
   `app.services.knowledge_health.compute_health()` — the exact same
   function Knowledge Health's own `/learner/{id}/health` routes call.

The only genuinely new logic in `app/services/why_now.py` is turning those
numbers into a sentence: the relationship label and the narrative are both
built from deterministic string templates, never an LLM call, so the same
recall event produces byte-identical explanations every time it's replayed
via `GET /session/{id}/explain/{concept_id}`.

## Why this matters for the protected baseline

Phase 1–3 (Setup, Knowledge Health, Recall Engine) are treated as a
protected architectural baseline. Why Now was built under an explicit
constraint: it must consume `RecallEngine`/`KnowledgeHealth` outputs, not
invent competing logic. Concretely:

- Zero changes to `app/services/decay.py`, `knowledge_health.py`,
  `recall_engine.py`, or `knowledge_graph.py`.
- Zero changes to any Phase 1–3 Pydantic schema — `PriorityFactor` and
  `WhyNowExplanation` were already fully specified when Phase 3 was built
  and needed no additions.
- Exactly two `app/` files touched, both purely additively: one new
  function in `recall_repo.py` (`get_latest_recall_event` — a read, no
  change to `create_recall_event`), and one new route function appended to
  `session.py` (`explain` — `scan()` is byte-for-byte unchanged).
- The full pre-existing 48-test suite was re-run and confirmed passing
  before this phase was considered complete.

## What gets built

**`relationship_to_topic`** — a short literal label from the graph path
Phase 3 already found, e.g. `"APPLIED_IN Firewall Configuration"` for a
direct edge, or the full relation chain for multi-hop connections (e.g.
`"PREREQUISITE_OF -> APPLIED_IN Firewall Configuration"`).

**`narrative`** — three deterministic clauses concatenated:
1. *Relationship*: `"{concept} is {a prerequisite of / applied in / ...} {topic}."`
2. *Health*: `"Its status is {STATUS} (mastery X.XX, stability X.XX, last recalled N day(s) ago)."`
3. *Priority*: `"It scored X.XX recall priority, driven mainly by {factor} (contributing X.XX) and {factor} (contributing X.XX)."` — the two factors named are whichever actually contributed most for *this* candidate (by `weighted_contribution`), not always the two with the highest static weight.

Example, for the actual demo scenario:

> "Subnetting is applied in Firewall Configuration. Its status is FADING
> (mastery 0.43, stability 0.37, last recalled 12 day(s) ago). It scored
> 0.66 recall priority, driven mainly by forgetting risk (contributing
> 0.23) and current relevance (contributing 0.19)."

## Endpoint

```
GET /session/{session_id}/explain/{concept_id}
```

Looks up the most recent `RecallEvent` for that session and concept. If
none exists (the concept was never surfaced by a prior `SCAN` in this
session), returns `404` — Why Now only explains decisions that were
actually made, it doesn't speculate about ones that weren't.

As a side effect (matching the existing precedent set by
`GET /learner/{id}/health/{concept_id}` in Phase 2), this endpoint
recomputes and persists a fresh `KnowledgeHealthSnapshot` and syncs the
learner's status — using the same repository functions Phase 2 already
established, not new ones.

## Persistence

A `WhyNowExplanationRecord` row is saved (the table scaffolded in Phase 1,
unused until now), linking back to the `RecallEvent` and
`KnowledgeHealthSnapshot` it was built from, so a past explanation can be
inspected later without rebuilding it.

## Inherited limitations

Why Now makes no new claims beyond what it's assembling. Everything said
in `docs/knowledge_health_model.md` and `docs/recall_engine.md` about
heuristic status, modeled (not measured) forgetting risk, and fixed
thresholds applies unchanged here — the narrative is honest about the
numbers it's given, but doesn't upgrade their epistemic status by putting
them in a sentence.
