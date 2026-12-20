from fastapi import APIRouter, Depends

from app.models.clinical import ClinicalHistory
from app.services.clinical_history_validation_service import validate_clinical_history
from app.services.demo_auth_service import get_current_identity

router = APIRouter(
    prefix="/api/v1/clinical",
    tags=["Clinical History"],
)


@router.post("/validate")
def validate_clinical_history_endpoint(
    history: ClinicalHistory,
    identity: dict = Depends(get_current_identity),
):
    """Run consistency checks on a structured history (sign-in required).

    The response lists the checks performed; it is not a clinical assessment.
    """
    return validate_clinical_history(history)
