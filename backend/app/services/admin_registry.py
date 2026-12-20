"""Administrator accounts for the demo Administrative Portal.

Administrators manage accounts and monitor the system; they are NOT clinicians.
The registry is seeded from ``MEDIKIOSK_ADMINS`` (``ADM-001:Name;ADM-002:Name``)
or the single default ``ADM-001``. Only rows with ``active = 1`` can sign in.
"""

import os

from app.database import get_db
from app.utils.timeutil import to_iso

DEFAULT_DEMO_ADMINS = [("ADM-001", "Demo Administrator")]


def configured_admins() -> list[tuple[str, str]]:
    raw = os.getenv("MEDIKIOSK_ADMINS", "").strip()
    if not raw:
        return list(DEFAULT_DEMO_ADMINS)
    admins = []
    for entry in raw.split(";"):
        admin_id, _, name = entry.strip().partition(":")
        admin_id = admin_id.strip().upper()
        if admin_id:
            admins.append((admin_id, name.strip() or admin_id))
    return admins or list(DEFAULT_DEMO_ADMINS)


def seed_admins(connection) -> None:
    now = to_iso()
    for admin_id, name in configured_admins():
        connection.execute(
            "INSERT OR IGNORE INTO admins (admin_id, name, active, created_at) VALUES (?, ?, 1, ?)",
            (admin_id, name, now),
        )


def canonical_admin_id(admin_id: str | None) -> str | None:
    if not admin_id or not str(admin_id).strip():
        return None
    candidate = str(admin_id).strip().upper()
    with get_db() as connection:
        row = connection.execute(
            "SELECT admin_id FROM admins WHERE admin_id = ? AND active = 1", (candidate,)
        ).fetchone()
    return row["admin_id"] if row else None
