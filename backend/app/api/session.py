import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

from app.services.session_service import (
    InvalidDoctorError,
    SessionStateError,
    attach_red_flags,
    create_session,
    get_session,
    grant_consent,
    update_session,
    update_patient,
    get_completed_sessions,
    complete_session,
    update_review_status,
    submit_session_to_opd,
)

from app.services.red_flag_engine import detect_red_flags
from app.services.risk_flag_service import evaluate_patient_reported
from app.services.demo_auth_service import get_current_identity, require_role
from app.services.doctor_registry import canonical_doctor_id
from app.services.history_access_service import record_audit
from app.utils.timeutil import to_iso
from app.services import opd_service
from app.services.opd_service import OpdError
from app.services.history_intake_service import (
    get_history_intake,
    save_completed_history_intake,
    update_history_intake_opd_status,
    submit_history_intake_record,
)


logger = logging.getLogger("medikiosk.sessions")

router = APIRouter(
    prefix="/api/v1/sessions",
    tags=["Patient Sessions"],
)


# -------------------------------------------------------------------
# REQUEST MODELS
# -------------------------------------------------------------------

class CreateSessionRequest(BaseModel):
    language: str = "English"
    patient_id: str | None = None

class ConsentRequest(BaseModel):
    purposes: list[str]


class UpdateSessionRequest(BaseModel):
    chief_complaint: str | None = None
    field: str | None = None
    answer: Any = None


class UpdatePatientRequest(BaseModel):
    name: str | None = None
    age: int | None = None
    sex: str | None = None


class ReviewStatusRequest(BaseModel):
    status: str


# -------------------------------------------------------------------
# CREATE SESSION
# -------------------------------------------------------------------

@router.post("")
def create_patient_session(
    request: CreateSessionRequest,
    identity: dict = Depends(get_current_identity),
):
    patient = require_role(identity, "patient")
    if not request.patient_id or request.patient_id != patient["subject"]:
        raise HTTPException(status_code=403, detail="You can only create sessions for your own patient account.")
    return create_session(language=request.language, patient_id=patient["subject"])


# -------------------------------------------------------------------
# DOCTOR QUEUE
# -------------------------------------------------------------------

@router.get("/doctor/queue")
def doctor_queue(identity: dict = Depends(get_current_identity)):
    doctor = require_role(identity, "doctor")
    # Submitted cases are read from the persistent sessions table. Any
    # submitted intake missing from it is re-hydrated first, so a submitted
    # case never drops out of the assigned doctor's queue.
    cases = get_completed_sessions(doctor_id=doctor["subject"])
    safe_cases = [
        {
            "session_id": case.get("session_id"),
            "patient_id": case.get("patient_id"),
            "doctor_id": case.get("doctor_id"),
            "language": case.get("language"),
            "patient": case.get("patient", {}),
            "chief_complaint": case.get("chief_complaint"),
            "answers": case.get("answers", {}),
            "status": case.get("status"),
            "started_at": case.get("started_at"),
            "completed_at": case.get("completed_at"),
            "opd_submitted_at": case.get("opd_submitted_at"),
        }
        for case in cases
    ]
    return {"count": len(safe_cases), "cases": safe_cases}


# -------------------------------------------------------------------
# UPDATE DOCTOR REVIEW STATUS
# -------------------------------------------------------------------

