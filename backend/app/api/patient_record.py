import logging
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import uuid4

from fastapi import (
    APIRouter,
    HTTPException,
    UploadFile,
    File,
    Form,
    Depends,
)
from fastapi.responses import FileResponse

from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.services.file_validation import (
    SUPPORTED_FORMATS_MESSAGE,
    UnsupportedFileError,
    validate_upload,
)
from app.services.patient_record_service import (
    DocumentNotReadyError,
    get_or_create_patient_record,
    get_patient_record,
    update_patient_identity,
    add_medical_history,
    add_surgery_history,
    add_medication,
    add_allergy,
    add_document,
    update_document_ocr,
    update_document_validation,
    review_document,
    review_patient_document,
    save_doctor_assessment,
)

from app.services.ocr_service import (
    extract_text_from_document,
)

from app.services.clinical_validation_service import validate_ocr_text
from app.services.extraction_service import extract_structured
from app.services.followup_service import (
    FollowupError,
    answer_followup,
    build_followups,
    correct_field,
    get_extraction_record,
    refresh_followups,
    save_extraction,
    skip_followup,
)
from app.models.clinical import FamilyHistoryUpdate, PersonalHistoryUpdate
from app.services import profile_service
from app.services.patient_record_service import correct_history_entry
from app.services.opd_service import get_visit_for_doctor
from app.services.demo_auth_service import get_current_identity, require_patient_owner, require_role
from app.services.history_access_service import has_valid_access, record_audit
from app.services.session_service import get_session
from app.services.history_intake_service import list_patient_history_intakes
from app.utils.timeutil import to_iso

logger = logging.getLogger("medikiosk.documents")


router = APIRouter(
    prefix="/api/v1/patients",
    tags=["Patient Clinical Records"],
)


# ---------------------------------------------------------
# Configuration
# ---------------------------------------------------------

MAX_DOCUMENT_SIZE = 10 * 1024 * 1024  # 10 MB, enforced while reading the upload
READ_CHUNK_SIZE = 64 * 1024

# Only the real file type (detected from content) decides what is stored.
# Client filename extensions and MIME types are never trusted.


BACKEND_DIR = Path(__file__).resolve().parents[2]

UPLOAD_DIR = (
    BACKEND_DIR
    / "uploads"
    / "medical_documents"
)

UPLOAD_DIR.mkdir(
    parents=True,
    exist_ok=True,
)


# ---------------------------------------------------------
# Request Models
# ---------------------------------------------------------

class PatientIdentityRequest(BaseModel):

    name: str | None = None
    age: int | None = None
    sex: str | None = None


class HistoryRequest(BaseModel):

    text: str


class MedicationRequest(BaseModel):

    text: str


class AllergyRequest(BaseModel):

    text: str


class DocumentReviewRequest(BaseModel):
    visit_id: str
    verified: bool = True
    notes: str | None = Field(default=None, max_length=5000)


class PatientDocumentReviewRequest(BaseModel):
    review_text: str
    confirmed: bool = True


class DoctorAssessmentRequest(BaseModel):

    doctor_id: str
    diagnosis: str | None = None
    procedure: str | None = None
    treatment: str | None = None
    notes: str | None = None
    follow_up: str | None = None
    chief_complaint: str | None = None
    answers: dict[str, Any] = {}
    red_flags: Any = None


def _public_patient_record(record: dict[str, Any] | None) -> dict[str, Any] | None:
    """Remove internal storage paths and raw processing errors from API responses."""
    if record is None:
        return None
    result = dict(record)
    safe_documents = []
    for original in result.get("documents", []):
        document = dict(original)
        document.pop("stored_file", None)
        document.pop("ocr_error", None)
        document["patient_confirmed"] = bool(document.get("patient_confirmed", False))
        safe_documents.append(document)
    result["documents"] = safe_documents
    return result


def _confirmed_history_texts(patient_id: str) -> dict[str, list[str]]:
    record = get_patient_record(patient_id) or {}
    return {
        "medications": [e["text"] for e in record.get("medications", [])],
        "allergies": [e["text"] for e in record.get("allergies", [])],
    }


