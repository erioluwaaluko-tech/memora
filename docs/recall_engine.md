# Recall Engine (SCAN)

## What this is

The Recall Engine implements the `SCAN` stage of the Memora Learning Loop:
given a learner and their current topic, decide which previously-learned
concepts (if any) should be surfaced for review right now, and produce a
fully inspectable justification for that decision.

**This is a heuristic decision signal, not a scientific measurement of
forgetting or urgency.** It reuses Knowledge Health's forgetting-risk
heuristic (see `docs/knowledge_health_model.md`) and inherits its
limitations, combined with graph topology and tracked learner state through
a fixed, explainable formula. The live, machine-readable version of this
document is served at `GET /recall-model`.

**Question/challenge generation is explicitly out of scope here.** SCAN
decides *what* to review; it does not decide *how* to ask about it. That's
Phase 5 (Context Generator).

## Two-step process: filter, then score

1. **Graph relevance filter.** Before any scoring happens, every concept in
   the graph is checked for a path *into* the current topic (i.e. concepts
   that are, directly or transitively, a prerequisite of / applied in /
   depended on by / part of / related to the topic), within
   `MAX_RELEVANCE_HOPS` (3) edges. Concepts with no such path are excluded
   outright (`NOT_GRAPH_RELEVANT`) — the Recall Priority formula is never
   even evaluated for them. An importance-weighted score computed for an
   unrelated concept would be meaningless noise, not a low-confidence
   signal, so it's excluded before scoring rather than scored low.

2. **Recall history filter.** A concept that has never been recalled
   (`recall_count == 0` or no `last_recall_at`) is also excluded before
   scoring (`NO_RECALL_HISTORY`) — Memora's Learning Loop is about
   reinforcing *previously learned* knowledge; a concept the learner has
   never actually recalled isn't a candidate for recall, it's new material.

3. Only concepts that pass both filters are scored.

## The formula

For each surviving candidate, Recall Priority is a **weighted sum** of four
0–1 terms:

| Factor | Weight | What it is |
|---|---|---|
| `forgetting_risk` | 35% | **Identical call** to `app.services.decay.compute_forgetting_risk(days_since_last_recall, stability)` — the same function and inputs Knowledge Health uses. Not computed independently; see "Shared signal contract" below. |
| `current_relevance` | 25% | The combined edge weight along the shortest graph path to the current topic, discounted 30% per additional hop beyond the first (`HOP_DECAY = 0.7`). |
| `dependency_importance` | 25% | The concept's own `importance` value, scaled by the same path weight product (deliberately *not* hop-decayed a second time — see code comment in `_score_candidate` for the rationale). |
| `mastery_gap` | 15% | `1 - mastery`, read from the exact same `LearnerConceptState` row Knowledge Health reads. |

```
recall_priority = 0.35 × forgetting_risk
                + 0.25 × current_relevance
                + 0.25 × dependency_importance
                + 0.15 × mastery_gap
```

A weighted sum was chosen over the originally-proposed multiplicative
formula for the same reason as Knowledge Health: multiplying several 0–1
terms crushes the result toward zero whenever any single factor is low,
which would misrepresent "relevant but not yet at risk" as "irrelevant."

A concept is **surfaced** if its score is at or above `RECALL_THRESHOLD`
(0.55), up to `top_n` candidates (default 1) per SCAN call.

## Reason codes

Every concept in the graph ends up tagged with exactly one of these —
nothing is silently dropped from the response:

| Code | Meaning |
|---|---|
| `SURFACED` | Scored at or above threshold and selected. |
| `BELOW_THRESHOLD` | Scored, but below threshold — still fully visible with its complete factor breakdown. |
| `IS_CURRENT_TOPIC` | This is the concept currently being studied, not a candidate for recall. |
| `NOT_GRAPH_RELEVANT` | No path to the current topic within `MAX_RELEVANCE_HOPS`. |
| `NO_RECALL_HISTORY` | Never recalled — not "previously learned" in the sense the Loop cares about. |

This same mapping is served verbatim via `GET /recall-model`
(`reason_codes` field).

## Shared signal contract with Knowledge Health

`compute_forgetting_risk()` in `app/services/decay.py` is the single source
of truth for "at risk of being forgotten" across the whole system. The
Recall Engine calls it directly with the same two inputs
(`days_since_last_recall`, `stability`) that Knowledge Health uses — it does
not derive its own notion of risk. This is enforced by convention and
documented at the top of `decay.py`; `get_methodology()`'s description of
the `forgetting_risk` factor explicitly states "not computed
independently" so this is visible in the live API, not just in source
comments.

## Explicit limitations

- Recall Priority is a heuristic decision signal for what to surface next,
  not a scientific measurement of forgetting or urgency.
- The forgetting-risk component inherits all of Knowledge Health's
  limitations (see `docs/knowledge_health_model.md`).
- Graph relevance depends entirely on the relation types and edge weights
  authored into the seed data; the engine has no independent way to judge
  conceptual relevance beyond what the graph encodes.
- The per-hop decay constant and hop limit are chosen for demo calibration,
  not derived empirically.
- The surfacing threshold is a fixed cutoff; it is not adaptive per learner
  or per domain.
- When multiple graph paths of the same shortest length connect a concept
  to the topic, only the first one found by breadth-first search is used
  for scoring — the highest-weight path is not specifically sought out.

## Domain-blindness

Nothing in `knowledge_graph.py` or `recall_engine.py` reads a concept's
name, definition, or metadata. Scoring uses only: graph topology (node ids,
edge types, edge weights), tracked learner state, and `concept.importance`.
`tests/unit/test_knowledge_graph.py` proves the traversal logic against a
graph with entirely synthetic node ids (`widget_alpha`, `widget_beta`...),
and `tests/unit/test_recall_engine.py` reproduces the cell-biology
portability scenario through the identical `scan_topic()` function used for
the networking demo.

## What's persisted

A `RecallEvent` row (`loop_status = SCANNED`) is created only for concepts
that were actually **surfaced** — a candidate that was merely
scored-but-not-surfaced, or excluded outright, isn't a Loop iteration, it's
an internal SCAN detail (fully visible in the API response, just not
persisted as its own tracked event). The event's `reasoning` column stores
the complete `RecallCandidate` JSON (all four factors, their descriptions,
the graph path) so Phase 4 (Why Now) can build a `WhyNowExplanation`
directly from this row with no recomputation.
