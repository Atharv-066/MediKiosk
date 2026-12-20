"""Administrative Portal logic: operations, accounts and audit - never clinical content.

Privacy boundary (enforced here, in the backend, not only in the UI):

* Statistics are counts derived from the database. No histories, consultation
  narratives, prescriptions, lab values or document contents are ever returned.
* Account listings contain identifiers, status, creation time and *counts*
  (documents, intakes, visits) - not names, ages, diagnoses or any clinical text.
* Audit listings pass ``details`` through a whitelist of non-clinical keys.
  Risk-flag events never expose which rule fired (that would reveal a clinical fact).
* There is deliberately no function here that reads patient records. Any exceptional
  clinical-data access would need a separate, explicitly authorised and audited process
  that does not exist in this prototype.
"""

import json
import re
from typing import Any
from uuid import uuid4

from app.database import get_db
from app.utils.timeutil import to_iso, utcnow
from datetime import timedelta

_SAFE_DETAIL_KEYS = {"doctor_id", "visit_id", "verified", "reason", "shared_document_count", "decision", "target_role",
                     "target_id", "active", "request_type"}
_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-_]{2,29}$")
REQUEST_TYPES = {"reactivate_account", "deactivate_account", "correction_request", "other"}


class AdminError(ValueError):
    """Business-rule failure with a client-safe message."""


def record_admin_audit(admin_id: str, action: str, target_role: str | None = None, target_id: str | None = None,
                       details: dict[str, Any] | None = None) -> None:
    payload = {"target_role": target_role, "target_id": target_id, **(details or {})}
    with get_db() as connection:
        connection.execute(
            """INSERT INTO audit_events (event_id, actor_role, actor_id, action, resource_type, resource_id,
                                         patient_id, occurred_at, details)
               VALUES (?, 'admin', ?, ?, 'account', ?, NULL, ?, ?)""",
            (str(uuid4()), admin_id, action, target_id, to_iso(), json.dumps(payload, ensure_ascii=False)),
        )


def dashboard_stats() -> dict[str, Any]:
    """Database-derived operational statistics (no clinical content)."""
    since = to_iso(utcnow() - timedelta(hours=24))
    with get_db() as c:
        one = lambda sql, *a: c.execute(sql, a).fetchone()[0]  # noqa: E731
        ocr = {r["ocr_status"] or "unknown": r["n"] for r in c.execute(
            "SELECT ocr_status, COUNT(*) AS n FROM documents GROUP BY ocr_status")}
        opd = {r["status"]: r["n"] for r in c.execute("SELECT status, COUNT(*) AS n FROM opd_visits GROUP BY status")}
        by_action = [{"action": r["action"], "count": r["n"]} for r in c.execute(
            "SELECT action, COUNT(*) AS n FROM audit_events WHERE occurred_at >= ? GROUP BY action ORDER BY n DESC LIMIT 12", (since,))]
        daily = {}
        for r in c.execute("SELECT substr(occurred_at, 1, 10) AS day, COUNT(*) AS n FROM audit_events "
                           "WHERE occurred_at >= ? GROUP BY day ORDER BY day", (to_iso(utcnow() - timedelta(days=7)),)):
            daily[r["day"]] = r["n"]
        ocr_total = sum(ocr.values())
        return {
            "generated_at": to_iso(),
            "patients": {"total": one("SELECT COUNT(*) FROM patients"), "active": one("SELECT COUNT(*) FROM patients WHERE active = 1"),
                         "inactive": one("SELECT COUNT(*) FROM patients WHERE active = 0")},
            "doctors": {"total": one("SELECT COUNT(*) FROM doctors"), "active": one("SELECT COUNT(*) FROM doctors WHERE active = 1"),
                        "inactive": one("SELECT COUNT(*) FROM doctors WHERE active = 0")},
            "admins": {"total": one("SELECT COUNT(*) FROM admins"), "active": one("SELECT COUNT(*) FROM admins WHERE active = 1")},
            "opd_consultations": {"total": one("SELECT COUNT(*) FROM opd_visits"), "by_status": opd},
            "history_intakes": {
                "completed_total": one("SELECT COUNT(*) FROM history_intakes"),
                "saved_not_submitted": one("SELECT COUNT(*) FROM history_intakes WHERE status = 'history_completed'"),
            },
            "documents": {
                "total": one("SELECT COUNT(*) FROM documents"),
                "ocr": {"completed": ocr.get("completed", 0), "failed": ocr.get("failed", 0),
                        "processing": ocr.get("processing", 0), "other": ocr_total - ocr.get("completed", 0) - ocr.get("failed", 0) - ocr.get("processing", 0)},
                "ocr_success_rate": round(ocr.get("completed", 0) / ocr_total, 3) if ocr_total else None,
            },
            "access_requests": {
                "pending": one("SELECT COUNT(*) FROM history_access_requests WHERE status = 'pending'"),
                "approved": one("SELECT COUNT(*) FROM history_access_requests WHERE status = 'approved'"),
                "declined": one("SELECT COUNT(*) FROM history_access_requests WHERE status = 'declined'"),
                "withdrawn": one("SELECT COUNT(*) FROM history_access_requests WHERE status = 'withdrawn'"),
            },
            "pending_admin_requests": one("SELECT COUNT(*) FROM admin_requests WHERE status = 'pending'"),
            "activity": {
                "events_last_24h": one("SELECT COUNT(*) FROM audit_events WHERE occurred_at >= ?", since),
                "failed_logins_last_24h": one("SELECT COUNT(*) FROM audit_events WHERE action = 'login_failed' AND occurred_at >= ?", since),
                "top_actions_last_24h": by_action,
                "events_per_day_last_7_days": daily,
            },
        }


