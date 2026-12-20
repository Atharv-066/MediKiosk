from typing import Any
import hashlib
import json

from app.database import get_db
from app.services.clinical_validation_service import validate_ocr_text
from app.utils.timeutil import to_iso


class DocumentNotReadyError(Exception):
    """A doctor tried to verify a document before OCR and patient confirmation."""


def _now() -> str:
    return to_iso()


def _text_digest(text: str | None) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _json_load(value: Any, default: Any) -> Any:
    if value is None or value == "":
        return default

    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def _row_to_dict(row) -> dict[str, Any]:
    return dict(row)


def _current(rows) -> list[dict[str, Any]]:
    return [dict(row) for row in rows if not row["superseded_at"]]


def _superseded(rows) -> list[dict[str, Any]]:
    return [dict(row) for row in rows if row["superseded_at"]]


def document_workflow_status(document: dict[str, Any]) -> dict[str, Any]:
    """The five document states, kept separate (never one generic 'verified').

    uploaded -> ocr_processed -> patient_reviewed -> patient_confirmed -> doctor_verified
    A patient confirming the text is not a doctor's clinical verification.
    """
    review = document.get("doctor_review")
    if isinstance(review, str):
        review = _json_load(review, {})
    review = review or {}
    doctor_verified = bool(document.get("verified")) and not review.get("stale")
    return {
        "uploaded": {"done": True, "at": document.get("uploaded_at")},
        "ocr_processed": {
            "done": document.get("ocr_status") == "completed",
            "failed": document.get("ocr_status") == "failed",
            "at": document.get("ocr_updated_at"),
        },
        "patient_reviewed": {"done": document.get("patient_review_text") is not None, "at": None},
        "patient_confirmed": {
            "done": bool(document.get("patient_confirmed")),
            "at": document.get("patient_confirmed_at"),
        },
        "doctor_verified": {
            "done": doctor_verified,
            "at": review.get("reviewed_at") if doctor_verified else None,
            "doctor_id": review.get("doctor_id") if doctor_verified else None,
        },
    }


HISTORY_TABLES = {
    "medical_history": "medical_history",
    "surgery_history": "surgery_history",
    "medications": "medications",
    "allergies": "allergies",
}


def correct_history_entry(patient_id: str, kind: str, entry_id: int, new_text: str) -> dict[str, Any] | None:
    """Replace one history entry by superseding it: the old text and timestamps stay stored."""
    table = HISTORY_TABLES.get(kind)
    text = (new_text or "").strip()
    if table is None or not text:
        raise ValueError("A valid history category and non-empty text are required.")
    with get_db() as connection:
        old = connection.execute(
            f"SELECT id, category, superseded_at FROM {table} WHERE id = ? AND patient_id = ?", (entry_id, patient_id)
        ).fetchone()
        if old is None:
            return None
        if old["superseded_at"]:
            raise ValueError("This entry has already been corrected.")
        now = _now()
        cursor = connection.execute(
            f"INSERT INTO {table} (patient_id, text, recorded_at, source, category) VALUES (?, ?, ?, 'patient', ?)",
            (patient_id, text, now, old["category"]),
        )
        connection.execute(
            f"UPDATE {table} SET superseded_at = ?, superseded_by = ? WHERE id = ?", (now, cursor.lastrowid, entry_id)
        )
    return _build_patient_record(patient_id)


