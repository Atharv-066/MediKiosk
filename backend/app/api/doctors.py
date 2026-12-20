from fastapi import APIRouter, Depends

from app.services.demo_auth_service import get_current_identity
from app.services.doctor_registry import list_active_doctors

router = APIRouter(prefix="/api/v1/doctors", tags=["Doctors"])


@router.get("")
def get_doctors(identity: dict = Depends(get_current_identity)):
    """Active doctors that can receive an OPD submission."""
    return {"doctors": list_active_doctors()}