def list_patient_accounts(limit: int = 200) -> list[dict[str, Any]]:
    with get_db() as c:
        rows = c.execute(
            """SELECT p.patient_id, p.active, p.created_at, p.updated_at,
                      (SELECT COUNT(*) FROM documents d WHERE d.patient_id = p.patient_id) AS document_count,
                      (SELECT COUNT(*) FROM history_intakes h WHERE h.patient_id = p.patient_id) AS history_intake_count,
                      (SELECT COUNT(*) FROM opd_visits o WHERE o.patient_id = p.patient_id) AS opd_visit_count
               FROM patients p ORDER BY p.created_at DESC LIMIT ?""", (max(1, min(limit, 500)),)).fetchall()
    return [{**dict(r), "active": bool(r["active"])} for r in rows]


def list_doctor_accounts() -> list[dict[str, Any]]:
    with get_db() as c:
        rows = c.execute(
            """SELECT d.doctor_id, d.name, d.specialty, d.active, d.created_at,
                      (SELECT COUNT(*) FROM opd_visits o WHERE o.doctor_id = d.doctor_id) AS assigned_case_count
               FROM doctors d ORDER BY d.doctor_id""").fetchall()
    return [{**dict(r), "active": bool(r["active"])} for r in rows]


def register_doctor(admin_id: str, doctor_id: str, name: str, specialty: str | None = None) -> dict[str, Any]:
    doctor_id = (doctor_id or "").strip().upper()
    name = (name or "").strip()
    if not _ID_PATTERN.match(doctor_id):
        raise AdminError("Doctor ID must be 3-30 characters (letters, digits, - or _).")
    if not (2 <= len(name) <= 120):
        raise AdminError("Doctor name must be 2-120 characters.")
    with get_db() as c:
        if c.execute("SELECT 1 FROM doctors WHERE doctor_id = ?", (doctor_id,)).fetchone():
            raise AdminError("A doctor with this ID already exists.")
        c.execute("INSERT INTO doctors (doctor_id, name, active, created_at, specialty) VALUES (?, ?, 1, ?, ?)",
                  (doctor_id, name, to_iso(), (specialty or "").strip()[:80] or None))
    record_admin_audit(admin_id, "admin_doctor_registered", "doctor", doctor_id)
    return {"doctor_id": doctor_id, "name": name, "specialty": (specialty or "").strip()[:80] or None, "active": True}


def set_account_active(admin_id: str, role: str, account_id: str, active: bool) -> dict[str, Any]:
    table, column = {"patient": ("patients", "patient_id"), "doctor": ("doctors", "doctor_id")}.get(role, (None, None))
    if table is None:
        raise AdminError("Only patient and doctor accounts can be managed here.")
    with get_db() as c:
        cursor = c.execute(f"UPDATE {table} SET active = ? WHERE {column} = ?", (1 if active else 0, account_id))
        if cursor.rowcount != 1:
            raise LookupError("Account not found.")
        if not active:  # end any live sessions immediately
            c.execute("UPDATE auth_sessions SET revoked_at = ? WHERE role = ? AND subject = ? AND revoked_at IS NULL",
                      (to_iso(), role, account_id))
    record_admin_audit(admin_id, "admin_account_activated" if active else "admin_account_deactivated", role, account_id,
                       {"active": active})
    return {"role": role, "account_id": account_id, "active": active}