def _build_patient_record(patient_id: str) -> dict[str, Any] | None:
    with get_db() as connection:
        cursor = connection.cursor()

        patient = cursor.execute(
            """
            SELECT *
            FROM patients
            WHERE patient_id = ?
            """,
            (patient_id,),
        ).fetchone()

        if patient is None:
            return None

        medical_history_rows = cursor.execute(
            """
            SELECT id, text, recorded_at, source, category, superseded_at, superseded_by
            FROM medical_history
            WHERE patient_id = ?
            ORDER BY id ASC
            """,
            (patient_id,),
        ).fetchall()

        surgery_history_rows = cursor.execute(
            """
            SELECT id, text, recorded_at, source, category, superseded_at, superseded_by
            FROM surgery_history
            WHERE patient_id = ?
            ORDER BY id ASC
            """,
            (patient_id,),
        ).fetchall()

        medication_rows = cursor.execute(
            """
            SELECT id, text, recorded_at, source, category, superseded_at, superseded_by
            FROM medications
            WHERE patient_id = ?
            ORDER BY id ASC
            """,
            (patient_id,),
        ).fetchall()

        allergy_rows = cursor.execute(
            """
            SELECT id, text, recorded_at, source, category, superseded_at, superseded_by
            FROM allergies
            WHERE patient_id = ?
            ORDER BY id ASC
            """,
            (patient_id,),
        ).fetchall()

        document_rows = cursor.execute(
            """
            SELECT
                document_id,
                file_name,
                stored_file,
                content_type,
                file_size,
                document_type,
                uploaded_at,
                source,
                ocr_status,
                ocr_text,
                ocr_error,
                verified,
                clinical_validation,
                doctor_review,
                ocr_updated_at,
                validation_updated_at,
                patient_review_text,
                patient_confirmed,
                patient_confirmed_at
            FROM documents
            WHERE patient_id = ?
            ORDER BY uploaded_at ASC
            """,
            (patient_id,),
        ).fetchall()

        visit_rows = cursor.execute(
            """
            SELECT
                visit_id,
                patient_id,
                date,
                chief_complaint,
                answers,
                red_flags,
                doctor_assessment
            FROM visits
            WHERE patient_id = ?
            ORDER BY date ASC
            """,
            (patient_id,),
        ).fetchall()

    documents = []

    for row in document_rows:
        document = _row_to_dict(row)

        document["workflow_status"] = document_workflow_status(document)
        document["verified"] = bool(document["verified"])
        document["patient_confirmed"] = bool(document.get("patient_confirmed", 0))

        document["clinical_validation"] = _json_load(
            document["clinical_validation"],
            None,
        )

        document["doctor_review"] = _json_load(
            document["doctor_review"],
            None,
        )

        documents.append(document)

    visits = []

    for row in visit_rows:
        visit = _row_to_dict(row)

        visit["answers"] = _json_load(
            visit["answers"],
            {},
        )

        visit["red_flags"] = _json_load(
            visit["red_flags"],
            None,
        )

        visit["doctor_assessment"] = _json_load(
            visit["doctor_assessment"],
            {
                "diagnosis": None,
                "procedure": None,
                "treatment": None,
                "notes": None,
                "follow_up": None,
            },
        )

        visits.append(visit)

    return {
        "patient_id": patient["patient_id"],
        "identity": {
            "name": patient["name"],
            "age": patient["age"],
            "sex": patient["sex"],
        },
        "medical_history": _current(medical_history_rows),
        "surgery_history": _current(surgery_history_rows),
        "medications": _current(medication_rows),
        "allergies": _current(allergy_rows),
        # Earlier values replaced by a patient correction (kept, never deleted).
        "previous_values": {
            "medical_history": _superseded(medical_history_rows),
            "surgery_history": _superseded(surgery_history_rows),
            "medications": _superseded(medication_rows),
            "allergies": _superseded(allergy_rows),
        },
        "documents": documents,
        "visits": visits,
        "created_at": patient["created_at"],
        "updated_at": patient["updated_at"],
    }


