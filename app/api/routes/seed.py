"""
Setup-phase routes.

This is the ENTIRE Setup surface for the MVP: loading a hand-authored,
schema-validated seed graph. There is no content-upload or AI-extraction
pipeline wired in yet (see architecture doc, Phase 10 — explicitly optional
and does not gate the Learning Loop).
"""
import json

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.config import settings
from app.core.logging import get_logger
from app.db.repositories.concept_repo import list_concepts, list_relationships
from app.db.repositories.seed_repo import load_seed_graph
from app.schemas.seed import SeedGraph

logger = get_logger(__name__)

router = APIRouter(prefix="/seed", tags=["setup"])


@router.post("/demo-graph")
def load_demo_graph(
    seed_name: str = "networking",
    payload: SeedGraph | None = Body(
        default=None,
        description="A full SeedGraph payload. If omitted, `seed_name` is used to "
        "load a file from data/seeds/ instead.",
    ),
    db: Session = Depends(get_db),
) -> dict:
    """
    Load a seed graph, either from a named file in data/seeds/ or from a
    raw SeedGraph payload in the request body.

    This single endpoint is domain-blind by construction: it has no
    knowledge of what's inside 'networking.json' vs 'biology_portability.json'
    beyond the schema every seed file must satisfy.
    """
    if payload is not None:
        seed = payload
    else:
        seed_path = settings.seed_dir / f"{seed_name}.json"
        if not seed_path.exists():
            available = sorted(p.stem for p in settings.seed_dir.glob("*.json"))
            raise HTTPException(
                status_code=404,
                detail=f"No seed file named '{seed_name}'. Available: {available}",
            )
        try:
            raw = json.loads(seed_path.read_text())
            seed = SeedGraph.model_validate(raw)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Invalid seed file: {exc}") from exc

    summary = load_seed_graph(db, seed)
    return summary


@router.get("/status")
def seed_status(db: Session = Depends(get_db)) -> dict:
    """Quick sanity check on what's currently loaded — useful before a demo run."""
    concepts = list_concepts(db)
    relationships = list_relationships(db)
    return {
        "concept_count": len(concepts),
        "relationship_count": len(relationships),
        "concepts": [c.id for c in concepts],
    }
