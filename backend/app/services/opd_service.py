"""Instant OPD: a distinct consultation record, separate from longitudinal history.

* ``build_report`` produces the structured OPD report the patient reviews and the
  doctor receives. Every item carries a provenance label:
  ``patient_reported`` | ``ocr_extracted`` | ``patient_confirmed`` | ``doctor_verified``.
* ``submit_opd_visit`` runs in ONE database transaction: it claims the completed
  history, creates the ``opd_visits`` row (a snapshot of exactly what the patient chose
  to share), moves the session into the doctor's queue, persists risk flags and writes
  the audit event. If any step fails nothing is committed.
* Only categories and documents the patient selected are shared. The doctor never
  receives the longitudinal record through this path.
"""

import json
from typing import Any

from app.database import get_db
from app.services.doctor_registry import canonical_doctor_id
from app.services.followup_service import get_extraction_record, language_code
from app.services import profile_service
from app.services.interview_engine import is_skipped
from app.services.patient_record_service import get_patient_record
from app.services.risk_flag_service import (
    SOURCE_PATIENT,
    consolidate,
    evaluate_ocr,
    evaluate_patient_reported,
    sync_flags,
)
from app.utils.timeutil import to_iso

SHAREABLE_CATEGORIES = ("medications", "allergies", "medical_history", "surgery_history", "family_history", "personal_history")
DEFAULT_SHARED_CATEGORIES = ("medications", "allergies")

ORIGIN_CURRENT = "current_consultation"   # collected during THIS Instant OPD intake
ORIGIN_PROFILE = "saved_profile"          # came from the patient's saved longitudinal profile

PROV_PATIENT = "patient_reported"
PROV_OCR = "ocr_extracted"
PROV_CONFIRMED = "patient_confirmed"
PROV_DOCTOR = "doctor_verified"


class OpdError(ValueError):
    """Business-rule failure; the message is safe to show to the client."""


def _provenance_for_document(document: dict[str, Any]) -> str:
    status = document.get("workflow_status") or {}
    if status.get("doctor_verified", {}).get("done"):
        return PROV_DOCTOR
    if status.get("patient_confirmed", {}).get("done"):
        return PROV_CONFIRMED
    return PROV_OCR


def validate_selection(record: dict[str, Any], categories: list[str] | None, document_ids: list[str] | None) -> tuple[list[str], list[str]]:
    cats = list(dict.fromkeys(categories if categories is not None else DEFAULT_SHARED_CATEGORIES))
    bad = [c for c in cats if c not in SHAREABLE_CATEGORIES]
    if bad:
        raise OpdError("Unknown information category selected.")
    docs_by_id = {d["document_id"]: d for d in record.get("documents", [])}
    ids = list(dict.fromkeys(document_ids or []))
    for doc_id in ids:
        document = docs_by_id.get(doc_id)
        if document is None:
            raise OpdError("A selected document was not found in your record.")
        if document.get("ocr_status") != "completed" or not document.get("patient_confirmed"):
            raise OpdError("Only documents whose extracted text you have confirmed can be shared with a doctor.")
    return cats, ids