def get_or_create_patient_record(
    patient_id: str,
    name: str | None = None,
    age: int | None = None,
    sex: str | None = None,
) -> dict[str, Any]:

    now = _now()

    with get_db() as connection:
        cursor = connection.cursor()

        existing = cursor.execute(
            """
            SELECT patient_id
            FROM patients
            WHERE patient_id = ?
            """,
            (patient_id,),
        ).fetchone()

        if existing is None:
            cursor.execute(
                """
                INSERT INTO patients (
                    patient_id,
                    name,
                    age,
                    sex,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    patient_id,
                    name,
                    age,
                    sex,
                    now,
                    now,
                ),
            )

        else:
            updates = []
            values = []

            if name is not None:
                updates.append("name = ?")
                values.append(name)

            if age is not None:
                updates.append("age = ?")
                values.append(age)

            if sex is not None:
                updates.append("sex = ?")
                values.append(sex)

            if updates:
                updates.append("updated_at = ?")
                values.append(now)
                values.append(patient_id)

                cursor.execute(
                    f"""
                    UPDATE patients
                    SET {", ".join(updates)}
                    WHERE patient_id = ?
                    """,
                    values,
                )

    return _build_patient_record(patient_id)


def get_patient_record(
    patient_id: str,
) -> dict[str, Any] | None:

    return _build_patient_record(patient_id)


def update_patient_identity(
    patient_id: str,
    name: str | None = None,
    age: int | None = None,
    sex: str | None = None,
) -> dict[str, Any] | None:

    with get_db() as connection:
        cursor = connection.cursor()

        existing = cursor.execute(
            """
            SELECT patient_id
            FROM patients
            WHERE patient_id = ?
            """,
            (patient_id,),
        ).fetchone()

        if existing is None:
            return None

        updates = []
        values = []

        if name is not None:
            updates.append("name = ?")
            values.append(name.strip())

        if age is not None:
            updates.append("age = ?")
            values.append(age)

        if sex is not None:
            updates.append("sex = ?")
            values.append(sex)

        if updates:
            updates.append("updated_at = ?")
            values.append(_now())
            values.append(patient_id)

            cursor.execute(
                f"""
                UPDATE patients
                SET {", ".join(updates)}
                WHERE patient_id = ?
                """,
                values,
            )

    return _build_patient_record(patient_id)


def add_medical_history(
    patient_id: str,
    history: str,
) -> dict[str, Any] | None:

    text = history.strip()

    if not text:
        return _build_patient_record(patient_id)

    with get_db() as connection:
        connection.execute(
            """
            INSERT INTO medical_history (
                patient_id,
                text,
                recorded_at,
                source
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                patient_id,
                text,
                _now(),
                "patient",
            ),
        )

    return _build_patient_record(patient_id)


def add_surgery_history(
    patient_id: str,
    text: str,
) -> dict[str, Any] | None:

    text = text.strip()

    if not text:
        return _build_patient_record(patient_id)

    with get_db() as connection:
        connection.execute(
            """
            INSERT INTO surgery_history (
                patient_id,
                text,
                recorded_at,
                source
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                patient_id,
                text,
                _now(),
                "patient",
            ),
        )

    return _build_patient_record(patient_id)


def add_medication(
    patient_id: str,
    text: str,
) -> dict[str, Any] | None:

    text = text.strip()

    if not text:
        return _build_patient_record(patient_id)

    with get_db() as connection:
        connection.execute(
            """
            INSERT INTO medications (
                patient_id,
                text,
                recorded_at,
                source
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                patient_id,
                text,
                _now(),
                "patient",
            ),
        )

    return _build_patient_record(patient_id)


def add_allergy(
    patient_id: str,
    text: str,
) -> dict[str, Any] | None:

    text = text.strip()

    if not text:
        return _build_patient_record(patient_id)

    with get_db() as connection:
        connection.execute(
            """
            INSERT INTO allergies (
                patient_id,
                text,
                recorded_at,
                source
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                patient_id,
                text,
                _now(),
                "patient",
            ),
        )

    return _build_patient_record(patient_id)


def add_visit(
    patient_id: str,
    visit_id: str,
    date: str,
    chief_complaint: str | None = None,
    answers: dict[str, Any] | None = None,
    red_flags: Any = None,
) -> dict[str, Any] | None:

    with get_db() as connection:
        connection.execute(
            """
            INSERT OR REPLACE INTO visits (
                visit_id,
                patient_id,
                date,
                chief_complaint,
                answers,
                red_flags,
                doctor_assessment
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                visit_id,
                patient_id,
                date,
                chief_complaint,
                json.dumps(
                    answers or {},
                    ensure_ascii=False,
                ),
                json.dumps(
                    red_flags,
                    ensure_ascii=False,
                )
                if red_flags is not None
                else None,
                json.dumps(
                    {
                        "diagnosis": None,
                        "procedure": None,
                        "treatment": None,
                        "notes": None,
                        "follow_up": None,
                    },
                    ensure_ascii=False,
                ),
            ),
        )

    return _build_patient_record(patient_id)


