"""MediKiosk patient session service (SQLite-backed).

Session lifecycle::

    created -> consented -> interview_started -> interview_in_progress
        -> history_completed        (saved; NOT yet sent to a doctor)
        -> waiting                  (patient explicitly submitted to a doctor)
        -> in_review -> reviewed

Rules enforced here (not only in the API layer):

* A session can only move forward. ``complete_session``, ``grant_consent``
  and ``update_session`` can never revert a completed or submitted case.
* Once a history is completed its answers are frozen; edits are rejected with
  ``SessionStateError`` (HTTP 409 at the API layer).
* OPD submission needs a doctor from the authoritative doctor registry.
* Every session is stored in the ``sessions`` table, so interview progress,
  completed histories and the doctor queue survive a backend restart.
"""

import json
from typing import Any
from uuid import uuid4

from app.database import get_db
from app.services.doctor_registry import canonical_doctor_id
from app.utils.timeutil import to_iso

PRE_COMPLETION_STATES = {
    "created",
    "consented",
    "interview_started",
    "interview_in_progress",
}
HISTORY_COMPLETED = "history_completed"
OPD_STATES = {"waiting", "in_review", "reviewed"}

# Doctor review workflow: current status -> statuses it may move to.
REVIEW_TRANSITIONS = {
    "waiting": {"in_review", "reviewed"},
    "in_review": {"reviewed"},
    "reviewed": set(),
}


class SessionStateError(Exception):
    """Raised when an operation is not allowed in the session's current state."""


class InvalidDoctorError(ValueError):
    """Raised when a doctor ID is not in the active-doctor registry."""


# ------------------------------------------------------------------
# Storage helpers
# ------------------------------------------------------------------

def _load(connection, session_id: str) -> dict[str, Any] | None:
    row = connection.execute(
        "SELECT data FROM sessions WHERE session_id = ?", (session_id,)
    ).fetchone()
    if row is None:
        return None
    try:
        return json.loads(row["data"])
    except (TypeError, json.JSONDecodeError):
        return None


def _save(connection, session: dict[str, Any]) -> None:
    now = to_iso()
    connection.execute(
        """INSERT INTO sessions
           (session_id, patient_id, doctor_id, status, data, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(session_id) DO UPDATE SET
             patient_id = excluded.patient_id,
             doctor_id = excluded.doctor_id,
             status = excluded.status,
             data = excluded.data,
             updated_at = excluded.updated_at""",
        (
            session["session_id"],
            session.get("patient_id"),
            session.get("doctor_id"),
            session.get("status", "created"),
            json.dumps(session, ensure_ascii=False),
            session.get("started_at") or now,
            now,
        ),
    )


def _begin(connection) -> None:
    connection.execute("BEGIN IMMEDIATE")


def _session_from_intake(intake: dict[str, Any]) -> dict[str, Any]:
    """Rebuild a session from a persisted history intake (legacy/fallback)."""
    submitted = intake.get("status") == "submitted_to_opd"
    return {
        "session_id": intake["intake_id"],
        "patient_id": intake["patient_id"],
        "doctor_id": intake.get("selected_doctor_id") if submitted else None,
        "language": "English",
        "patient": intake.get("patient_snapshot") or {},
        "chief_complaint": intake.get("chief_complaint"),
        "answers": intake.get("answers") or {},
        "red_flags": intake.get("red_flags"),
        "status": (intake.get("opd_status") or "waiting") if submitted else HISTORY_COMPLETED,
        "started_at": intake.get("created_at"),
        "completed_at": intake.get("completed_at"),
        "opd_submitted_at": intake.get("submitted_at") if submitted else None,
        "reviewed_at": None,
        "consent": {"granted": True, "purposes": ["patient_history_intake"]},
    }


# ------------------------------------------------------------------
# Create / read
# ------------------------------------------------------------------

def create_session(language: str = "English", patient_id: str | None = None) -> dict[str, Any]:
    session = {
        "session_id": str(uuid4()),
        "patient_id": patient_id,
        "doctor_id": None,
        "language": language,
        "consent": {"granted": False, "purposes": []},
        "patient": {"name": None, "age": None, "sex": None},
        "chief_complaint": None,
        "answers": {},
        "status": "created",
        "started_at": to_iso(),
        "completed_at": None,
        "reviewed_at": None,
    }
    with get_db() as connection:
        _save(connection, session)
    return session


def get_session(session_id: str) -> dict[str, Any] | None:
    with get_db() as connection:
        session = _load(connection, session_id)
    if session is not None:
        return session
    # Fall back to the durable history-intake record (e.g. a database created
    # before sessions were persisted) and re-hydrate it.
    from app.services.history_intake_service import get_history_intake_by_id

    intake = get_history_intake_by_id(session_id)
    if intake is None:
        return None
    rebuilt = _session_from_intake(intake)
    with get_db() as connection:
        _begin(connection)
        existing = _load(connection, session_id)
        if existing is not None:
            return existing
        _save(connection, rebuilt)
    return rebuilt


# ------------------------------------------------------------------
# Interview-phase mutations (never revert later states)
# ------------------------------------------------------------------

def grant_consent(session_id: str, purposes: list[str]) -> dict[str, Any] | None:
    with get_db() as connection:
        _begin(connection)
        session = _load(connection, session_id)
        if session is None:
            return None
        if session["status"] == "created":
            session["consent"] = {
                "granted": True,
                "purposes": purposes,
                "granted_at": to_iso(),
            }
            session["status"] = "consented"
            _save(connection, session)
        # In any later state consent is already on record; the status is
        # never moved backwards.
        return session