def _other_extractions(patient_id: str, document_id: str) -> list[dict[str, Any]]:
    record = get_patient_record(patient_id) or {}
    others = []
    for doc in record.get("documents", []):
        if doc["document_id"] != document_id:
            ext = get_extraction_record(patient_id, doc["document_id"])
            if ext:
                others.append(ext["extraction"])
    return others


def _store_extraction(patient_id: str, document_id: str, ocr_text: str, document_type: str, language: str) -> None:
    """Structured extraction + targeted follow-ups. Failure here must not lose the OCR result."""
    try:
        extraction = extract_structured(ocr_text, document_type)
        record = get_patient_record(patient_id) or {}
        followups = build_followups(
            extraction, language, (record.get("identity") or {}).get("name"),
            _confirmed_history_texts(patient_id), _other_extractions(patient_id, document_id),
        )
        save_extraction(patient_id, document_id, extraction, followups)
    except Exception:
        logger.exception("Structured extraction failed for document %s", document_id)


class FollowupAnswerRequest(BaseModel):
    answer: str | None = Field(default=None, max_length=500)
    unknown: str | None = Field(default=None, max_length=20)


class FieldCorrectionRequest(BaseModel):
    path: str = Field(max_length=120)
    value: str = Field(max_length=500)


class LanguageRequest(BaseModel):
    language: str = Field(default="English", max_length=20)


class HistoryCorrectionRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def _public_extraction(record: dict[str, Any]) -> dict[str, Any]:
    return {**record, "note": "Extraction is OCR output and unverified. Your answers and corrections are stored separately."}


def _require_assigned_doctor_case(doctor_id: str, patient_id: str, visit_id: str) -> dict[str, Any]:
    session = get_session(visit_id)
    if session is None or session.get("patient_id") != patient_id:
        raise HTTPException(status_code=404, detail="OPD case not found.")
    if session.get("doctor_id") != doctor_id or session.get("status") not in {"waiting", "in_review", "reviewed"}:
        raise HTTPException(status_code=403, detail="This OPD case is not assigned to your doctor account.")
    return session


# ---------------------------------------------------------
# Create / Get Patient Record
# ---------------------------------------------------------

@router.post("/{patient_id}")
def create_patient_record(
    patient_id: str,
    request: PatientIdentityRequest,
    identity: dict = Depends(get_current_identity),
):
    require_patient_owner(patient_id, identity)
    try:

        patient = get_or_create_patient_record(
            patient_id=patient_id,
            name=request.name,
            age=request.age,
            sex=request.sex,
        )

        return _public_patient_record(patient)

    except ValueError as error:

        raise HTTPException(
            status_code=400,
            detail=str(error),
        )


@router.get("/{patient_id}/history-intakes")
def get_patient_history_intakes(
    patient_id: str,
    identity: dict = Depends(get_current_identity),
):
    require_patient_owner(patient_id, identity)
    return {"history_intakes": list_patient_history_intakes(patient_id)}


# ---------------------------------------------------------
# Get Patient Record
# ---------------------------------------------------------

@router.get("/{patient_id}")
def get_patient(
    patient_id: str,
    identity: dict = Depends(get_current_identity),
):
    require_patient_owner(patient_id, identity)
    patient = get_patient_record(
        patient_id
    )

    if patient is None:

        raise HTTPException(
            status_code=404,
            detail="Patient record not found.",
        )

    return _public_patient_record(patient)


# ---------------------------------------------------------
# Update Patient Identity
# ---------------------------------------------------------

@router.patch("/{patient_id}/identity")
def update_identity(
    patient_id: str,
    request: PatientIdentityRequest,
    identity: dict = Depends(get_current_identity),
):
    require_patient_owner(patient_id, identity)
    patient = update_patient_identity(
        patient_id=patient_id,
        name=request.name,
        age=request.age,
        sex=request.sex,
    )

    if patient is None:

        raise HTTPException(
            status_code=404,
            detail="Patient record not found.",
        )

    return _public_patient_record(patient)


