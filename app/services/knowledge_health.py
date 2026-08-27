"""
Knowledge Health service — Phase 2.

WHAT THIS IS: a heuristic learner-state model. It combines a few signals
Memora already tracks (mastery, a self-referential "stability" estimate,
time since last recall, recent answer accuracy) through a fixed, explainable
weighted formula to produce a status label (STRONG/STABLE/FADING/WEAK, or
LEARNING/UNKNOWN). Every input to the formula is returned as a named
HealthFactor so the result is fully inspectable.

WHAT THIS IS NOT: an objective or scientifically validated measurement of
memory, retention, or cognitive state. "Retention" here is a modeled
assumption (see app.services.decay), not a measured quantity — Memora has
no way to observe what a learner actually remembers, only what they've
answered and when. Status thresholds are fixed cutoffs chosen for
interpretability, not empirically derived boundaries. See
docs/knowledge_health_model.md for the full writeup, including limitations,
and get_methodology() below for the machine-readable equivalent.

This function is a pure computation: state + concept in, KnowledgeHealthReport
out. It does not touch the database — persistence (snapshots, syncing the
status back onto LearnerConceptState) is handled one layer up, in the
repository/route, so this function stays trivially unit-testable and reusable
by the Recall Engine (Phase 3) without a DB session in hand.

SHARED SIGNAL CONTRACT: the forgetting-risk calculation used below lives in
app.services.decay and is the single source of truth for "at risk of being
forgotten" across the whole system. The Recall Engine (Phase 3) must import
and reuse compute_forgetting_risk() directly rather than deriving its own
notion of risk — see the contract comment at the top of decay.py.
"""
from datetime import datetime

from app.core.enums import KnowledgeStatus
from app.models.concept import Concept
from app.models.learner_state import LearnerConceptState
from app.schemas.knowledge_health import (
    HealthFactor,
    HealthMethodology,
    KnowledgeHealthReport,
    MethodologyFactor,
)
from app.services.decay import BASE_RETENTION_WINDOW_DAYS, compute_forgetting_risk

# Weighted-sum weights (not multiplicative — see the Recall Priority design
# rationale: multiplying several 0-1 terms crushes the score toward zero
# whenever any single factor is low, which misrepresents "somewhat healthy
# but a bit rusty" as "unhealthy overall"). Weights sum to 1.0.
WEIGHT_MASTERY = 0.40
WEIGHT_RETENTION = 0.35
WEIGHT_ACCURACY = 0.25

# Thresholds on the combined 0-1 health score. Chosen for interpretability
# (roughly even quartile-ish bands), not derived from any empirical study.
STRONG_THRESHOLD = 0.80
STABLE_THRESHOLD = 0.60
FADING_THRESHOLD = 0.40
# below FADING_THRESHOLD -> WEAK

# A concept counts as "still being learned" (a temporal carve-out, not a
# point on the decay scale) when it was recalled recently AND mastery
# hasn't yet crossed the halfway point. This keeps a concept a learner just
# started on from being mislabeled STABLE/FADING before it has had a chance
# to consolidate.
LEARNING_FORGETTING_RISK_CEILING = 0.30
LEARNING_MASTERY_CEILING = 0.50

# Explicit, enumerated limitations of this model. Surfaced via
# GET /health-model (see get_methodology()) so the caveat lives in the API,
# not just in source comments a frontend consumer would never see.
MODEL_LIMITATIONS = [
    "This is a heuristic learner-state model built for a hackathon MVP, "
    "not a scientifically validated model of human memory or forgetting.",
    "The 'retention' factor is a modeled estimate derived from elapsed "
    "time and a tracked stability parameter, not a measured cognitive or "
    "neurological quantity.",
    "Forgetting is assumed to decay roughly linearly with time, scaled by "
    "stability. Real forgetting is non-linear and varies by individual, "
    "concept, and context.",
    "Status thresholds (STRONG/STABLE/FADING/WEAK) are fixed cutoffs "
    "chosen for interpretability, not empirically derived boundaries.",
    "With very few recall events, mastery/stability/error_rate estimates "
    "are based on sparse data and should be treated as low-confidence.",
    "The same formula and weights are applied uniformly across all "
    "domains and concepts by design (see the domain-generality "
    "constraint) — it does not adapt per-learner beyond the inputs "
    "already tracked in LearnerConceptState.",
]


