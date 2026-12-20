import json
from datetime import datetime, timedelta
from uuid import uuid4
from typing import Any

from app.database import get_db
from app.utils.timeutil import is_expired, to_iso, utcnow

import os

ACCESS_CATEGORIES = ("medical_history", "surgery_history", "family_history", "personal_history", "medications", "allergies", "documents", "previous_visits")


def _access_window() -> timedelta:
    """Configured access policy: MEDIKIOSK_ACCESS_WINDOW_MINUTES (default 30, clamped 1-1440)."""
    try:
        minutes = float(os.getenv("MEDIKIOSK_ACCESS_WINDOW_MINUTES", "30"))
    except ValueError:
        minutes = 30.0
    return timedelta(minutes=min(max(minutes, 1.0), 1440.0))


ACCESS_WINDOW = _access_window()


def normalize_categories(categories: list[str] | None) -> list[str]:
    if categories is None:
        return list(ACCESS_CATEGORIES)
    cleaned = list(dict.fromkeys(str(c).strip() for c in categories if str(c).strip()))
    invalid = [c for c in cleaned if c not in ACCESS_CATEGORIES]
    if invalid or not cleaned:
        raise ValueError("Select at least one valid category of historical information.")
    return cleaned


def _now() -> datetime:
    return utcnow()


def _iso(value: datetime | None = None) -> str:
    return to_iso(value)


