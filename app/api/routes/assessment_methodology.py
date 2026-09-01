"""
Static model-description route for the Assessment Engine -- mirrors
app/api/routes/health_methodology.py and recall_methodology.py.
"""
from fastapi import APIRouter

from app.schemas.assessment import AssessmentMethodology
from app.services.assessment_engine import get_methodology

router = APIRouter(prefix="/assessment-model", tags=["meta"])


@router.get("", response_model=AssessmentMethodology)
def assessment_model_methodology() -> AssessmentMethodology:
    return get_methodology()
