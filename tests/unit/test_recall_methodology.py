from app.core.enums import RecallReasonCode
from app.services.recall_engine import (
    MODEL_LIMITATIONS,
    WEIGHT_CURRENT_RELEVANCE,
    WEIGHT_DEPENDENCY_IMPORTANCE,
    WEIGHT_FORGETTING_RISK,
    WEIGHT_MASTERY_GAP,
    get_methodology,
)


def test_weights_sum_to_one():
    total = (
        WEIGHT_FORGETTING_RISK
        + WEIGHT_CURRENT_RELEVANCE
        + WEIGHT_DEPENDENCY_IMPORTANCE
        + WEIGHT_MASTERY_GAP
    )
    assert round(total, 6) == 1.0


def test_methodology_payload_is_well_formed():
    methodology = get_methodology()
    assert methodology.model_type == "heuristic_decision_signal"
    assert len(methodology.factors) == 4
    assert round(sum(f.weight for f in methodology.factors), 6) == 1.0
    assert methodology.threshold > 0
    assert methodology.max_relevance_hops > 0
    assert len(methodology.limitations) == len(MODEL_LIMITATIONS)


def test_methodology_reason_codes_cover_full_enum():
    methodology = get_methodology()
    assert set(methodology.reason_codes.keys()) == {code.value for code in RecallReasonCode}


def test_methodology_explicitly_references_knowledge_health_reuse():
    methodology = get_methodology()
    forgetting_factor = next(f for f in methodology.factors if f.name == "forgetting_risk")
    assert "compute_forgetting_risk" in forgetting_factor.description
    assert "not computed independently" in forgetting_factor.description.lower()