def update_patient(
    session_id: str,
    name: str | None = None,
    age: int | None = None,
    sex: str | None = None,
) -> dict[str, Any] | None:
    with get_db() as connection:
        _begin(connection)
        session = _load(connection, session_id)
        if session is None:
            return None
        if session["status"] not in PRE_COMPLETION_STATES:
            raise SessionStateError("This history is already completed and can no longer be edited.")
        patient = session.setdefault("patient", {})
        if name is not None:
            patient["name"] = name.strip()
        if age is not None:
            patient["age"] = age
        if sex is not None:
            patient["sex"] = sex
        _save(connection, session)
        return session


def update_session(
    session_id: str,
    chief_complaint: str | None = None,
    field: str | None = None,
    answer: Any = None,
) -> dict[str, Any] | None:
    with get_db() as connection:
        _begin(connection)
        session = _load(connection, session_id)
        if session is None:
            return None
        if session["status"] not in PRE_COMPLETION_STATES:
            raise SessionStateError("This history is already completed and can no longer be edited.")

        if chief_complaint is not None:
            session["chief_complaint"] = chief_complaint.strip()
            if session["status"] == "consented":
                session["status"] = "interview_started"

        if field is not None and field.strip():
            session.setdefault("answers", {})[field] = answer
            session["status"] = "interview_in_progress"

        _save(connection, session)
        return session


def complete_session(session_id: str) -> dict[str, Any] | None:
    """Mark the interview completed.

    Completion records the intake only; the patient must separately choose a
    doctor and submit the case. Idempotent for ``history_completed``; rejected
    for any submitted (OPD) state so a queued case can never be reverted.
    """
    with get_db() as connection:
        _begin(connection)
        session = _load(connection, session_id)
        if session is None:
            return None
        if session["status"] == HISTORY_COMPLETED:
            return session
        if session["status"] not in PRE_COMPLETION_STATES:
            raise SessionStateError("This case has already been submitted to OPD.")
        session["status"] = HISTORY_COMPLETED
        session["completed_at"] = to_iso()
        _save(connection, session)
        return session


def attach_red_flags(session_id: str, red_flags: Any) -> dict[str, Any] | None:
    with get_db() as connection:
        _begin(connection)
        session = _load(connection, session_id)
        if session is None:
            return None
        session["red_flags"] = red_flags
        _save(connection, session)
        return session


# ------------------------------------------------------------------
# OPD submission and doctor workflow
# ------------------------------------------------------------------

def submit_session_to_opd(session_id: str, doctor_id: str) -> dict[str, Any] | None:
    """Explicitly submit a completed intake to one registered, active doctor."""
    registered = canonical_doctor_id(doctor_id)
    if registered is None:
        raise InvalidDoctorError("The selected doctor is not available.")
    with get_db() as connection:
        _begin(connection)
        session = _load(connection, session_id)
        if session is None:
            return None
        status = session.get("status")
        if status == HISTORY_COMPLETED:
            session["doctor_id"] = registered
            session["status"] = "waiting"
            session["opd_submitted_at"] = to_iso()
            _save(connection, session)
        elif status in OPD_STATES:
            if session.get("doctor_id") != registered:
                raise SessionStateError("This case has already been submitted to another doctor.")
        else:
            raise SessionStateError("Complete the patient history before submitting an OPD case.")
        return session


def update_review_status(session_id: str, status: str) -> dict[str, Any] | None:
    """Move a submitted case through waiting -> in_review -> reviewed."""
    if status not in REVIEW_TRANSITIONS:
        raise ValueError(f"Invalid review status: {status}")
    with get_db() as connection:
        _begin(connection)
        session = _load(connection, session_id)
        if session is None:
            return None
        current = session.get("status")
        if current not in OPD_STATES:
            raise SessionStateError("Only a submitted OPD case can change review status.")
        if status != current and status not in REVIEW_TRANSITIONS[current]:
            raise SessionStateError(f"A case that is {current} cannot move to {status}.")
        if status != current:
            session["status"] = status
            if status == "reviewed":
                session["reviewed_at"] = to_iso()
            _save(connection, session)
        return session


def get_completed_sessions(doctor_id: str | None = None) -> list[dict[str, Any]]:
    """Return submitted cases, filtered to one doctor when supplied.

    Persisted history intakes that are submitted to the doctor but missing from
    the sessions table are re-hydrated first, so a submitted case can never
    silently disappear from the queue.
    """
    if doctor_id is not None:
        from app.services.history_intake_service import list_submitted_history_intakes_for_doctor

        for intake in list_submitted_history_intakes_for_doctor(doctor_id):
            get_session(intake["intake_id"])

    with get_db() as connection:
        if doctor_id is not None:
            rows = connection.execute(
                "SELECT data FROM sessions WHERE doctor_id = ? AND status IN ('waiting','in_review','reviewed')",
                (doctor_id,),
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT data FROM sessions WHERE status IN ('waiting','in_review','reviewed')"
            ).fetchall()
    cases = []
    for row in rows:
        try:
            cases.append(json.loads(row["data"]))
        except (TypeError, json.JSONDecodeError):
            continue
    cases.sort(
        key=lambda s: s.get("opd_submitted_at") or s.get("completed_at") or "",
        reverse=True,
    )
    return cases