def add_document(
    patient_id: str,
    document: dict[str, Any],
) -> dict[str, Any] | None:

    with get_db() as connection:
        connection.execute(
            """
            INSERT OR REPLACE INTO documents (
                document_id,
                patient_id,
                file_name,
                stored_file,
                content_type,
                file_size,
                document_type,
                uploaded_at,
                source,
                ocr_status,
                ocr_text,
                ocr_error,
                verified,
                clinical_validation,
                doctor_review,
                ocr_updated_at,
                validation_updated_at,
                patient_review_text,
                patient_confirmed,
                patient_confirmed_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                document["document_id"],
                patient_id,
                document.get("file_name", ""),
                document.get("stored_file", ""),
                document.get("content_type"),
                document.get("file_size"),
                document.get("document_type"),
                document.get("uploaded_at", _now()),
                document.get("source"),
                document.get("ocr_status"),
                document.get("ocr_text"),
                document.get("ocr_error"),
                1 if document.get("verified", False) else 0,
                json.dumps(
                    document.get("clinical_validation"),
                    ensure_ascii=False,
                )
                if document.get("clinical_validation") is not None
                else None,
                json.dumps(
                    document.get("doctor_review"),
                    ensure_ascii=False,
                )
                if document.get("doctor_review") is not None
                else None,
                document.get("ocr_updated_at"),
                document.get("validation_updated_at"),
                document.get("patient_review_text"),
                1 if document.get("patient_confirmed", False) else 0,
                document.get("patient_confirmed_at"),
            ),
        )

    return _build_patient_record(patient_id)


def review_patient_document(
    patient_id: str,
    document_id: str,
    review_text: str,
    confirmed: bool,
) -> dict[str, Any] | None:
    """Store the patient-reviewed text separately from the raw OCR text.

    * ``ocr_text`` (raw OCR output) is never touched here.
    * Any change to the reviewed text, or withdrawing confirmation, clears a
      previous doctor verification: a doctor verifies the *patient-confirmed*
      version, so a different version needs a fresh verification.
    * When confirming, clinical-validation warnings are recomputed on the
      confirmed text so the doctor reviews warnings for that exact version.
    """
    with get_db() as connection:
        cursor = connection.cursor()
        existing = cursor.execute(
            """SELECT patient_review_text, patient_confirmed, verified, clinical_validation,
                      doctor_review
               FROM documents WHERE document_id = ? AND patient_id = ?""",
            (document_id, patient_id),
        ).fetchone()
        if existing is None:
            return None

        text_changed = (existing["patient_review_text"] or "") != review_text
        was_confirmed = bool(existing["patient_confirmed"])
        reset_verification = bool(existing["verified"]) and (
            text_changed or (was_confirmed and not confirmed)
        )

        clinical_validation = existing["clinical_validation"]
        if confirmed and (text_changed or not was_confirmed):
            validation = validate_ocr_text(review_text)
            validation["validated_text"] = "patient_confirmed"
            clinical_validation = json.dumps(validation, ensure_ascii=False)

        doctor_review = existing["doctor_review"]
        if reset_verification and doctor_review:
            review = _json_load(doctor_review, {}) or {}
            review["stale"] = True
            doctor_review = json.dumps(review, ensure_ascii=False)

        cursor.execute(
            """UPDATE documents
               SET patient_review_text = ?, patient_confirmed = ?, patient_confirmed_at = ?,
                   verified = ?, clinical_validation = ?, doctor_review = ?,
                   validation_updated_at = ?
               WHERE document_id = ? AND patient_id = ?""",
            (
                review_text,
                1 if confirmed else 0,
                _now() if confirmed else None,
                0 if reset_verification else (1 if existing["verified"] else 0),
                clinical_validation,
                doctor_review,
                _now(),
                document_id,
                patient_id,
            ),
        )
    return _build_patient_record(patient_id)


def update_document_ocr(
    patient_id: str,
    document_id: str,
    ocr_text: str,
    ocr_status: str,
    ocr_error: str | None = None,
) -> dict[str, Any] | None:

    with get_db() as connection:
        cursor = connection.cursor()

        cursor.execute(
            """
            UPDATE documents
            SET
                ocr_text = ?,
                ocr_status = ?,
                ocr_error = ?,
                ocr_updated_at = ?
            WHERE
                document_id = ?
                AND patient_id = ?
            """,
            (
                ocr_text,
                ocr_status,
                ocr_error,
                _now(),
                document_id,
                patient_id,
            ),
        )

    return _build_patient_record(patient_id)


def update_document_validation(
    patient_id: str,
    document_id: str,
    clinical_validation: dict[str, Any],
) -> dict[str, Any] | None:

    with get_db() as connection:
        connection.execute(
            """
            UPDATE documents
            SET
                clinical_validation = ?,
                verified = 0,
                validation_updated_at = ?
            WHERE
                document_id = ?
                AND patient_id = ?
            """,
            (
                json.dumps(
                    clinical_validation,
                    ensure_ascii=False,
                ),
                _now(),
                document_id,
                patient_id,
            ),
        )

    return _build_patient_record(patient_id)


def review_document(
    patient_id: str,
    document_id: str,
    doctor_id: str,
    verified: bool,
    notes: str | None = None,
) -> dict[str, Any] | None:

    with get_db() as connection:
        cursor = connection.cursor()

        row = cursor.execute(
            """
            SELECT clinical_validation, ocr_status, patient_confirmed, patient_review_text
            FROM documents
            WHERE
                document_id = ?
                AND patient_id = ?
            """,
            (
                document_id,
                patient_id,
            ),
        ).fetchone()

        if row is None:
            return None

        if verified:
            if row["ocr_status"] != "completed":
                raise DocumentNotReadyError(
                    "OCR has not completed for this document, so it cannot be verified."
                )
            if not row["patient_confirmed"] or not (row["patient_review_text"] or "").strip():
                raise DocumentNotReadyError(
                    "The patient has not confirmed the extracted text, so it cannot be verified."
                )

        clinical_validation = _json_load(
            row["clinical_validation"],
            None,
        )

        if verified and clinical_validation:
            warnings = clinical_validation.get(
                "warnings",
                [],
            )

            for warning in warnings:
                warning["verified"] = True

            clinical_validation["warnings"] = warnings
            clinical_validation["requires_doctor_verification"] = False
            clinical_validation["status"] = "verified"

        doctor_review = {
            "doctor_id": doctor_id,
            "verified": verified,
            "notes": notes,
            "reviewed_at": _now(),
            # Binds the verification to the exact patient-confirmed text.
            "reviewed_text_sha256": _text_digest(row["patient_review_text"]) if verified else None,
        }

        cursor.execute(
            """
            UPDATE documents
            SET
                verified = ?,
                doctor_review = ?,
                clinical_validation = ?
            WHERE
                document_id = ?
                AND patient_id = ?
            """,
            (
                1 if verified else 0,
                json.dumps(
                    doctor_review,
                    ensure_ascii=False,
                ),
                json.dumps(
                    clinical_validation,
                    ensure_ascii=False,
                )
                if clinical_validation is not None
                else None,
                document_id,
                patient_id,
            ),
        )

    return _build_patient_record(patient_id)


def save_doctor_assessment(
    patient_id: str,
    session_id: str,
    chief_complaint: str | None,
    answers: dict[str, Any],
    red_flags: Any,
    assessment: dict[str, Any],
    doctor_id: str,
) -> dict[str, Any] | None:

    with get_db() as connection:
        cursor = connection.cursor()

        existing_visit = cursor.execute(
            """
            SELECT visit_id
            FROM visits
            WHERE
                visit_id = ?
                AND patient_id = ?
            """,
            (
                session_id,
                patient_id,
            ),
        ).fetchone()

        doctor_assessment = {
            "diagnosis": assessment.get("diagnosis"),
            "procedure": assessment.get("procedure"),
            "treatment": assessment.get("treatment"),
            "notes": assessment.get("notes"),
            "follow_up": assessment.get("follow_up"),
            "doctor_id": doctor_id,
            "recorded_at": _now(),
        }

        if existing_visit is None:
            cursor.execute(
                """
                INSERT INTO visits (
                    visit_id,
                    patient_id,
                    date,
                    chief_complaint,
                    answers,
                    red_flags,
                    doctor_assessment
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    patient_id,
                    _now(),
                    chief_complaint,
                    json.dumps(
                        answers or {},
                        ensure_ascii=False,
                    ),
                    json.dumps(
                        red_flags,
                        ensure_ascii=False,
                    )
                    if red_flags is not None
                    else None,
                    json.dumps(
                        doctor_assessment,
                        ensure_ascii=False,
                    ),
                ),
            )

        else:
            cursor.execute(
                """
                UPDATE visits
                SET
                    doctor_assessment = ?
                WHERE
                    visit_id = ?
                    AND patient_id = ?
                """,
                (
                    json.dumps(
                        doctor_assessment,
                        ensure_ascii=False,
                    ),
                    session_id,
                    patient_id,
                ),
            )

    return _build_patient_record(patient_id)