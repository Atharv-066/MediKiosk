"""Authoritative list of doctors that may receive OPD submissions.

Doctors live in the ``doctors`` table. The table is seeded from
``DEFAULT_DEMO_DOCTORS`` or, when set, the ``MEDIKIOSK_DOCTORS`` environment
variable (``DOC-001:Dr. Name;DOC-002:Dr. Other``). Only rows with
``active = 1`` are accepted.
"""

import os

from app.database import get_db
from app.utils.timeutil import to_iso

DEFAULT_DEMO_DOCTORS = [
    ("DOC-001", "Dr. Demo Physician"),
    ("DOC-002", "Dr. Sample Clinician"),
]


def configured_doctors() -> list[tuple[str, str]]:
    raw = os.getenv("MEDIKIOSK_DOCTORS", "").strip()
    if not raw:
        return list(DEFAULT_DEMO_DOCTORS)
    doctors = []
    for entry in raw.split(";"):
        entry = entry.strip()
        if not entry:
            continue
        doctor_id, _, name = entry.partition(":")
        doctor_id = doctor_id.strip().upper()
        if doctor_id:
            doctors.append((doctor_id, name.strip() or doctor_id))
    return doctors or list(DEFAULT_DEMO_DOCTORS)


def seed_doctors(connection) -> None:
    for doctor_id, name in configured_doctors():
        connection.execute(
            "INSERT OR IGNORE INTO doctors (doctor_id, name, active, created_at) VALUES (?, ?, 1, ?)",
            (doctor_id, name, to_iso()),
        )


def canonical_doctor_id(doctor_id: str | None) -> str | None:
    """Return the registered, active doctor ID matching the input, else None."""
    if not doctor_id or not str(doctor_id).strip():
        return None
    candidate = str(doctor_id).strip().upper()
    with get_db() as connection:
        row = connection.execute(
            "SELECT doctor_id FROM doctors WHERE doctor_id = ? AND active = 1",
            (candidate,),
        ).fetchone()
    return row["doctor_id"] if row else None


def is_active_doctor(doctor_id: str | None) -> bool:
    return canonical_doctor_id(doctor_id) is not None


def list_active_doctors() -> list[dict[str, str]]:
    with get_db() as connection:
        rows = connection.execute(
            "SELECT doctor_id, name FROM doctors WHERE active = 1 ORDER BY doctor_id"
        ).fetchall()
    return [{"id": row["doctor_id"], "name": row["name"]} for row in rows]