def _document_findings(patient_id: str, document: dict[str, Any]) -> dict[str, Any]:
    ext_record = get_extraction_record(patient_id, document["document_id"])
    items: list[dict[str, Any]] = []
    clarifications: list[dict[str, str]] = []
    if ext_record:
        extraction = ext_record["extraction"]
        answers = ext_record["followup_answers"]
        corrections = ext_record["patient_corrections"]

        def pick(path: str, field: dict[str, Any]) -> dict[str, Any]:
            if path in corrections:
                return {"value": corrections[path]["value"], "source": PROV_PATIENT, "status": "patient_corrected"}
            return {"value": field.get("value"), "source": PROV_OCR, "status": field.get("status")}

        for index, med in enumerate(extraction.get("medications", [])):
            fields = {f: pick(f"medications[{index}].{f}", med[f]) for f in ("name", "strength", "frequency", "duration")}
            items.append({"kind": "medication", "fields": fields})
            for f in ("strength", "frequency", "duration"):
                qid = f"med{index}.{f}"
                if fields[f]["value"] is None and fields[f]["status"] != "patient_corrected":
                    answer = answers.get(qid)
                    reason = ("patient answered 'I don't know' / 'confirm with my doctor'" if answer and answer.get("unknown")
                              else "not available in the document")
                    clarifications.append({"text": f"{fields['name']['value']}: {f} — {reason}", "reason": "missing_or_unreadable"})
        for index, lab in enumerate(extraction.get("lab_results", [])):
            fields = {f: pick(f"lab_results[{index}].{f}", lab[f]) for f in ("test", "result", "unit", "reference_range", "report_flag")}
            fields["test_date"] = pick("report_date", lab["test_date"])
            items.append({"kind": "lab_result", "fields": fields})
            if fields["result"]["value"] is None or fields["result"]["status"] == "uncertain":
                clarifications.append({"text": f"{fields['test']['value']}: result could not be read", "reason": "unreadable"})
        clinical = extraction.get("clinical", {})
        if clinical.get("diagnosis", {}).get("value"):
            items.append({"kind": "diagnosis", "fields": {"diagnosis": pick("clinical.diagnosis", clinical["diagnosis"])}})
        for q in ext_record["open_followups"]:
            clarifications.append({"text": q["question"], "reason": "unanswered_followup"})
        for qid, answer in answers.items():
            if answer.get("unknown"):
                clarifications.append({"text": f"Follow-up {qid}: patient could not answer ({answer['unknown']})", "reason": "patient_unknown"})
    return {
        "document_id": document["document_id"],
        "file_name": document.get("file_name"),
        "document_type": document.get("document_type"),
        "status": document.get("workflow_status"),
        "provenance": _provenance_for_document(document),
        "items": items,
        "needs_clarification": clarifications,
    }


def _entries(record: dict[str, Any], key: str) -> list[dict[str, Any]]:
    return [{"text": e["text"], "recorded_at": e["recorded_at"], "provenance": PROV_PATIENT, "origin": ORIGIN_PROFILE}
            for e in record.get(key, [])]


def collect_flags(session: dict[str, Any], record: dict[str, Any], document_ids: list[str], language: str | None) -> list[dict[str, Any]]:
    answers = {k: v for k, v in (session.get("answers") or {}).items() if not is_skipped(v)}
    flags = evaluate_patient_reported(session.get("chief_complaint"), answers, language,
                                      context="Patient-reported symptom during Instant OPD")
    docs = {d["document_id"]: d for d in record.get("documents", [])}
    for doc_id in document_ids:
        document = docs.get(doc_id)
        ext = get_extraction_record(record["patient_id"], doc_id)
        if document and ext:
            flags += evaluate_ocr(ext["extraction"], doc_id, bool(document.get("patient_confirmed")), language,
                                  document.get("file_name"))
    return consolidate(flags)


def build_report(session: dict[str, Any], record: dict[str, Any], categories: list[str], document_ids: list[str],
                 doctor: dict[str, Any] | None, language: str | None = None) -> dict[str, Any]:
    language = language or session.get("language") or "English"
    answers = session.get("answers") or {}
    identity = record.get("identity", {})
    hpi = [
        {
            "field": key,
            "text": "Not answered (skipped by patient)" if is_skipped(value) else str(value),
            "skipped": is_skipped(value),
            "provenance": PROV_PATIENT,
            "origin": ORIGIN_CURRENT,
        }
        for key, value in answers.items()
        if value not in (None, "") and not str(key).startswith("_")
    ]
    docs_by_id = {d["document_id"]: d for d in record.get("documents", [])}
    findings = [_document_findings(record["patient_id"], docs_by_id[i]) for i in document_ids if i in docs_by_id]
    clarifications: list[dict[str, str]] = []
    if not session.get("chief_complaint"):
        clarifications.append({"text": "Main complaint was not recorded", "reason": "missing"})
    for finding in findings:
        clarifications.extend(finding["needs_clarification"])
    flags = collect_flags(session, record, document_ids, language)
    confirmed = [
        {"text": f"Document '{f['file_name']}' text confirmed by the patient", "provenance": f["provenance"]}
        for f in findings
    ]
    return {
        "consultation_id": session["session_id"],
        "generated_at": to_iso(),
        "language": language,
        "patient": {
            "patient_id": record["patient_id"],
            "name": identity.get("name"), "age": identity.get("age"), "sex": identity.get("sex"),
            "provenance": PROV_PATIENT,
        },
        "doctor": doctor,
        "date_time": session.get("opd_submitted_at") or to_iso(),
        "main_complaint": {"text": session.get("chief_complaint"), "provenance": PROV_PATIENT, "origin": ORIGIN_CURRENT},
        "history_of_present_illness": hpi,
        "relevant_medical_history": {
            "medical_history": _entries(record, "medical_history") if "medical_history" in categories else [],
            "surgery_history": _entries(record, "surgery_history") if "surgery_history" in categories else [],
            # Saved profile sections are included only if the patient chose to share them. Every question
            # keeps its explicit state, so "not provided" can never be read as "no".
            "family_history": profile_service.profile_section(record["patient_id"], "family_history") if "family_history" in categories else None,
            "personal_history": profile_service.profile_section(record["patient_id"], "personal_history") if "personal_history" in categories else None,
        },
        "current_medications": _entries(record, "medications") if "medications" in categories else [],
        "allergies": _entries(record, "allergies") if "allergies" in categories else [],
        "document_findings": findings,
        "risk_flags": flags,
        "patient_confirmed_information": confirmed,
        "needs_clarification": clarifications,
        "sharing": {"categories": categories, "document_ids": document_ids, "language": language_code(language)},
        "disclaimer": (
            "Prepared from patient-reported answers and OCR-extracted document data. Nothing here is a diagnosis. "
            "OCR-extracted items are unverified unless marked doctor_verified."
        ),
    }