# ---------------------------------------------------------
# Add Medical History
# ---------------------------------------------------------

@router.post("/{patient_id}/medical-history")
def add_medical_history_record(
    patient_id: str,
    request: HistoryRequest,
    identity: dict = Depends(get_current_identity),
):
    require_patient_owner(patient_id, identity)
    patient = add_medical_history(
        patient_id=patient_id,
        history=request.text,
    )

    if patient is None:

        raise HTTPException(
            status_code=404,
            detail="Patient record not found.",
        )

    return _public_patient_record(patient)


# ---------------------------------------------------------
# Add Surgery History
# ---------------------------------------------------------

@router.post("/{patient_id}/surgery-history")
def add_surgery_history_record(
    patient_id: str,
    request: HistoryRequest,
    identity: dict = Depends(get_current_identity),
):
    require_patient_owner(patient_id, identity)
    patient = add_surgery_history(
        patient_id=patient_id,
       text=request.text
    )

    if patient is None:

        raise HTTPException(
            status_code=404,
            detail="Patient record not found.",
        )

    return _public_patient_record(patient)


# ---------------------------------------------------------
# Add Medication
# ---------------------------------------------------------

@router.post("/{patient_id}/medications")
def add_medication_record(
    patient_id: str,
    request: MedicationRequest,
    identity: dict = Depends(get_current_identity),
):
    require_patient_owner(patient_id, identity)
    patient = add_medication(
        patient_id=patient_id,
        text=request.text,
    )

    if patient is None:

        raise HTTPException(
            status_code=404,
            detail="Patient record not found.",
        )

    return _public_patient_record(patient)


# ---------------------------------------------------------
# Add Allergy
# ---------------------------------------------------------

@router.post("/{patient_id}/allergies")
def add_allergy_record(
    patient_id: str,
    request: AllergyRequest,
    identity: dict = Depends(get_current_identity),
):
    require_patient_owner(patient_id, identity)
    patient = add_allergy(
        patient_id=patient_id,
        text=request.text,
    )

    if patient is None:

        raise HTTPException(
            status_code=404,
            detail="Patient record not found.",
        )

    return _public_patient_record(patient)


# ---------------------------------------------------------
# Doctor document review
# ---------------------------------------------------------

@router.patch("/{patient_id}/documents/{document_id}/verification")
def review_uploaded_document(
    patient_id: str,
    document_id: str,
    request: DocumentReviewRequest,
    identity: dict = Depends(get_current_identity),
):
    doctor = require_role(identity, "doctor")
    _require_assigned_doctor_case(doctor["subject"], patient_id, request.visit_id)
    visit = get_visit_for_doctor(doctor["subject"], request.visit_id)
    shared_with_this_case = bool(visit and document_id in visit["shared_document_ids"])
    if not shared_with_this_case and not has_valid_access(patient_id, doctor["subject"], request.visit_id):
        raise HTTPException(status_code=403, detail="Patient approval is required before reviewing historical documents.")
    try:
        updated = review_document(
            patient_id=patient_id,
            document_id=document_id,
            doctor_id=doctor["subject"],
            verified=request.verified,
            notes=request.notes,
        )
    except DocumentNotReadyError as error:
        # OCR must have completed and the patient must have confirmed the text.
        raise HTTPException(status_code=409, detail=str(error)) from error
    if updated is None:
        raise HTTPException(status_code=404, detail="Patient record or document was not found.")
    record_audit("doctor", doctor["subject"], "document_reviewed", "medical_document", document_id,
                 patient_id, {"visit_id": request.visit_id, "verified": request.verified})
    return {"message": "Document review saved.", "document_id": document_id, "verified": request.verified}


