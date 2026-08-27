# Knowledge Health Model

## What this is

Knowledge Health is Memora's heuristic for estimating whether a learner's
grasp of a concept is `STRONG`, `STABLE`, `FADING`, or `WEAK` (with
`LEARNING` and `UNKNOWN` as additional states for concepts still being
acquired or never yet recalled).

**It is a heuristic learner-state model, not an objective or scientifically
validated measurement of memory or retention.** Memora has no way to observe
what a learner actually remembers — only what they've answered, when, and
how confidently the system's own tracked statistics say they've answered it
before. Every number that goes into a status is a modeled assumption built
from those tracked behaviors, not a measured cognitive or neurological
quantity. Treat every status and score in this system as *"Memora's current
best guess, for the purpose of deciding what to review next,"* not as a
statement of scientific fact about the learner's brain.

The live, machine-readable version of this document is served at
`GET /health-model`, built directly from the same constants documented
below (see `app/services/knowledge_health.py`), so the two cannot drift out
of sync.

## The formula

For a concept with at least one prior recall, Knowledge Health computes a
single 0–1 score as a **weighted sum** of three factors:

| Factor | Weight | What it is |
|---|---|---|
| `mastery` | 40% | The learner's tracked mastery estimate for this concept (0–1), updated by the learner-state update rule (Phase 8). |
| `retention` | 35% | `1 - forgetting_risk`, where `forgetting_risk` is a **modeled estimate** — not a measurement — derived from days since last recall divided by a tracked `stability` parameter (see "The decay heuristic" below). |
| `accuracy` | 25% | `1 - error_rate`, based on the learner's actual recent tracked answer outcomes. This one *is* a direct behavioral statistic, not an inferred proxy — it's literally "fraction of recent answers marked correct." |

```
health_score = 0.40 × mastery + 0.35 × retention + 0.25 × accuracy
```

A weighted sum was chosen over a multiplicative formula deliberately: multiplying
several 0–1 terms crushes the result toward zero whenever any single factor
is low, which would misrepresent "somewhat healthy but a bit rusty" as
"unhealthy overall." Each factor is returned in the API response as a named
`HealthFactor` with its raw value and its signed contribution to the total,
so "why is this FADING and not WEAK?" always has a concrete, numeric answer.

## Status thresholds

| Status | Condition |
|---|---|
| `UNKNOWN` | `recall_count == 0` — no track record exists yet. |
| `LEARNING` | `forgetting_risk < 0.30` **and** `mastery < 0.50` — recently engaged, not yet consolidated, and not (yet) at risk of decay. A temporal carve-out so a concept the learner just started on isn't mislabeled as "fading." |
| `STRONG` | `health_score >= 0.80` |
| `STABLE` | `0.60 <= health_score < 0.80` |
| `FADING` | `0.40 <= health_score < 0.60` |
| `WEAK` | `health_score < 0.40` |

These cutoffs were chosen for interpretability (roughly even bands), **not
derived from any empirical study of learning or memory.**

## The decay heuristic

`forgetting_risk` (used above, and shared with the Recall Engine — see
below) is computed in `app.services.decay.compute_forgetting_risk`:

```
forgetting_risk = min(1, days_since_last_recall / (stability × 50))
```

Forgetting is assumed to decay **roughly linearly** with time, scaled by a
single `stability` parameter per concept. Fifty days is the window in which
a fully-stable concept (`stability = 1.0`) reaches maximum modeled risk —
this is a chosen constant for demo calibration, not a validated half-life.

## Explicit limitations

- This is a heuristic learner-state model built for a hackathon MVP, **not
  a scientifically validated model of human memory or forgetting.**
- The `retention` factor is a modeled estimate derived from elapsed time and
  a tracked stability parameter, not a measured cognitive or neurological
  quantity.
- Forgetting is assumed to decay roughly linearly with time. Real forgetting
  is non-linear and varies by individual, concept, and context.
- Status thresholds are fixed cutoffs chosen for interpretability, not
  empirically derived boundaries.
- With very few recall events, mastery/stability/error_rate estimates are
  based on sparse data and should be treated as low-confidence.
- The same formula and weights are applied uniformly across all domains and
  concepts by design (see the domain-generality constraint) — it does not
  adapt per-learner beyond the inputs already tracked in
  `LearnerConceptState`.

This same list is served verbatim via `GET /health-model` (`limitations`
field) so it's visible to any API consumer, not just readers of source code.

## The shared-signal contract with the Recall Engine

`compute_forgetting_risk()` in `app/services/decay.py` is the **single
source of truth** for "at risk of being forgotten" across the entire
system. Knowledge Health calls it. The Recall Engine (Phase 3) — whose
Recall Priority formula includes a `forgetting_risk` term — **must import
and call this same function** rather than deriving its own notion of risk.

This isn't a style preference. If Knowledge Health and the Recall Engine
computed forgetting risk differently, they could disagree about the same
concept with no principled explanation for why — which would break both the
"Why Now?" explainability story (which explicitly cites the health
snapshot as part of its reasoning) and the more basic claim that Memora has
one coherent model of the learner, not two competing ones running in
parallel. See the contract comment at the top of `decay.py` for the
enforcement note.