def create_admin_request(role: str, account_id: str, request_type: str, note: str | None) -> dict[str, Any]:
    if role not in {"patient", "doctor"}:
        raise AdminError("Only patients and doctors can file account requests.")
    if request_type not in REQUEST_TYPES:
        raise AdminError("Unknown request type.")
    request_id = str(uuid4())
    with get_db() as c:
        c.execute(
            "INSERT INTO admin_requests (request_id, account_role, account_id, request_type, note, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'pending', ?)",
            (request_id, role, account_id, request_type, (note or "").strip()[:500] or None, to_iso()))
    return {"request_id": request_id, "status": "pending"}


def list_admin_requests(status: str | None = None) -> list[dict[str, Any]]:
    sql = "SELECT * FROM admin_requests" + (" WHERE status = ?" if status else "") + " ORDER BY created_at DESC LIMIT 200"
    with get_db() as c:
        rows = c.execute(sql, (status,) if status else ()).fetchall()
    return [dict(r) for r in rows]


def handle_admin_request(admin_id: str, request_id: str, decision: str, note: str | None) -> dict[str, Any]:
    if decision not in {"approved", "declined"}:
        raise AdminError("Decision must be approved or declined.")
    with get_db() as c:
        row = c.execute("SELECT * FROM admin_requests WHERE request_id = ?", (request_id,)).fetchone()
        if row is None:
            raise LookupError("Request not found.")
        if row["status"] != "pending":
            raise AdminError("This request has already been handled.")
        c.execute("UPDATE admin_requests SET status = ?, handled_by = ?, handled_at = ?, handler_note = ? WHERE request_id = ?",
                  (decision, admin_id, to_iso(), (note or "").strip()[:500] or None, request_id))
    if decision == "approved" and row["request_type"] in {"reactivate_account", "deactivate_account"}:
        set_account_active(admin_id, row["account_role"], row["account_id"], row["request_type"] == "reactivate_account")
    record_admin_audit(admin_id, "admin_request_handled", row["account_role"], row["account_id"],
                       {"decision": decision, "request_type": row["request_type"]})
    return {"request_id": request_id, "status": decision}


ALLOWED_AUDIT_CATEGORIES = {
    "login": ("login_succeeded", "login_failed"),
    "documents": ("document_uploaded", "document_ocr_completed", "document_ocr_failed", "document_confirmed", "document_review_saved", "document_reviewed"),
    "history": ("history_completed",),
    "opd": ("opd_case_submitted", "assessment_saved"),
    "access": ("history_access_requested", "history_access_approved", "history_access_declined", "history_access_withdrawn",
               "history_access_granted", "history_access_denied"),
    "admin": ("admin_account_activated", "admin_account_deactivated", "admin_doctor_registered", "admin_request_handled"),
}


def list_audit_events(category: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    """Audit trail for system monitoring. Details are filtered to non-clinical keys."""
    limit = max(1, min(limit, 300))
    sql = ("SELECT event_id, actor_role, actor_id, action, resource_type, occurred_at, details FROM audit_events")
    params: list[Any] = []
    if category:
        actions = ALLOWED_AUDIT_CATEGORIES.get(category)
        if actions is None:
            raise AdminError("Unknown audit category.")
        sql += f" WHERE action IN ({','.join('?' * len(actions))})"
        params += list(actions)
    sql += " ORDER BY occurred_at DESC LIMIT ?"
    params.append(limit)
    with get_db() as c:
        rows = c.execute(sql, params).fetchall()
    events = []
    for r in rows:
        item = dict(r)
        try:
            details = json.loads(item.pop("details") or "{}")
        except json.JSONDecodeError:
            details = {}
        item["details"] = {} if item["resource_type"] == "risk_flag" else {k: v for k, v in details.items() if k in _SAFE_DETAIL_KEYS}
        events.append(item)
    return events