@router.patch("/doctor/{session_id}/status")
def update_doctor_case_status(
    session_id: str,
    request: ReviewStatusRequest,
    identity: dict = Depends(get_current_identity),
):
    doctor = require_role(identity, "doctor")
    existing = get_session(session_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if existing.get("doctor_id") != doctor["subject"]:
        raise HTTPException(status_code=403, detail="This case is not assigned to your doctor account.")
    try:
        session = update_review_status(
            session_id=session_id,
            status=request.status,
        )
        update_history_intake_opd_status(session_id, doctor["subject"], request.status)
        opd_service.sync_visit_status(session_id, doctor["subject"], request.status)

    except SessionStateError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error

    if session is None:
        raise HTTPException(
            status_code=404,
            detail="Session not found",
        )

    return session


# -------------------------------------------------------------------
# GET SESSION
# -------------------------------------------------------------------

@router.get("/{session_id}")
def read_patient_session(
    session_id: str,
    identity: dict = Depends(get_current_identity),
):

    session = get_session(session_id)

    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if identity.get("role") == "patient" and session.get("patient_id") != identity.get("subject"):
        raise HTTPException(status_code=403, detail="You can only access your own session.")
    if identity.get("role") == "doctor" and session.get("doctor_id") != identity.get("subject"):
        raise HTTPException(status_code=403, detail="This case is not assigned to your doctor account.")
    return session


# -------------------------------------------------------------------
# CONSENT
# -------------------------------------------------------------------

@router.post("/{session_id}/consent")
def record_consent(
    session_id: str,
    request: ConsentRequest,
    identity: dict = Depends(get_current_identity),
):
    patient = require_role(identity, "patient")
    existing = get_session(session_id)
    if existing is None or existing.get("patient_id") != patient["subject"]:
        raise HTTPException(status_code=404, detail="Session not found")
    try:
        session = grant_consent(
            session_id,
            request.purposes,
        )
    except SessionStateError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    if session is None:
        raise HTTPException(
            status_code=404,
            detail="Session not found",
        )

    return session


# -------------------------------------------------------------------
# UPDATE PATIENT INFORMATION
# -------------------------------------------------------------------

@router.patch("/{session_id}/patient")
def update_patient_information(
    session_id: str,
    request: UpdatePatientRequest,
    identity: dict = Depends(get_current_identity),
):
    patient = require_role(identity, "patient")
    existing = get_session(session_id)
    if existing is None or existing.get("patient_id") != patient["subject"]:
        raise HTTPException(status_code=404, detail="Session not found")
    try:
        session = update_patient(
            session_id=session_id,
            name=request.name,
            age=request.age,
            sex=request.sex,
        )
    except SessionStateError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    return session


# -------------------------------------------------------------------
# UPDATE CLINICAL SESSION
# -------------------------------------------------------------------

@router.patch("/{session_id}")
def update_patient_session(
    session_id: str,
    request: UpdateSessionRequest,
    identity: dict = Depends(get_current_identity),
):
    patient = require_role(identity, "patient")
    existing = get_session(session_id)
    if existing is None or existing.get("patient_id") != patient["subject"]:
        raise HTTPException(status_code=404, detail="Session not found")
    try:
        session = update_session(
            session_id=session_id,
            chief_complaint=request.chief_complaint,
            field=request.field,
            answer=request.answer,
        )
    except SessionStateError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    return session


# -------------------------------------------------------------------
# RED FLAG CHECK
# -------------------------------------------------------------------

@router.get("/{session_id}/red-flags")
def check_red_flags(
    session_id: str,
    identity: dict = Depends(get_current_identity),
):

    session = get_session(session_id)

    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if identity.get("role") == "patient" and session.get("patient_id") != identity.get("subject"):
        raise HTTPException(status_code=403, detail="You can only access your own session.")
    if identity.get("role") == "doctor" and session.get("doctor_id") != identity.get("subject"):
        raise HTTPException(status_code=403, detail="This case is not assigned to your doctor account.")

    result = detect_red_flags(
        complaint=session.get(
            "chief_complaint"
        ) or "",
        answers=session.get(
            "answers"
        ) or {},
    )
    # Structured, sourced flags in the patient's language so warnings can be shown immediately.
    result["risk_flags"] = evaluate_patient_reported(
        session.get("chief_complaint"), session.get("answers") or {}, session.get("language")
    )
    return result


# -------------------------------------------------------------------
# EXPLICIT PATIENT SUBMISSION TO INSTANT OPD
# -------------------------------------------------------------------

class SubmitOpdRequest(BaseModel):
    doctor_id: str
    # Explicit confirmation is mandatory: nothing reaches a doctor without it.
    confirmed: bool = False
    categories: list[str] | None = None
    document_ids: list[str] | None = None


@router.post("/{session_id}/submit-opd")
def submit_completed_intake_to_opd(
    session_id: str,
    request: SubmitOpdRequest,
    identity: dict = Depends(get_current_identity),
):
    """Explicit patient submission. Delegates to the atomic OPD service (see /api/v1/opd/{id}/submit)."""
    patient = require_role(identity, "patient")
    try:
        result = opd_service.submit_opd_visit(
            patient["subject"], session_id, request.doctor_id, request.categories, request.document_ids, request.confirmed
        )
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except SessionStateError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except OpdError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"message": "Current OPD report submitted to the selected doctor.",
            "session": get_session(session_id), **result}


# -------------------------------------------------------------------
# COMPLETE PATIENT SESSION
# -------------------------------------------------------------------

@router.post("/{session_id}/complete")
def complete_patient_session(
    session_id: str,
    identity: dict = Depends(get_current_identity),
):
    patient = require_role(identity, "patient")
    existing = get_session(session_id)
    if existing is None or existing.get("patient_id") != patient["subject"]:
        raise HTTPException(status_code=404, detail="Session not found")
    try:
        session = complete_session(session_id)
    except SessionStateError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    if session is None:
        raise HTTPException(
            status_code=404,
            detail="Session not found",
        )

    flags = detect_red_flags(session.get("chief_complaint") or "", session.get("answers") or {})
    session = attach_red_flags(session_id, flags) or session
    try:
        saved_intake = save_completed_history_intake(session, flags)
    except Exception as error:
        logger.exception("Could not save completed history intake %s", session_id)
        raise HTTPException(status_code=500, detail="History could not be saved. Please try again.") from error
    record_audit("patient", patient["subject"], "history_completed", "history_intake", session_id, patient["subject"])
    return {**session, "history_saved": saved_intake is not None,
            "message": "Medical history recorded successfully",
            # The patient chooses what happens next. Nothing is sent to a doctor automatically.
            "next_steps": ["return_to_patient_portal", "start_instant_opd"],
            "submitted_to_doctor": False}