def preview_report(patient_id: str, session_id: str, doctor_id: str | None, categories: list[str] | None,
                   document_ids: list[str] | None) -> dict[str, Any]:
    """Build (but do not save or share) the report the patient will review."""
    from app.services.session_service import get_session

    session = get_session(session_id)
    if session is None or session.get("patient_id") != patient_id:
        raise LookupError("Completed history not found.")
    record = get_patient_record(patient_id)
    if record is None:
        raise LookupError("Patient record not found.")
    cats, ids = validate_selection(record, categories, document_ids)
    doctor = None
    if doctor_id:
        canonical = canonical_doctor_id(doctor_id)
        if canonical is None:
            raise OpdError("The selected doctor is not available.")
        with get_db() as connection:
            row = connection.execute("SELECT doctor_id, name FROM doctors WHERE doctor_id = ?", (canonical,)).fetchone()
        doctor = {"doctor_id": row["doctor_id"], "name": row["name"]}
    return build_report(session, record, cats, ids, doctor)


def submit_opd_visit(patient_id: str, session_id: str, doctor_id: str, categories: list[str] | None,
                     document_ids: list[str] | None, confirmed: bool) -> dict[str, Any]:
    """Atomically create the OPD visit. Requires explicit patient confirmation."""
    from app.services import session_service as sessions

    if confirmed is not True:
        raise OpdError("Explicit confirmation is required before the report is sent to a doctor.")
    registered = canonical_doctor_id(doctor_id)
    if registered is None:
        raise OpdError("The selected doctor is not available.")

    session = sessions.get_session(session_id)  # re-hydrates from the intake if needed
    if session is None or session.get("patient_id") != patient_id:
        raise LookupError("Completed history not found.")
    if session.get("status") != sessions.HISTORY_COMPLETED:
        raise sessions.SessionStateError("This history has already been submitted to OPD or is no longer available for submission.")
    record = get_patient_record(patient_id)
    if record is None:
        raise LookupError("Patient record not found.")
    cats, ids = validate_selection(record, categories, document_ids)

    submitted_at = to_iso()
    session = {**session, "opd_submitted_at": submitted_at}
    with get_db() as connection:
        doctor_row = connection.execute("SELECT doctor_id, name FROM doctors WHERE doctor_id = ?", (registered,)).fetchone()
        doctor = {"doctor_id": doctor_row["doctor_id"], "name": doctor_row["name"]}
        report = build_report(session, record, cats, ids, doctor)
        sessions._begin(connection)
        claimed = connection.execute(
            """UPDATE history_intakes
               SET status = 'submitted_to_opd', selected_doctor_id = ?, submitted_at = ?, opd_status = 'waiting'
               WHERE intake_id = ? AND patient_id = ? AND status = 'history_completed'""",
            (registered, submitted_at, session_id, patient_id),
        )
        if claimed.rowcount != 1:
            raise sessions.SessionStateError("This history has already been submitted to OPD.")
        flags_for_visit = report["risk_flags"]
        connection.execute(
            """INSERT INTO visits (visit_id, patient_id, date, chief_complaint, answers, red_flags, doctor_assessment)
               VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(visit_id) DO NOTHING""",
            (session_id, patient_id, submitted_at, session.get("chief_complaint"),
             json.dumps(session.get("answers") or {}, ensure_ascii=False),
             json.dumps(flags_for_visit, ensure_ascii=False),
             json.dumps({"diagnosis": None, "procedure": None, "treatment": None, "notes": None, "follow_up": None})),
        )
        connection.execute(
            """INSERT INTO opd_visits (visit_id, patient_id, doctor_id, submitted_at, status, report, shared_document_ids)
               VALUES (?, ?, ?, ?, 'waiting', ?, ?)""",
            (session_id, patient_id, registered, submitted_at, json.dumps(report, ensure_ascii=False), json.dumps(ids)),
        )
        stored_flags = sync_flags(connection, patient_id, session_id, flags_for_visit, "patient", patient_id)
        # Move the persisted session into the doctor's queue on the same connection.
        stored = sessions._load(connection, session_id)
        stored["doctor_id"] = registered
        stored["status"] = "waiting"
        stored["opd_submitted_at"] = submitted_at
        stored["red_flags"] = {"flags": flags_for_visit}
        sessions._save(connection, stored)
        from uuid import uuid4

        connection.execute(
            """INSERT INTO audit_events (event_id, actor_role, actor_id, action, resource_type, resource_id, patient_id, occurred_at, details)
               VALUES (?, 'patient', ?, 'opd_case_submitted', 'opd_case', ?, ?, ?, ?)""",
            (str(uuid4()), patient_id, session_id, patient_id, submitted_at,
             json.dumps({"doctor_id": registered, "shared_categories": cats, "shared_document_count": len(ids)})),
        )
    report["risk_flags"] = stored_flags
    return {"visit_id": session_id, "doctor": doctor, "submitted_at": submitted_at, "report": report}


