"""Instant OPD portal API (patient side) and the doctor's case workspace.

Patient: preview the report -> explicit confirmation -> atomic submission.
Doctor: sees ONLY the snapshot the patient shared for the assigned consultation.
Historical records need a separate, patient-approved, time-limited access request.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.services import opd_service
from app.services.demo_auth_service import get_current_identity, require_role
from app.services.history_access_service import get_latest_request, granted_categories, record_audit
from app.services.opd_service import OpdError
from app.services.risk_flag_service import list_visit_flags, review_flag
from app.services.session_service import SessionStateError, get_session, update_review_status

router = APIRouter(prefix="/api/v1/opd", tags=["Instant OPD"])


class SelectionBody(BaseModel):
    doctor_id: str | None = Field(default=None, max_length=60)
    categories: list[str] | None = None
    document_ids: list[str] | None = None


class SubmitBody(BaseModel):
    doctor_id: str = Field(max_length=60)
    confirmed: bool = False
    categories: list[str] | None = None
    document_ids: list[str] | None = None


class AssessmentBody(BaseModel):
    clinical_observations: str | None = Field(default=None, max_length=5000)
    assessment: str | None = Field(default=None, max_length=5000)
    suspected_conditions: str | None = Field(default=None, max_length=5000)
    recommended_investigations: str | None = Field(default=None, max_length=5000)
    treatment_plan: str | None = Field(default=None, max_length=5000)
    prescribed_medication: str | None = Field(default=None, max_length=5000)
    follow_up_advice: str | None = Field(default=None, max_length=5000)


class FlagReviewBody(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


class StatusBody(BaseModel):
    status: str


# ------------------------------ patient ------------------------------

@router.post("/{session_id}/preview")
def preview_opd_report(session_id: str, body: SelectionBody, identity: dict = Depends(get_current_identity)):
    patient = require_role(identity, "patient")
    try:
        report = opd_service.preview_report(patient["subject"], session_id, body.doctor_id, body.categories, body.document_ids)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except OpdError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"report": report, "shared": False,
            "notice": "This is a preview. Nothing is sent to a doctor until you explicitly confirm submission."}


@router.post("/{session_id}/submit")
def submit_opd(session_id: str, body: SubmitBody, identity: dict = Depends(get_current_identity)):
    patient = require_role(identity, "patient")
    try:
        result = opd_service.submit_opd_visit(patient["subject"], session_id, body.doctor_id, body.categories,
                                              body.document_ids, body.confirmed)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except SessionStateError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except OpdError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"message": "Current OPD report submitted to the selected doctor.", **result}


@router.get("/visits")
def my_opd_visits(identity: dict = Depends(get_current_identity)):
    patient = require_role(identity, "patient")
    return {"visits": opd_service.list_visits_for_patient(patient["subject"])}


@router.get("/risk-alerts")
def my_risk_alerts(identity: dict = Depends(get_current_identity)):
    """Active risk flags raised on this patient's own OPD visits."""
    patient = require_role(identity, "patient")
    alerts = []
    for visit in opd_service.list_visits_for_patient(patient["subject"]):
        for flag in list_visit_flags(visit["visit_id"]):
            alerts.append({**flag, "visit_id": visit["visit_id"]})
    return {"alerts": alerts}


# ------------------------------ doctor ------------------------------

def _owned_visit(doctor: dict[str, Any], visit_id: str) -> dict[str, Any]:
    visit = opd_service.get_visit_for_doctor(doctor["subject"], visit_id)
    if visit is None:
        # Same answer whether the case does not exist or belongs to someone else.
        raise HTTPException(status_code=403, detail="This OPD case is not assigned to your doctor account.")
    return visit


@router.get("/doctor/cases")
def doctor_cases(identity: dict = Depends(get_current_identity)):
    doctor = require_role(identity, "doctor")
    cases = []
    for visit in opd_service.list_visits_for_doctor(doctor["subject"]):
        full = opd_service.get_visit_for_doctor(doctor["subject"], visit["visit_id"])
        report = full["report"]
        flags = list_visit_flags(visit["visit_id"])
        cases.append({
            "visit_id": visit["visit_id"], "patient_id": visit["patient_id"], "submitted_at": visit["submitted_at"],
            "status": visit["status"], "reviewed_at": visit["reviewed_at"],
            "patient": {k: report["patient"].get(k) for k in ("name", "age", "sex")},
            "main_complaint": report["main_complaint"]["text"],
            "flag_count": len(flags), "highest_flag": flags[0]["severity"] if flags else None,
            "unreviewed_flag_count": sum(1 for f in flags if not f["reviewed_by_doctor"]),
        })
    return {"count": len(cases), "cases": cases}


@router.get("/doctor/cases/{visit_id}")
def doctor_case(visit_id: str, identity: dict = Depends(get_current_identity)):
    """Current consultation only. No longitudinal history is loaded here."""
    doctor = require_role(identity, "doctor")
    visit = _owned_visit(doctor, visit_id)
    record_audit("doctor", doctor["subject"], "opd_case_opened", "opd_case", visit_id, visit["patient_id"])
    return {
        "visit_id": visit_id, "patient_id": visit["patient_id"], "status": visit["status"],
        "submitted_at": visit["submitted_at"], "report": visit["report"],
        "risk_flags": list_visit_flags(visit_id), "assessment": visit["assessment"],
        "historical_access": get_latest_request(visit["patient_id"], doctor["subject"], visit_id),
        "granted_categories": granted_categories(visit["patient_id"], doctor["subject"], visit_id),
    }


@router.post("/doctor/cases/{visit_id}/assessment")
def doctor_save_assessment(visit_id: str, body: AssessmentBody, identity: dict = Depends(get_current_identity)):
    doctor = require_role(identity, "doctor")
    visit = _owned_visit(doctor, visit_id)
    saved = opd_service.save_assessment(doctor["subject"], visit_id, body.model_dump())
    if saved is None:
        raise HTTPException(status_code=403, detail="This OPD case is not assigned to your doctor account.")
    record_audit("doctor", doctor["subject"], "assessment_saved", "opd_case", visit_id, visit["patient_id"])
    return {"message": "Doctor assessment saved to this consultation.", "assessment": saved}


@router.patch("/doctor/cases/{visit_id}/status")
def doctor_update_status(visit_id: str, body: StatusBody, identity: dict = Depends(get_current_identity)):
    doctor = require_role(identity, "doctor")
    _owned_visit(doctor, visit_id)
    try:
        update_review_status(visit_id, body.status)
    except SessionStateError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    opd_service.sync_visit_status(visit_id, doctor["subject"], body.status)
    return {"visit_id": visit_id, "status": body.status}


@router.patch("/doctor/cases/{visit_id}/flags/{flag_id}/review")
def doctor_review_flag(visit_id: str, flag_id: str, body: FlagReviewBody, identity: dict = Depends(get_current_identity)):
    doctor = require_role(identity, "doctor")
    _owned_visit(doctor, visit_id)
    if not any(f["flag_id"] == flag_id for f in list_visit_flags(visit_id, include_superseded=True)):
        raise HTTPException(status_code=404, detail="Risk flag not found for this case.")
    updated = review_flag(flag_id, doctor["subject"], body.note)
    if updated is None:
        raise HTTPException(status_code=404, detail="Risk flag not found for this case.")
    return {"flag": updated}