def record_audit(actor_role: str, actor_id: str, action: str, resource_type: str,
                 resource_id: str | None = None, patient_id: str | None = None,
                 details: dict[str, Any] | None = None) -> None:
    with get_db() as connection:
        connection.execute(
            """INSERT INTO audit_events
               (event_id, actor_role, actor_id, action, resource_type, resource_id,
                patient_id, occurred_at, details)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (str(uuid4()), actor_role, actor_id, action, resource_type, resource_id,
             patient_id, _iso(), json.dumps(details or {}, ensure_ascii=False)),
        )


def create_access_request(patient_id: str, doctor_id: str, visit_id: str, reason: str | None = None,
                          categories: list[str] | None = None) -> dict[str, Any]:
    now = _iso()
    cats = normalize_categories(categories)
    reason = (reason or "").strip()[:1000] or None
    with get_db() as connection:
        patient = connection.execute(
            "SELECT patient_id FROM patients WHERE patient_id = ?", (patient_id,)
        ).fetchone()
        if patient is None:
            raise ValueError("Patient record not found.")
        existing = connection.execute(
            """SELECT * FROM history_access_requests
               WHERE patient_id = ? AND doctor_id = ? AND visit_id = ?
                 AND status = 'pending'""",
            (patient_id, doctor_id, visit_id),
        ).fetchone()
        if existing:
            return _public_request(dict(existing))
        request_id = str(uuid4())
        connection.execute(
            """INSERT INTO history_access_requests
               (request_id, patient_id, doctor_id, visit_id, scope, status, requested_at, reason, categories)
               VALUES (?, ?, ?, ?, 'patient_history_for_case', 'pending', ?, ?, ?)""",
            (request_id, patient_id, doctor_id, visit_id, now, reason, json.dumps(cats)),
        )
        row = connection.execute(
            "SELECT * FROM history_access_requests WHERE request_id = ?", (request_id,)
        ).fetchone()
    record_audit("doctor", doctor_id, "history_access_requested", "history_access_request",
                 request_id, patient_id, {"visit_id": visit_id, "scope": "patient_history_for_case", "categories": cats})
    return _public_request(dict(row))


def _public_request(item: dict[str, Any]) -> dict[str, Any]:
    try:
        item["categories"] = json.loads(item.get("categories") or "null") or list(ACCESS_CATEGORIES)
    except (TypeError, json.JSONDecodeError):
        item["categories"] = list(ACCESS_CATEGORIES)
    return item


def list_patient_requests(patient_id: str) -> list[dict[str, Any]]:
    with get_db() as connection:
        rows = connection.execute(
            """SELECT r.request_id, r.patient_id, r.doctor_id, d.name AS doctor_name, r.visit_id, r.scope, r.status,
                      r.requested_at, r.decided_at, r.expires_at, r.reason, r.categories, r.withdrawn_at
               FROM history_access_requests r LEFT JOIN doctors d ON d.doctor_id = r.doctor_id
               WHERE r.patient_id = ?
               ORDER BY r.requested_at DESC""",
            (patient_id,),
        ).fetchall()
    results = [_public_request(dict(row)) for row in rows]
    now = _now()
    for item in results:
        item["status"] = effective_status(item, now)
    return results


def list_doctor_requests(doctor_id: str) -> list[dict[str, Any]]:
    """A doctor's own access requests (no patient data; status only)."""
    with get_db() as connection:
        rows = connection.execute(
            """SELECT request_id, patient_id, visit_id, status, requested_at, decided_at, expires_at, reason, categories, withdrawn_at
               FROM history_access_requests WHERE doctor_id = ? ORDER BY requested_at DESC""",
            (doctor_id,),
        ).fetchall()
    now = _now()
    results = [_public_request(dict(row)) for row in rows]
    for item in results:
        item["status"] = effective_status(item, now)
    return results


def effective_status(request_row: dict[str, Any], now: datetime | None = None) -> str:
    """Status as seen by callers: an approved request past its expiry is 'expired'."""
    status = request_row.get("status")
    if status == "approved" and is_expired(request_row.get("expires_at"), now):
        return "expired"
    return status


def decide_access_request(patient_id: str, request_id: str, decision: str) -> dict[str, Any] | None:
    if decision not in {"approved", "declined"}:
        raise ValueError("Decision must be approved or declined.")
    now = _now()
    expires_at = _iso(now + _access_window()) if decision == "approved" else None
    with get_db() as connection:
        row = connection.execute(
            """SELECT * FROM history_access_requests
               WHERE request_id = ? AND patient_id = ?""",
            (request_id, patient_id),
        ).fetchone()
        if row is None:
            return None
        if row["status"] != "pending":
            raise ValueError("This access request has already been decided.")
        cursor = connection.execute(
            """UPDATE history_access_requests
               SET status = ?, decided_at = ?, expires_at = ?
               WHERE request_id = ? AND patient_id = ? AND status = 'pending'""",
            (decision, _iso(now), expires_at, request_id, patient_id),
        )
        if cursor.rowcount != 1:
            raise ValueError("This access request has already been decided.")
        updated = connection.execute(
            "SELECT * FROM history_access_requests WHERE request_id = ?", (request_id,)
        ).fetchone()
    record_audit("patient", patient_id, f"history_access_{decision}", "history_access_request",
                 request_id, patient_id, {"doctor_id": row["doctor_id"], "visit_id": row["visit_id"]})
    return dict(updated)


def withdraw_access(patient_id: str, request_id: str) -> dict[str, Any] | None:
    """Patient withdraws an approved request. Access stops immediately (status is checked on every read)."""
    now = _now()
    with get_db() as connection:
        row = connection.execute(
            "SELECT * FROM history_access_requests WHERE request_id = ? AND patient_id = ?", (request_id, patient_id)
        ).fetchone()
        if row is None:
            return None
        if row["status"] != "approved" or is_expired(row["expires_at"], now):
            raise ValueError("Only an active approved access can be withdrawn.")
        cursor = connection.execute(
            """UPDATE history_access_requests SET status = 'withdrawn', withdrawn_at = ?
               WHERE request_id = ? AND patient_id = ? AND status = 'approved'""",
            (_iso(now), request_id, patient_id),
        )
        if cursor.rowcount != 1:
            raise ValueError("Only an active approved access can be withdrawn.")
        updated = connection.execute("SELECT * FROM history_access_requests WHERE request_id = ?", (request_id,)).fetchone()
    record_audit("patient", patient_id, "history_access_withdrawn", "history_access_request", request_id, patient_id,
                 {"doctor_id": row["doctor_id"], "visit_id": row["visit_id"]})
    return _public_request(dict(updated))


def granted_categories(patient_id: str, doctor_id: str, visit_id: str, now: datetime | None = None) -> list[str]:
    """Union of the categories of every approved, unexpired, un-withdrawn request for this exact case."""
    now = now or _now()
    with get_db() as connection:
        rows = connection.execute(
            """SELECT expires_at, categories FROM history_access_requests
               WHERE patient_id = ? AND doctor_id = ? AND visit_id = ? AND status = 'approved'""",
            (patient_id, doctor_id, visit_id),
        ).fetchall()
    granted: list[str] = []
    for row in rows:
        if is_expired(row["expires_at"], now):
            continue
        try:
            cats = json.loads(row["categories"] or "null") or list(ACCESS_CATEGORIES)
        except (TypeError, json.JSONDecodeError):
            cats = list(ACCESS_CATEGORIES)
        granted.extend(c for c in cats if c not in granted)
    return granted


def has_valid_access(
    patient_id: str,
    doctor_id: str,
    visit_id: str,
    now: datetime | None = None,
) -> bool:
    """True only for an approved, unexpired request for this exact patient/doctor/case.

    Expiry is evaluated on parsed, timezone-aware datetimes (not string
    comparison). A request expiring exactly at ``now`` is already expired.
    """
    now = now or _now()
    with get_db() as connection:
        rows = connection.execute(
            """SELECT expires_at FROM history_access_requests
               WHERE patient_id = ? AND doctor_id = ? AND visit_id = ?
                 AND status = 'approved'""",
            (patient_id, doctor_id, visit_id),
        ).fetchall()
    return any(not is_expired(row["expires_at"], now) for row in rows)


def latest_valid_expiry(
    patient_id: str, doctor_id: str, visit_id: str, now: datetime | None = None
) -> str | None:
    now = now or _now()
    with get_db() as connection:
        rows = connection.execute(
            """SELECT expires_at FROM history_access_requests
               WHERE patient_id = ? AND doctor_id = ? AND visit_id = ?
                 AND status = 'approved'""",
            (patient_id, doctor_id, visit_id),
        ).fetchall()
    from app.utils.timeutil import parse_utc

    valid = [
        (parse_utc(row["expires_at"]), row["expires_at"])
        for row in rows
        if not is_expired(row["expires_at"], now)
    ]
    return max(valid, key=lambda item: item[0])[1] if valid else None


def get_latest_request(patient_id: str, doctor_id: str, visit_id: str) -> dict[str, Any] | None:
    with get_db() as connection:
        row = connection.execute(
            """SELECT request_id, status, requested_at, decided_at, expires_at, reason, categories, withdrawn_at
               FROM history_access_requests
               WHERE patient_id = ? AND doctor_id = ? AND visit_id = ?
               ORDER BY requested_at DESC LIMIT 1""",
            (patient_id, doctor_id, visit_id),
        ).fetchone()
    if row is None:
        return None
    result = _public_request(dict(row))
    result["status"] = effective_status(result)
    return result


def list_audit_events(patient_id: str, limit: int = 100) -> list[dict[str, Any]]:
    """Audit events about one patient's record. Callers must authorise access."""
    with get_db() as connection:
        rows = connection.execute(
            """SELECT event_id, actor_role, actor_id, action, resource_type,
                      resource_id, patient_id, occurred_at, details
               FROM audit_events WHERE patient_id = ?
               ORDER BY occurred_at DESC LIMIT ?""",
            (patient_id, max(1, min(limit, 200))),
        ).fetchall()
    results = []
    for row in rows:
        item = dict(row)
        try:
            item["details"] = json.loads(item["details"] or "{}")
        except json.JSONDecodeError:
            item["details"] = {}
        results.append(item)
    return results
