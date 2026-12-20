import json
from typing import Any

from app.database import get_db
from app.utils.timeutil import to_iso


def _now() -> str:
    return to_iso()


def save_completed_history_intake(session: dict[str, Any], red_flags: Any = None) -> dict[str, Any]:
    snapshot = session.get("patient") or {}
    with get_db() as connection:
        # history_intakes.patient_id is a foreign key; make sure the patient
        # row exists (the record may not have been created yet).
        connection.execute(
            """INSERT OR IGNORE INTO patients (patient_id, name, age, sex, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                session["patient_id"],
                snapshot.get("name"),
                snapshot.get("age"),
                snapshot.get("sex"),
                _now(),
                _now(),
            ),
        )
        connection.execute(
            """INSERT INTO history_intakes
               (intake_id, patient_id, created_at, completed_at, patient_snapshot,
                chief_complaint, answers, red_flags, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'history_completed')
               ON CONFLICT(intake_id) DO UPDATE SET
                 completed_at = excluded.completed_at,
                 patient_snapshot = excluded.patient_snapshot,
                 chief_complaint = excluded.chief_complaint,
                 answers = excluded.answers,
                 red_flags = excluded.red_flags
               WHERE history_intakes.status = 'history_completed'""",
            (
                session["session_id"],
                session["patient_id"],
                session.get("started_at") or _now(),
                session.get("completed_at") or _now(),
                json.dumps(session.get("patient") or {}, ensure_ascii=False),
                session.get("chief_complaint"),
                json.dumps(session.get("answers") or {}, ensure_ascii=False),
                json.dumps(red_flags, ensure_ascii=False) if red_flags is not None else None,
            ),
        )
    return get_history_intake(session["session_id"], session["patient_id"])


def get_history_intake(intake_id: str, patient_id: str) -> dict[str, Any] | None:
    with get_db() as connection:
        row = connection.execute(
            "SELECT * FROM history_intakes WHERE intake_id = ? AND patient_id = ?",
            (intake_id, patient_id),
        ).fetchone()
    if row is None:
        return None
    result = dict(row)
    for field, default in (("patient_snapshot", {}), ("answers", {}), ("red_flags", None)):
        try:
            result[field] = json.loads(result[field]) if result.get(field) else default
        except (TypeError, json.JSONDecodeError):
            result[field] = default
    return result


def get_history_intake_by_id(intake_id: str) -> dict[str, Any] | None:
    """Internal lookup without a patient filter. Callers must authorise access."""
    with get_db() as connection:
        row = connection.execute(
            "SELECT * FROM history_intakes WHERE intake_id = ?", (intake_id,)
        ).fetchone()
    if row is None:
        return None
    result = dict(row)
    for field, default in (("patient_snapshot", {}), ("answers", {}), ("red_flags", None)):
        try:
            result[field] = json.loads(result[field]) if result.get(field) else default
        except (TypeError, json.JSONDecodeError):
            result[field] = default
    return result


def list_patient_history_intakes(patient_id: str) -> list[dict[str, Any]]:
    with get_db() as connection:
        rows = connection.execute(
            """SELECT intake_id, patient_id, created_at, completed_at, patient_snapshot,
                      chief_complaint, answers, red_flags, status, selected_doctor_id, submitted_at
               FROM history_intakes WHERE patient_id = ? ORDER BY completed_at DESC""",
            (patient_id,),
        ).fetchall()
    results = []
    for row in rows:
        item = dict(row)
        for field, default in (("patient_snapshot", {}), ("answers", {}), ("red_flags", None)):
            try:
                item[field] = json.loads(item[field]) if item.get(field) else default
            except (TypeError, json.JSONDecodeError):
                item[field] = default
        results.append(item)
    return results


def list_submitted_history_intakes_for_doctor(doctor_id: str) -> list[dict[str, Any]]:
    with get_db() as connection:
        rows = connection.execute(
            """SELECT intake_id, patient_id, created_at, completed_at, patient_snapshot,
                      chief_complaint, answers, red_flags, status, selected_doctor_id, submitted_at, opd_status
               FROM history_intakes
               WHERE status = 'submitted_to_opd' AND selected_doctor_id = ?
               ORDER BY submitted_at DESC""",
            (doctor_id,),
        ).fetchall()
    results = []
    for row in rows:
        item = dict(row)
        for field, default in (("patient_snapshot", {}), ("answers", {}), ("red_flags", None)):
            try:
                item[field] = json.loads(item[field]) if item.get(field) else default
            except (TypeError, json.JSONDecodeError):
                item[field] = default
        results.append(item)
    return results


def update_history_intake_opd_status(intake_id: str, doctor_id: str, status: str) -> None:
    if status not in {"waiting", "in_review", "reviewed"}:
        raise ValueError("Invalid OPD status.")
    with get_db() as connection:
        connection.execute(
            "UPDATE history_intakes SET opd_status = ? WHERE intake_id = ? AND selected_doctor_id = ? AND status = 'submitted_to_opd'",
            (status, intake_id, doctor_id),
        )


def submit_history_intake_record(
    intake_id: str,
    patient_id: str,
    doctor_id: str,
    chief_complaint: str | None,
    answers: dict[str, Any],
    red_flags: Any,
    submitted_at: str,
) -> bool:
    """Atomically claim a completed history and create its first OPD visit row."""
    with get_db() as connection:
        cursor = connection.execute(
            """UPDATE history_intakes
               SET status = 'submitted_to_opd', selected_doctor_id = ?, submitted_at = ?, opd_status = 'waiting'
               WHERE intake_id = ? AND patient_id = ? AND status = 'history_completed'""",
            (doctor_id, submitted_at, intake_id, patient_id),
        )
        if cursor.rowcount != 1:
            return False
        connection.execute(
            """INSERT INTO visits
               (visit_id, patient_id, date, chief_complaint, answers, red_flags, doctor_assessment)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(visit_id) DO NOTHING""",
            (
                intake_id,
                patient_id,
                submitted_at,
                chief_complaint,
                json.dumps(answers or {}, ensure_ascii=False),
                json.dumps(red_flags, ensure_ascii=False) if red_flags is not None else None,
                json.dumps({
                    "diagnosis": None,
                    "procedure": None,
                    "treatment": None,
                    "notes": None,
                    "follow_up": None,
                }, ensure_ascii=False),
            ),
        )
    return True
