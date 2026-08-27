"""
Unit tests for the generic seed loader.

The key property under test isn't just "does loading work" — it's that the
IDENTICAL code path correctly loads two structurally similar but
semantically unrelated domains (networking vs. cell biology), which is the
concrete evidence for the domain-generality architectural constraint.
"""
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.enums import KnowledgeStatus
from app.db.repositories.concept_repo import list_concepts, list_relationships
from app.db.repositories.learner_repo import get_learner_state
from app.db.repositories.seed_repo import load_seed_graph
from app.schemas.seed import SeedGraph

SEED_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "seeds"


def _load(name: str) -> SeedGraph:
    return SeedGraph.model_validate(json.loads((SEED_DIR / f"{name}.json").read_text()))


def test_networking_seed_loads_correct_counts(db_session):
    seed = _load("networking")
    summary = load_seed_graph(db_session, seed)

    assert summary["concept_count"] == 4
    assert summary["relationship_count"] == 4
    assert summary["learner_id"] == "demo_learner"
    assert summary["current_topic"] == "firewall_configuration"

    assert len(list_concepts(db_session)) == 4
    assert len(list_relationships(db_session)) == 4


def test_networking_seed_applies_fading_override(db_session):
    seed = _load("networking")
    load_seed_graph(db_session, seed)

    state = get_learner_state(db_session, "demo_learner", "subnetting")
    assert state is not None
    assert state.status == KnowledgeStatus.FADING.value
    assert state.mastery == pytest.approx(0.43)
    assert state.stability == pytest.approx(0.37)
    assert state.last_recall_at is not None


def test_networking_seed_default_state_for_unoverridden_concept(db_session):
    seed = _load("networking")
    load_seed_graph(db_session, seed)

    # firewall_configuration has no override in the seed file, and has never
    # been recalled (recall_count=0) -> Knowledge Health correctly reports
    # UNKNOWN rather than any point on the health scale.
    state = get_learner_state(db_session, "demo_learner", "firewall_configuration")
    assert state is not None
    assert state.status == KnowledgeStatus.UNKNOWN.value
    assert state.mastery == pytest.approx(0.5)


def test_networking_seed_computed_status_supersedes_seed_label(db_session):
    """
    ip_addressing's seed override labels it "STABLE" as an advisory hint,
    but with mastery=0.8, stability=0.75, and only 3 days since recall, the
    actual Knowledge Health computation lands on STRONG. The computed status
    is authoritative — the seed label is just documentation for whoever
    wrote the JSON, not something the system trusts blindly.
    """
    seed = _load("networking")
    load_seed_graph(db_session, seed)

    state = get_learner_state(db_session, "demo_learner", "ip_addressing")
    assert state is not None
    assert state.status == KnowledgeStatus.STRONG.value


def test_biology_portability_seed_loads_through_identical_code_path(db_session):
    """
    This is the portability check: an unrelated domain, loaded through the
    exact same load_seed_graph() function with no branching, must succeed
    and produce correct counts and overrides.
    """
    seed = _load("biology_portability")
    summary = load_seed_graph(db_session, seed)

    assert summary["domain_label"] == "Portability Test: Cell Biology"
    assert summary["concept_count"] == 3
    assert summary["relationship_count"] == 2
    assert summary["learner_id"] == "portability_test_learner"

    state = get_learner_state(db_session, "portability_test_learner", "osmosis")
    assert state is not None
    assert state.status == KnowledgeStatus.FADING.value
    assert state.mastery == pytest.approx(0.4)


def test_seed_graph_rejects_relationship_with_unknown_concept():
    bad_payload = {
        "domain_label": "Broken Seed",
        "concepts": [
            {"id": "a", "name": "A", "definition": "...", "importance": 0.5, "difficulty": 0.5}
        ],
        "relationships": [
            {"source": "a", "target": "does_not_exist", "type": "RELATED_TO", "weight": 0.5}
        ],
        "initial_learner_state": {"learner_id": "l1", "current_topic": "a"},
    }
    with pytest.raises(ValidationError, match="unknown target concept id"):
        SeedGraph.model_validate(bad_payload)


def test_seed_graph_rejects_unknown_current_topic():
    bad_payload = {
        "domain_label": "Broken Seed",
        "concepts": [
            {"id": "a", "name": "A", "definition": "...", "importance": 0.5, "difficulty": 0.5}
        ],
        "relationships": [],
        "initial_learner_state": {"learner_id": "l1", "current_topic": "not_a_real_concept"},
    }
    with pytest.raises(ValidationError, match="unknown concept id"):
        SeedGraph.model_validate(bad_payload)


def test_seed_graph_rejects_duplicate_concept_ids():
    bad_payload = {
        "domain_label": "Broken Seed",
        "concepts": [
            {"id": "a", "name": "A", "definition": "...", "importance": 0.5, "difficulty": 0.5},
            {"id": "a", "name": "A again", "definition": "...", "importance": 0.5, "difficulty": 0.5},
        ],
        "relationships": [],
        "initial_learner_state": {"learner_id": "l1", "current_topic": "a"},
    }
    with pytest.raises(ValidationError, match="Duplicate concept ids"):
        SeedGraph.model_validate(bad_payload)


def test_second_load_resets_previous_data(db_session):
    """Loading a second seed should not leave the first seed's concepts behind."""
    load_seed_graph(db_session, _load("networking"))
    load_seed_graph(db_session, _load("biology_portability"))

    concepts = {c.id for c in list_concepts(db_session)}
    assert "ip_addressing" not in concepts
    assert "cell_membrane" in concepts