@router.patch("/{patient_id}/documents/{document_id}/patient-review")
def review_patient_uploaded_document(
    patient_id: str,
    document_id: str,
    request: PatientDocumentReviewRequest,
    identity: dict = Depends(get_current_identity),
):
    require_patient_owner(patient_id, identity)
    if request.confirmed and not request.review_text.strip():
        raise HTTPException(status_code=400, detail="Review the extracted text before confirming it.")
    if len(request.review_text) > 100000:
        raise HTTPException(status_code=413, detail="Reviewed text is too long.")
    updated = review_patient_document(
        patient_id=patient_id,
        document_id=document_id,
        review_text=request.review_text,
        confirmed=request.confirmed,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Patient record or document was not found.")
    record_audit("patient", patient_id, "document_confirmed" if request.confirmed else "document_review_saved",
                 "medical_document", document_id, patient_id)
    safe = _public_patient_record(updated)
    return {
        "message": "Document information confirmed by the patient." if request.confirmed else "Document review saved.",
        "document": next((item for item in safe["documents"] if item["document_id"] == document_id), None),
    }


# ---------------------------------------------------------
# Longitudinal profile: family and personal history
# (separate from any Instant OPD consultation)
# ---------------------------------------------------------

@router.get("/{patient_id}/profile")
def get_medical_profile(patient_id: str, identity: dict = Depends(get_current_identity)):
    """My Medical History: the patient's reusable family and personal history, each question with its explicit state."""
    require_patient_owner(patient_id, identity)
    profile = profile_service.get_profile(patient_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Patient record not found.")
    return profile


@router.put("/{patient_id}/profile/family-history")
def save_family_history(patient_id: str, request: FamilyHistoryUpdate, identity: dict = Depends(get_current_identity)):
    require_patient_owner(patient_id, identity)
    try:
        return profile_service.save_family_history(patient_id, [entry for entry in request.model_dump()["entries"]])
    except profile_service.ProfileError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.put("/{patient_id}/profile/personal-history")
def save_personal_history(patient_id: str, request: PersonalHistoryUpdate, identity: dict = Depends(get_current_identity)):
    """Partial update: only the habits sent are changed."""
    require_patient_owner(patient_id, identity)
    updates = {k: v for k, v in request.model_dump(exclude_unset=True).items() if v is not None}
    try:
        return profile_service.save_personal_history(patient_id, updates)
    except profile_service.ProfileError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


# ---------------------------------------------------------
# Original file, structured extraction, follow-up questions
# ---------------------------------------------------------

@router.get("/{patient_id}/documents/{document_id}/file")
def view_original_document(
    patient_id: str,
    document_id: str,
    identity: dict = Depends(get_current_identity),
):
    """The patient's own original upload. Owner only; the stored path is never exposed."""
    require_patient_owner(patient_id, identity)
    record = get_patient_record(patient_id) or {}
    document = next((d for d in record.get("documents", []) if d["document_id"] == document_id), None)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    path = (BACKEND_DIR / document["stored_file"]).resolve()
    if UPLOAD_DIR.resolve() not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="The original file is not available.")
    return FileResponse(path, media_type=document.get("content_type") or "application/octet-stream",
                        headers={"Content-Disposition": "inline", "X-Content-Type-Options": "nosniff"})


@router.get("/{patient_id}/documents/{document_id}/extraction")
def get_document_extraction(patient_id: str, document_id: str, identity: dict = Depends(get_current_identity)):
    require_patient_owner(patient_id, identity)
    record = get_extraction_record(patient_id, document_id)
    if record is None:
        raise HTTPException(status_code=404, detail="No structured extraction exists for this document.")
    return _public_extraction(record)


@router.post("/{patient_id}/documents/{document_id}/followups/refresh")
def refresh_document_followups(patient_id: str, document_id: str, request: LanguageRequest,
                               identity: dict = Depends(get_current_identity)):
    """Recompute which questions are still needed (and re-word them in the chosen language)."""
    require_patient_owner(patient_id, identity)
    record = get_patient_record(patient_id) or {}
    refreshed = refresh_followups(
        patient_id, document_id, request.language, (record.get("identity") or {}).get("name"),
        _confirmed_history_texts(patient_id), _other_extractions(patient_id, document_id),
    )
    if refreshed is None:
        raise HTTPException(status_code=404, detail="No structured extraction exists for this document.")
    return _public_extraction(refreshed)


@router.post("/{patient_id}/documents/{document_id}/followups/{question_id}/answer")
def answer_document_followup(patient_id: str, document_id: str, question_id: str, request: FollowupAnswerRequest,
                             identity: dict = Depends(get_current_identity)):
    require_patient_owner(patient_id, identity)
    try:
        record = answer_followup(patient_id, document_id, question_id, request.answer, request.unknown)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except FollowupError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    record_audit("patient", patient_id, "document_followup_answered", "medical_document", document_id, patient_id)
    return _public_extraction(record)


@router.post("/{patient_id}/documents/{document_id}/followups/{question_id}/skip")
def skip_document_followup(patient_id: str, document_id: str, question_id: str,
                           identity: dict = Depends(get_current_identity)):
    require_patient_owner(patient_id, identity)
    try:
        record = skip_followup(patient_id, document_id, question_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except FollowupError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return _public_extraction(record)


@router.patch("/{patient_id}/documents/{document_id}/extraction/correction")
def correct_extracted_field(patient_id: str, document_id: str, request: FieldCorrectionRequest,
                            identity: dict = Depends(get_current_identity)):
    require_patient_owner(patient_id, identity)
    try:
        record = correct_field(patient_id, document_id, request.path, request.value)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except FollowupError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    record_audit("patient", patient_id, "document_field_corrected", "medical_document", document_id, patient_id)
    return _public_extraction(record)


@router.patch("/{patient_id}/history/{kind}/{entry_id}")
def correct_history(patient_id: str, kind: str, entry_id: int, request: HistoryCorrectionRequest,
                    identity: dict = Depends(get_current_identity)):
    """Correct a history entry. The earlier value is kept as 'previous value' with its timestamp."""
    require_patient_owner(patient_id, identity)
    try:
        updated = correct_history_entry(patient_id, kind, entry_id, request.text)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    if updated is None:
        raise HTTPException(status_code=404, detail="History entry not found.")
    record_audit("patient", patient_id, "history_entry_corrected", "patient_history", str(entry_id), patient_id, {})
    return _public_patient_record(updated)


# ---------------------------------------------------------
# Doctor assessment for one completed session
# ---------------------------------------------------------

@router.post("/{patient_id}/visits/{session_id}/assessment")
def save_current_visit_assessment(
    patient_id: str,
    session_id: str,
    request: DoctorAssessmentRequest,
    identity: dict = Depends(get_current_identity),
):
    doctor = require_role(identity, "doctor")
    _require_assigned_doctor_case(doctor["subject"], patient_id, session_id)
    assessment = {
        "diagnosis": request.diagnosis,
        "procedure": request.procedure,
        "treatment": request.treatment,
        "notes": request.notes,
        "follow_up": request.follow_up,
    }
    patient = save_doctor_assessment(
        patient_id=patient_id,
        session_id=session_id,
        chief_complaint=request.chief_complaint,
        answers=request.answers,
        red_flags=request.red_flags,
        assessment=assessment,
        doctor_id=doctor["subject"],
    )
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient record not found.")
    record_audit("doctor", doctor["subject"], "assessment_saved", "opd_case", session_id, patient_id)
    return {"message": "Doctor assessment saved to the current OPD visit.", "visit_id": session_id}


# ---------------------------------------------------------
# Upload Medical Document + OCR
# ---------------------------------------------------------

async def _read_upload_limited(file: UploadFile) -> bytes:
    """Read the upload in chunks and stop as soon as the limit is exceeded."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(READ_CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_DOCUMENT_SIZE:
            raise HTTPException(
                status_code=413,
                detail="File is too large. Maximum allowed size is 10 MB.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/{patient_id}/documents")
async def upload_medical_document(
    patient_id: str,
    file: UploadFile = File(...),
    document_type: str = Form("Medical Document", max_length=100),
    language: str = Form("English", max_length=20),
    identity: dict = Depends(get_current_identity),
):
    require_patient_owner(patient_id, identity)

    if get_patient_record(patient_id) is None:
        raise HTTPException(status_code=404, detail="Patient record not found.")

    if not file.filename:
        raise HTTPException(status_code=400, detail="File name is missing.")

    # Display name only; the stored name is generated server-side.
    safe_filename = Path(file.filename.replace("\\", "/")).name[:200] or "document"

    contents = await _read_upload_limited(file)
    if not contents:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")

    # Detect the REAL type from the content (not extension / client MIME type).
    try:
        detected = validate_upload(contents)
    except UnsupportedFileError:
        raise HTTPException(status_code=400, detail=SUPPORTED_FORMATS_MESSAGE) from None

    document_id = str(uuid4())
    stored_filename = f"{document_id}{detected.extension}"
    stored_path = UPLOAD_DIR / stored_filename

    try:
        await run_in_threadpool(stored_path.write_bytes, contents)
    except OSError:
        logger.exception("Could not write uploaded document %s", document_id)
        raise HTTPException(status_code=500, detail="The document could not be saved.") from None

    document = {
        "document_id": document_id,
        "file_name": safe_filename,
        # Portable, forward-slash relative path (never an absolute/OS path).
        "stored_file": str(PurePosixPath("uploads") / "medical_documents" / stored_filename),
        "content_type": detected.content_type,
        "file_size": len(contents),
        "document_type": document_type.strip() or "Medical Document",
        "uploaded_at": to_iso(),
        "source": "patient",
        "ocr_status": "processing",
        "ocr_text": "",
        "verified": False,
        "patient_review_text": None,
        "patient_confirmed": False,
        "patient_confirmed_at": None,
        "clinical_validation": {
            "status": "processing",
            "warnings": [],
            "warning_count": 0,
            "requires_doctor_verification": False,
        },
    }

    try:
        add_document(patient_id, document)
    except Exception:
        logger.exception("Could not store document metadata %s", document_id)
        stored_path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail="The document could not be saved.") from None

    record_audit("patient", patient_id, "document_uploaded", "medical_document", document_id, patient_id,
                 {"document_type": document["document_type"]})

    # OCR is synchronous and CPU/IO heavy; keep it off the event loop.
    try:
        ocr_text = await run_in_threadpool(extract_text_from_document, stored_path)

        # RAW OCR text is stored untouched. Patient-reviewed text lives in
        # separate columns (see review_patient_document).
        update_document_ocr(
            patient_id=patient_id,
            document_id=document_id,
            ocr_text=ocr_text,
            ocr_status="completed",
        )
        update_document_validation(
            patient_id=patient_id,
            document_id=document_id,
            clinical_validation=validate_ocr_text(ocr_text),
        )
        _store_extraction(patient_id, document_id, ocr_text, document["document_type"], language)
        record_audit("patient", patient_id, "document_ocr_completed", "medical_document", document_id, patient_id)

    except Exception:
        # Details go to the server log; the client only sees a generic message
        # (no exception text, library errors or filesystem paths).
        logger.exception("OCR processing failed for document %s", document_id)
        update_document_ocr(
            patient_id=patient_id,
            document_id=document_id,
            ocr_text="",
            ocr_status="failed",
            ocr_error="OCR_FAILED",
        )
        record_audit("patient", patient_id, "document_ocr_failed", "medical_document", document_id, patient_id)
        return {
            "message": "Document uploaded successfully, but OCR processing failed.",
            "document": {
                **{key: value for key, value in document.items() if key != "stored_file"},
                "ocr_status": "failed",
                "ocr_text": "",
                "ocr_error": "OCR processing failed. Please try again or contact support.",
            },
            "patient_id": patient_id,
        }

    updated_patient = get_patient_record(patient_id)
    public_record = _public_patient_record(updated_patient) or {"documents": []}
    return {
        "message": "Medical document uploaded and OCR processed successfully.",
        "document": next(
            (item for item in public_record["documents"] if item["document_id"] == document_id),
            None,
        ),
        "patient_id": patient_id,
    }