# ------------------------------------------------------------------
# Doctor-side reads (always scoped to one assigned doctor)
# ------------------------------------------------------------------

def get_visit_for_doctor(doctor_id: str, visit_id: str) -> dict[str, Any] | None:
    """The shared snapshot for an OPD case assigned to this doctor; None if not theirs."""
    with get_db() as connection:
        row = connection.execute("SELECT * FROM opd_visits WHERE visit_id = ? AND doctor_id = ?", (visit_id, doctor_id)).fetchone()
    if row is None:
        return None
    item = dict(row)
    item["report"] = json.loads(item["report"])
    item["shared_document_ids"] = json.loads(item["shared_document_ids"] or "[]")
    item["assessment"] = json.loads(item["assessment"]) if item["assessment"] else None
    return item


def list_visits_for_doctor(doctor_id: str) -> list[dict[str, Any]]:
    with get_db() as connection:
        rows = connection.execute(
            "SELECT visit_id, patient_id, submitted_at, status, reviewed_at FROM opd_visits WHERE doctor_id = ? ORDER BY submitted_at DESC",
            (doctor_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def list_visits_for_patient(patient_id: str) -> list[dict[str, Any]]:
    with get_db() as connection:
        rows = connection.execute(
            """SELECT o.visit_id, o.doctor_id, d.name AS doctor_name, o.submitted_at, o.status, o.reviewed_at
               FROM opd_visits o LEFT JOIN doctors d ON d.doctor_id = o.doctor_id
               WHERE o.patient_id = ? ORDER BY o.submitted_at DESC""",
            (patient_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def sync_visit_status(visit_id: str, doctor_id: str, status: str) -> None:
    with get_db() as connection:
        connection.execute(
            "UPDATE opd_visits SET status = ?, reviewed_at = CASE WHEN ? = 'reviewed' THEN ? ELSE reviewed_at END "
            "WHERE visit_id = ? AND doctor_id = ?",
            (status, status, to_iso(), visit_id, doctor_id),
        )


ASSESSMENT_FIELDS = (
    "clinical_observations", "assessment", "suspected_conditions", "recommended_investigations",
    "treatment_plan", "prescribed_medication", "follow_up_advice",
)


def save_assessment(doctor_id: str, visit_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    """Doctor-authored assessment, stored on the OPD visit only. Never merged into patient history."""
    cleaned = {f: (str(payload.get(f)).strip()[:5000] if payload.get(f) not in (None, "") else None) for f in ASSESSMENT_FIELDS}
    cleaned.update({"doctor_id": doctor_id, "authored_by": "doctor", "recorded_at": to_iso()})
    with get_db() as connection:
        cursor = connection.execute(
            "UPDATE opd_visits SET assessment = ? WHERE visit_id = ? AND doctor_id = ?",
            (json.dumps(cleaned, ensure_ascii=False), visit_id, doctor_id),
        )
        if cursor.rowcount != 1:
            return None
    return cleaned
