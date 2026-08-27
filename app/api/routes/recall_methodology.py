"""
Static model-description route for the Recall Engine — mirrors
app/api/routes/health_methodology.py. Not learner- or session-specific:
this is Memora's "show your work" surface for the recall-priority
heuristic, its graph-relevance rule, and every reason code it can emit.
"""
from fastapi import APIRouter

from app.schemas.recall import RecallMethodology
from app.services.recall_engine import get_methodology

router = APIRouter(prefix="/recall-model", tags=["meta"])


@router.get("", response_model=RecallMethodology)
def recall_model_methodology() -> RecallMethodology:
    return get_methodology()
