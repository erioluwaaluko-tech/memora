"""
Shared forgetting-risk calculation.

ARCHITECTURAL CONTRACT — read before touching this file or building the
Recall Engine (Phase 3):

    This is the ONLY place in the codebase that computes forgetting risk.
    Knowledge Health (app.services.knowledge_health) calls this function.
    The Recall Engine's "forgetting risk" term in the Recall Priority
    formula MUST call this same function with the same inputs — it must
    NOT reimplement its own decay math, its own time-since-recall logic,
    or its own notion of "at risk."

    The reason this matters: Knowledge Health and the Recall Engine ask
    related but distinct questions ("how healthy is this concept?" vs.
    "should this concept be surfaced right now?"), and it would be easy —
    while writing the Recall Engine independently — to accidentally invent
    a second, slightly different formula for "at risk." If that happens,
    the two components can disagree about a concept's forgetting risk with
    no single explanation for why, which breaks both the "Why Now?"
    explainability story and the more basic property that Memora has one
    coherent model of the learner, not two competing ones.

    If the Recall Engine ever seems to need a different decay behavior,
    that is a signal to change this function (and re-verify Knowledge
    Health's tests still make sense), not to add a parallel one.

This is a hackathon heuristic, not a validated forgetting-curve model (see
docs/knowledge_health_model.md for the full writeup and limitations).
Retention is assumed to decay roughly linearly with time, scaled by a
per-concept `stability` value, capped to [0, 1].
"""

# Days for a fully-stable concept (stability = 1.0) to reach maximum
# modeled forgetting risk. One global constant — not a per-domain or
# per-concept lookup table. If a domain genuinely needs faster/slower
# decay, that should be expressed through the concept's `difficulty` and
# how it modulates mastery/stability updates (learner_state.py, Phase 8),
# not by branching this constant.
BASE_RETENTION_WINDOW_DAYS = 50.0

# Floor so a concept with near-zero stability doesn't produce an
# extreme/undefined decay rate.
_MIN_EFFECTIVE_STABILITY = 0.05


def compute_forgetting_risk(days_since_last_recall: int, stability: float) -> float:
    """
    Returns a 0-1 MODELED forgetting-risk score — a heuristic estimate
    derived from elapsed time and a tracked stability parameter, not a
    measured psychological or neurological quantity. Higher means the
    heuristic judges this concept more likely to have decayed.

    `days_since_last_recall` should be >= 0.
    """
    effective_stability = max(stability, _MIN_EFFECTIVE_STABILITY)
    risk = days_since_last_recall / (effective_stability * BASE_RETENTION_WINDOW_DAYS)
    return min(max(risk, 0.0), 1.0)
