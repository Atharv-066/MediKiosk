"""Persistent identity sessions for the MediKiosk demo.

This is still a *demo* authentication layer: login identifiers are not
independently verified (doctor IDs are checked against the doctor registry,
patient IDs are not verified at all). Replace it with a real identity provider
before any clinical use. An optional demo PIN per role
(``MEDIKIOSK_PATIENT_DEMO_PIN`` / ``..._DOCTOR_DEMO_PIN`` / ``..._ADMIN_DEMO_PIN``) is checked at sign-in;
it is a demonstration credential, not identity verification.

Tokens are random bearer strings. Only a SHA-256 hash of each token is stored
in SQLite, so a copy of the database does not reveal usable tokens. Sessions
survive a backend restart, expire after ``MEDIKIOSK_TOKEN_TTL_HOURS`` (default
8) and can be revoked on logout.
"""

import hashlib
import os
from datetime import timedelta
from secrets import token_urlsafe
from typing import Any

from fastapi import Header, HTTPException

from app.database import get_db
from app.services.admin_registry import canonical_admin_id
from app.services.doctor_registry import canonical_doctor_id
from app.utils.timeutil import is_expired, to_iso, utcnow


def _token_ttl() -> timedelta:
    try:
        hours = float(os.getenv("MEDIKIOSK_TOKEN_TTL_HOURS", "8"))
    except ValueError:
        hours = 8.0
    return timedelta(hours=max(hours, 0.01))


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class LoginError(ValueError):
    """Sign-in refused. The message is safe to show to the client.

    ``status_code`` is 401 for a bad credential or inactive account and 400 for
    an identifier that is not registered (kept for backward compatibility).
    """

    def __init__(self, message: str, status_code: int = 401):
        super().__init__(message)
        self.status_code = status_code


def _expected_pin(role: str) -> str | None:
    """Optional demo PIN per role (``MEDIKIOSK_<ROLE>_DEMO_PIN``).

    The admin role has a built-in demo default so the Administrative Portal is
    never open with an empty credential. This is a DEMONSTRATION credential,
    not identity verification.
    """
    value = os.getenv(f"MEDIKIOSK_{role.upper()}_DEMO_PIN")
    if value is None and role == "admin":
        value = "admin-demo"
    return value.strip() if value and value.strip() else None


def _audit_login(role: str, subject: str, success: bool, reason: str | None = None) -> None:
    try:
        from app.services.history_access_service import record_audit

        record_audit(
            role if role in {"patient", "doctor", "admin"} else "unknown",
            subject[:120] or "unknown",
            "login_succeeded" if success else "login_failed",
            "auth",
            None,
            subject if role == "patient" and success else None,
            {"reason": reason} if reason else None,
        )
    except Exception:  # auditing must never break sign-in handling
        pass


def issue_demo_token(role: str, subject: str, pin: str | None = None) -> dict[str, Any]:
    if role not in {"patient", "doctor", "admin"}:
        raise ValueError("Unsupported demo role.")
    normalized_subject = subject.strip()
    if not normalized_subject:
        raise ValueError("An identifier is required.")

    expected_pin = _expected_pin(role)
    if expected_pin is not None and (pin or "").strip() != expected_pin:
        _audit_login(role, normalized_subject, False, "invalid_demo_pin")
        raise LoginError("The demo PIN is incorrect.")

    if role == "doctor":
        registered = canonical_doctor_id(normalized_subject)
        if registered is None:
            _audit_login(role, normalized_subject, False, "doctor_not_registered_or_inactive")
            raise LoginError("Doctor ID is not registered or the account is inactive.", 400)
        normalized_subject = registered
    elif role == "admin":
        registered = canonical_admin_id(normalized_subject)
        if registered is None:
            _audit_login(role, normalized_subject, False, "admin_not_registered_or_inactive")
            raise LoginError("Administrator ID is not registered or the account is inactive.", 400)
        normalized_subject = registered
    else:
        with get_db() as connection:
            row = connection.execute(
                "SELECT active FROM patients WHERE patient_id = ?", (normalized_subject,)
            ).fetchone()
        if row is not None and not row["active"]:
            _audit_login(role, normalized_subject, False, "patient_account_inactive")
            raise LoginError("This patient account is inactive. Please contact an administrator.")

    token = token_urlsafe(32)
    now = utcnow()
    identity = {
        "role": role,
        "subject": normalized_subject,
        "issued_at": to_iso(now),
        "expires_at": to_iso(now + _token_ttl()),
    }
    with get_db() as connection:
        # Opportunistically purge long-expired rows.
        connection.execute(
            "DELETE FROM auth_sessions WHERE expires_at < ?",
            (to_iso(now - timedelta(days=1)),),
        )
        connection.execute(
            """INSERT INTO auth_sessions
               (token_hash, role, subject, issued_at, expires_at)
               VALUES (?, ?, ?, ?, ?)""",
            (_hash_token(token), role, normalized_subject,
             identity["issued_at"], identity["expires_at"]),
        )
    _audit_login(role, normalized_subject, True)
    return {"access_token": token, "token_type": "bearer", "identity": identity}


def revoke_demo_token(token: str | None) -> None:
    if not token:
        return
    with get_db() as connection:
        connection.execute(
            "UPDATE auth_sessions SET revoked_at = ? WHERE token_hash = ? AND revoked_at IS NULL",
            (to_iso(), _hash_token(token)),
        )


def _account_is_active(role: str, subject: str) -> bool:
    table, column = {
        "patient": ("patients", "patient_id"),
        "doctor": ("doctors", "doctor_id"),
        "admin": ("admins", "admin_id"),
    }.get(role, (None, None))
    if table is None:
        return False
    with get_db() as connection:
        row = connection.execute(
            f"SELECT active FROM {table} WHERE {column} = ?", (subject,)
        ).fetchone()
    # A brand-new patient has no row until the record is created.
    return True if (row is None and role == "patient") else bool(row and row["active"])


def get_current_identity(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Sign in to access this resource.")
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Sign in to access this resource.")
    with get_db() as connection:
        row = connection.execute(
            "SELECT role, subject, issued_at, expires_at, revoked_at FROM auth_sessions WHERE token_hash = ?",
            (_hash_token(token),),
        ).fetchone()
    if row is None or row["revoked_at"]:
        raise HTTPException(status_code=401, detail="Your demo session is invalid or expired. Please sign in again.")
    if is_expired(row["expires_at"]):
        raise HTTPException(status_code=401, detail="Your demo session has expired. Please sign in again.")
    if not _account_is_active(row["role"], row["subject"]):
        raise HTTPException(status_code=401, detail="This account is inactive. Please contact an administrator.")
    return {
        "role": row["role"],
        "subject": row["subject"],
        "issued_at": row["issued_at"],
        "expires_at": row["expires_at"],
        "token": token,
    }


def require_role(identity: dict[str, Any], role: str) -> dict[str, Any]:
    if identity.get("role") != role:
        raise HTTPException(status_code=403, detail=f"This action requires the {role} portal.")
    return identity


def require_patient_owner(patient_id: str, identity: dict[str, Any]) -> None:
    require_role(identity, "patient")
    if identity.get("subject") != patient_id:
        raise HTTPException(status_code=403, detail="You can only access your own patient record.")
