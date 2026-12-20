from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.demo_auth_service import get_current_identity, require_patient_owner, require_role
from app.services import profile_service
from app.services.history_access_service import (
    ACCESS_CATEGORIES,
    create_access_request,
    decide_access_request,
    get_latest_request,
    granted_categories,
    has_valid_access,
    withdraw_access,
    latest_valid_expiry,
    list_audit_events,
    list_doctor_requests,
    list_patient_requests,
    record_audit,
)
from app.services.patient_record_service import get_patient_record
from app.services.session_service import get_session

router = APIRouter(tags=["Patient-Controlled History Access"])


class AccessRequestBody(BaseModel):
    visit_id: str = Field(min_length=1, max_length=100)
    # The doctor must say why, and which categories are needed. Both are shown to the patient.
    reason: str = Field(min_length=3, max_length=1000)
    categories: list[str] = Field(min_length=1)


class AccessDecisionBody(BaseModel):
    decision: str


def _session_is_assigned_to_doctor(visit_id: str, doctor_id: str) -> dict[str, Any]:
    session = get_session(visit_id)
    if session is None:
        raise HTTPException(status_code=404, detail="OPD case not found.")
    if session.get("doctor_id") != doctor_id:
        raise HTTPException(status_code=403, detail="This OPD case is not assigned to your doctor account.")
    if session.get("status") not in {"waiting", "in_review", "reviewed"}:
        raise HTTPException(status_code=409, detail="Historical access can only be requested for a submitted OPD case.")
    return session


@router.post("/api/v1/access-requests")
def request_history_access(
    request: AccessRequestBody,
    identity: dict = Depends(get_current_identity),
):
    doctor = require_role(identity, "doctor")
    session = _session_is_assigned_to_doctor(request.visit_id, doctor["subject"])
    try:
        result = create_access_request(
            patient_id=session["patient_id"],
            doctor_id=doctor["subject"],
            visit_id=request.visit_id,
            reason=request.reason,
            categories=request.categories,
        )
    except ValueError as error:
        message = str(error)
        raise HTTPException(status_code=400 if "categor" in message.lower() else 404, detail=message) from error
    return result


@router.get("/api/v1/access-requests")
def get_my_doctor_access_requests(identity: dict = Depends(get_current_identity)):
    """The signed-in doctor's own historical-access requests and their current status."""
    doctor = require_role(identity, "doctor")
    return {"requests": list_doctor_requests(doctor["subject"])}


@router.get("/api/v1/patients/{patient_id}/access-requests")
def get_patient_access_requests(
    patient_id: str,
    identity: dict = Depends(get_current_identity),
):
    require_patient_owner(patient_id, identity)
    return {"requests": list_patient_requests(patient_id)}


@router.patch("/api/v1/patients/{patient_id}/access-requests/{request_id}")
def decide_patient_access_request(
    patient_id: str,
    request_id: str,
    request: AccessDecisionBody,
    identity: dict = Depends(get_current_identity),
):
    require_patient_owner(patient_id, identity)
    try:
        result = decide_access_request(patient_id, request_id, request.decision.strip().lower())
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    if result is None:
        raise HTTPException(status_code=404, detail="Access request not found.")
    return result


@router.post("/api/v1/patients/{patient_id}/access-requests/{request_id}/withdraw")
def withdraw_patient_access(
    patient_id: str,
    request_id: str,
    identity: dict = Depends(get_current_identity),
):
    """Patient withdraws previously approved access; the doctor loses access immediately."""
    require_patient_owner(patient_id, identity)
    try:
        result = withdraw_access(patient_id, request_id)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    if result is None:
        raise HTTPException(status_code=404, detail="Access request not found.")
    return result


@router.get("/api/v1/access-requests/{visit_id}/status")
def get_doctor_access_status(
    visit_id: str,
    identity: dict = Depends(get_current_identity),
):
    doctor = require_role(identity, "doctor")
    session = _session_is_assigned_to_doctor(visit_id, doctor["subject"])
    request = get_latest_request(session["patient_id"], doctor["subject"], visit_id)
    return {"request": request}


@router.get("/api/v1/patients/{patient_id}/history-summary")
def get_permitted_history_summary(
    patient_id: str,
    visit_id: str = Query(min_length=1),
    identity: dict = Depends(get_current_identity),
):
    doctor = require_role(identity, "doctor")
    session = _session_is_assigned_to_doctor(visit_id, doctor["subject"])
    if session.get("patient_id") != patient_id:
        raise HTTPException(status_code=403, detail="This case does not belong to the requested patient.")
    if not has_valid_access(patient_id, doctor["subject"], visit_id):
        record_audit("doctor", doctor["subject"], "history_access_denied", "patient_history", visit_id, patient_id)
        raise HTTPException(status_code=403, detail="The patient has not granted valid access to historical records.")
    record = get_patient_record(patient_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Patient record not found.")
    categories = granted_categories(patient_id, doctor["subject"], visit_id)
    record_audit("doctor", doctor["subject"], "history_access_granted", "patient_history", visit_id, patient_id,
                 {"categories": categories})
    history: dict[str, Any] = {
        "patient_id": patient_id,
        "granted_categories": categories,
        "access_expires_at": latest_valid_expiry(patient_id, doctor["subject"], visit_id),
    }
    # Only the categories the patient approved are included; everything else is absent, not empty.
    for key in ("medical_history", "surgery_history", "medications", "allergies"):
        if key in categories:
            history[key] = record.get(key, [])
    # Saved profile sections: each question carries its explicit state (yes/no/unknown/not_provided).
    if "family_history" in categories:
        history["family_history"] = profile_service.profile_section(patient_id, "family_history")
    if "personal_history" in categories:
        history["personal_history"] = profile_service.profile_section(patient_id, "personal_history")
    if "documents" in categories:
        history["documents"] = [
            {
                "document_id": d.get("document_id"), "file_name": d.get("file_name"), "document_type": d.get("document_type"),
                "uploaded_at": d.get("uploaded_at"), "ocr_status": d.get("ocr_status"),
                "ocr_text": d.get("patient_review_text") if d.get("patient_confirmed") else None,
                "patient_confirmed": bool(d.get("patient_confirmed")), "verified": bool(d.get("verified")),
                "workflow_status": d.get("workflow_status"), "clinical_validation": d.get("clinical_validation"),
            }
            for d in record.get("documents", [])
        ]
    if "previous_visits" in categories:
        history["previous_visits"] = [
            {"visit_id": v["visit_id"], "date": v["date"], "chief_complaint": v["chief_complaint"],
             "doctor_assessment": v["doctor_assessment"]}
            for v in record.get("visits", []) if v.get("visit_id") != visit_id
        ]
    return history


@router.get("/api/v1/patients/{patient_id}/audit-events")
def get_patient_audit_events(
    patient_id: str,
    limit: int = Query(default=100, ge=1, le=200),
    identity: dict = Depends(get_current_identity),
):
    """Who accessed or acted on this patient's record. Patient-owner only."""
    require_patient_owner(patient_id, identity)
    return {"events": list_audit_events(patient_id, limit)}