def compute_health(
    state: LearnerConceptState,
    concept: Concept,
    *,
    now: datetime | None = None,
) -> KnowledgeHealthReport:
    now = now or datetime.utcnow()

    if state.recall_count == 0 or state.last_recall_at is None:
        return KnowledgeHealthReport(
            concept_id=concept.id,
            status=KnowledgeStatus.UNKNOWN,
            mastery=state.mastery,
            stability=state.stability,
            days_since_last_recall=-1,
            contributing_factors=[
                HealthFactor(
                    name="no_recall_history",
                    value=0.0,
                    contribution=0.0,
                    description="This concept has not been recalled yet, so health cannot be assessed.",
                )
            ],
            computed_at=now,
        )

    days_since_last_recall = max((now - state.last_recall_at).days, 0)
    forgetting_risk = compute_forgetting_risk(days_since_last_recall, state.stability)
    retention = 1.0 - forgetting_risk
    accuracy = 1.0 - state.error_rate

    mastery_contribution = WEIGHT_MASTERY * state.mastery
    retention_contribution = WEIGHT_RETENTION * retention
    accuracy_contribution = WEIGHT_ACCURACY * accuracy

    health_score = mastery_contribution + retention_contribution + accuracy_contribution

    factors = [
        HealthFactor(
            name="mastery",
            value=round(state.mastery, 4),
            contribution=round(mastery_contribution, 4),
            description=f"Current mastery estimate is {state.mastery:.2f} (weight {WEIGHT_MASTERY:.0%}).",
        ),
        HealthFactor(
            name="retention",
            value=round(retention, 4),
            contribution=round(retention_contribution, 4),
            description=(
                f"Modeled assumption, not a measured value: given {days_since_last_recall} "
                f"day(s) since last recall and a tracked stability of {state.stability:.2f}, "
                f"this heuristic estimates a retention proxy of {retention:.2f} "
                f"(weight {WEIGHT_RETENTION:.0%})."
            ),
        ),
        HealthFactor(
            name="accuracy",
            value=round(accuracy, 4),
            contribution=round(accuracy_contribution, 4),
            description=f"Recent answer accuracy is {accuracy:.2f} (weight {WEIGHT_ACCURACY:.0%}).",
        ),
    ]

    if forgetting_risk < LEARNING_FORGETTING_RISK_CEILING and state.mastery < LEARNING_MASTERY_CEILING:
        status = KnowledgeStatus.LEARNING
    elif health_score >= STRONG_THRESHOLD:
        status = KnowledgeStatus.STRONG
    elif health_score >= STABLE_THRESHOLD:
        status = KnowledgeStatus.STABLE
    elif health_score >= FADING_THRESHOLD:
        status = KnowledgeStatus.FADING
    else:
        status = KnowledgeStatus.WEAK

    return KnowledgeHealthReport(
        concept_id=concept.id,
        status=status,
        mastery=state.mastery,
        stability=state.stability,
        days_since_last_recall=days_since_last_recall,
        contributing_factors=factors,
        computed_at=now,
    )


def get_methodology() -> HealthMethodology:
    """
    Machine-readable description of this model: its factors, weights,
    status thresholds, decay window, and explicit limitations. Backs
    GET /health-model. Built directly from this module's own constants so
    the documentation cannot silently drift out of sync with the formula.
    """
    return HealthMethodology(
        summary=(
            "Knowledge Health is a heuristic learner-state model, not an objective "
            "measurement of memory or retention. It combines mastery, a modeled "
            "retention estimate, and recent answer accuracy into a weighted score, "
            "then maps that score onto a status label."
        ),
        factors=[
            MethodologyFactor(
                name="mastery",
                weight=WEIGHT_MASTERY,
                description="The learner's tracked mastery estimate for this concept (0-1).",
            ),
            MethodologyFactor(
                name="retention",
                weight=WEIGHT_RETENTION,
                description=(
                    "A modeled retention proxy (1 - forgetting_risk), where forgetting_risk "
                    "scales roughly linearly with days since last recall divided by a "
                    "stability parameter. Not a measured cognitive quantity — see "
                    "app.services.decay."
                ),
            ),
            MethodologyFactor(
                name="accuracy",
                weight=WEIGHT_ACCURACY,
                description="1 - error_rate, based on the learner's recent tracked answer outcomes.",
            ),
        ],
        status_thresholds={
            "STRONG": STRONG_THRESHOLD,
            "STABLE": STABLE_THRESHOLD,
            "FADING": FADING_THRESHOLD,
            "WEAK": 0.0,
        },
        decay_window_days=BASE_RETENTION_WINDOW_DAYS,
        limitations=MODEL_LIMITATIONS,
    )
