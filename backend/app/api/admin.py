"""Administrative Portal API. Every route requires the *admin* role (checked server-side).

No route here returns clinical content: statistics are counts, account listings are
metadata, audit details are whitelisted. See ``docs/PORTAL_PERMISSIONS.md``.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.services import admin_service
from app.services.admin_service import AdminError
from app.services.demo_auth_service import get_current_identity, require_role

router = APIRouter(prefix="/api/v1/admin", tags=["Administrative Portal"])


class RegisterDoctorBody(BaseModel):
    doctor_id: str = Field(min_length=3, max_length=30)
    name: str = Field(min_length=2, max_length=120)
    specialty: str | None = Field(default=None, max_length=80)


class AccountStatusBody(BaseModel):
    active: bool


class HandleRequestBody(BaseModel):
    decision: str
    note: str | None = Field(default=None, max_length=500)


class AccountRequestBody(BaseModel):
    request_type: str
    note: str | None = Field(default=None, max_length=500)


@router.get("/dashboard")
def admin_dashboard(identity: dict = Depends(get_current_identity)):
    require_role(identity, "admin")
    return {"admin_id": identity["subject"], "stats": admin_service.dashboard_stats(),
            "privacy_notice": "Administrators manage the system, not patient treatment. Clinical content is never shown here."}


@router.get("/accounts/patients")
def admin_patients(identity: dict = Depends(get_current_identity)):
    require_role(identity, "admin")
    return {"patients": admin_service.list_patient_accounts()}


@router.get("/accounts/doctors")
def admin_doctors(identity: dict = Depends(get_current_identity)):
    require_role(identity, "admin")
    return {"doctors": admin_service.list_doctor_accounts()}


@router.post("/accounts/doctors")
def admin_register_doctor(body: RegisterDoctorBody, identity: dict = Depends(get_current_identity)):
    admin = require_role(identity, "admin")
    try:
        return admin_service.register_doctor(admin["subject"], body.doctor_id, body.name, body.specialty)
    except AdminError as error:
        raise HTTPException(status_code=409 if "exists" in str(error) else 400, detail=str(error)) from error


@router.patch("/accounts/{role}/{account_id}/status")
def admin_set_account_status(role: str, account_id: str, body: AccountStatusBody, identity: dict = Depends(get_current_identity)):
    admin = require_role(identity, "admin")
    try:
        return admin_service.set_account_active(admin["subject"], role, account_id, body.active)
    except AdminError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/requests")
def admin_requests(status: str | None = Query(default=None), identity: dict = Depends(get_current_identity)):
    require_role(identity, "admin")
    return {"requests": admin_service.list_admin_requests(status)}


@router.patch("/requests/{request_id}")
def admin_handle_request(request_id: str, body: HandleRequestBody, identity: dict = Depends(get_current_identity)):
    admin = require_role(identity, "admin")
    try:
        return admin_service.handle_admin_request(admin["subject"], request_id, body.decision.strip().lower(), body.note)
    except AdminError as error:
        raise HTTPException(status_code=409 if "already" in str(error) else 400, detail=str(error)) from error
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/audit-events")
def admin_audit_events(category: str | None = Query(default=None), limit: int = Query(default=100, ge=1, le=300),
                       identity: dict = Depends(get_current_identity)):
    require_role(identity, "admin")
    try:
        return {"events": admin_service.list_audit_events(category, limit),
                "categories": sorted(admin_service.ALLOWED_AUDIT_CATEGORIES)}
    except AdminError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


# Patients and doctors can file an account-related request for an administrator.
account_requests_router = APIRouter(prefix="/api/v1/account-requests", tags=["Account requests"])


@account_requests_router.post("")
def file_account_request(body: AccountRequestBody, identity: dict = Depends(get_current_identity)):
    if identity.get("role") not in {"patient", "doctor"}:
        raise HTTPException(status_code=403, detail="Only patient or doctor accounts can file account requests.")
    try:
        return admin_service.create_admin_request(identity["role"], identity["subject"], body.request_type, body.note)
    except AdminError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
