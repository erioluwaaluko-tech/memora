"""
Static model-description route.

Not learner-specific, not concept-specific — this is Memora's own honesty
mechanism: any consumer of the Knowledge Health API (frontend, judges
inspecting the API directly, a future developer) can hit this endpoint and
get the actual factors, weights, thresholds, and explicit limitations of
the heuristic, rather than having to trust a label like "FADING" at face
value or dig through source comments.
"""
from fastapi import APIRouter

from app.schemas.knowledge_health import HealthMethodology
from app.services.knowledge_health import get_methodology

router = APIRouter(prefix="/health-model", tags=["meta"])


@router.get("", response_model=HealthMethodology)
def health_model_methodology() -> HealthMethodology:
    """The Knowledge Health model's factors, weights, thresholds, and limitations."""
    return get_methodology()
