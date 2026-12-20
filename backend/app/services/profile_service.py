"""Longitudinal patient profile: family history and personal (lifestyle) history.

This is the patient's reusable background. It is completely separate from an Instant OPD
consultation (``history_intakes`` / ``opd_visits``): saving the profile never creates a
consultation and never sends anything to a doctor.

Four states are kept distinct and never treated as equivalent:

* ``yes`` / ``no`` / ``unknown``  - the patient explicitly answered (stored as a row),
* ``not_provided``                - the patient has not answered (no row / no key).

``not_provided`` can also be sent explicitly to clear an earlier answer; the audit log
records that the section changed.

Updates are upserts keyed by (patient, condition) or by habit, so saving twice never
creates duplicates, and a partial update leaves every other answer untouched.
"""

import json
import re
from typing import Any

from app.database import get_db
from app.utils.timeutil import to_iso

NOT_PROVIDED = "not_provided"

FAMILY_CONDITIONS = {
    "diabetes": "Diabetes",
    "hypertension": "Hypertension / high blood pressure",
    "heart_disease": "Heart disease",
    "cancer": "Cancer",
}
HEREDITARY_PREFIX = "hereditary:"
FAMILY_STATUSES = ("yes", "no", "unknown")
RELATIVES = ("father", "mother", "sibling", "grandparent", "other_relative")

PERSONAL_OPTIONS = {
    "diet": ("vegetarian", "non_vegetarian", "mixed", "other"),
    "sleep": ("normal", "disturbed", "insufficient", "other"),
    "activity": ("low", "moderate", "high", "other"),
    "smoking": ("never", "former", "current", "unknown"),
    "alcohol": ("never", "former", "current", "unknown"),
    "tobacco": ("never", "former", "current", "unknown"),
}
# Extra optional fields per habit (only meaningful for former/current use).
PERSONAL_EXTRA = {
    "diet": ("details",), "sleep": ("details",), "activity": ("details",),
    "smoking": ("duration", "frequency", "details"),
    "alcohol": ("duration", "frequency", "details"),
    "tobacco": ("type", "duration", "frequency", "details"),
}
_USE_FIELDS = ("smoking", "alcohol", "tobacco")
_TEXT_LIMIT = 500


class ProfileError(ValueError):
    """Invalid profile input. The message is safe to return to the client."""


def _text(value: Any, label: str, limit: int = _TEXT_LIMIT) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ProfileError(f"{label} must be text.")
    value = re.sub(r"\s+", " ", value).strip()
    if not value:
        return None
    if len(value) > limit:
        raise ProfileError(f"{label} is too long (maximum {limit} characters).")
    return value


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_")[:60]


def _patient_exists(connection, patient_id: str) -> bool:
    return connection.execute("SELECT 1 FROM patients WHERE patient_id = ?", (patient_id,)).fetchone() is not None


def _audit(patient_id: str, action: str, sections: list[str]) -> None:
    try:
        from app.services.history_access_service import record_audit

        record_audit("patient", patient_id, action, "patient_profile", patient_id, patient_id, {"sections": sections})
    except Exception:  # auditing must not break the save
        pass


# ------------------------------------------------------------------
# Family history
# ------------------------------------------------------------------

def _normalise_relatives(raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ProfileError("Relatives must be a list.")
    seen, cleaned = set(), []
    for item in raw:
        if not isinstance(item, dict):
            raise ProfileError("Each relative must be an object.")
        relative = item.get("relative")
        if relative not in RELATIVES:
            raise ProfileError("Relative must be father, mother, sibling, grandparent or other_relative.")
        age = item.get("age_at_diagnosis")
        if age in ("", None):
            age = None
        else:
            try:
                age = int(age)
            except (TypeError, ValueError) as error:
                raise ProfileError("Age at diagnosis must be a number.") from error
            if not 0 <= age <= 120:
                raise ProfileError("Age at diagnosis must be between 0 and 120.")
        entry = {"relative": relative, "age_at_diagnosis": age, "notes": _text(item.get("notes"), "Relative notes")}
        key = json.dumps(entry, sort_keys=True)
        if key not in seen:  # an identical repeat is ignored rather than duplicated
            seen.add(key)
            cleaned.append(entry)
    if len(cleaned) > 20:
        raise ProfileError("Too many relatives for one condition.")
    return cleaned


def _normalise_family_entry(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ProfileError("Each family-history entry must be an object.")
    condition = raw.get("condition")
    status = raw.get("status")
    name = _text(raw.get("condition_name"), "Condition name", 120)
    if condition in FAMILY_CONDITIONS:
        key, name = condition, None
    elif condition == "hereditary":
        if status != NOT_PROVIDED and not name:
            raise ProfileError("Enter the name of the hereditary or genetic condition.")
        if not name:
            raise ProfileError("Enter the name of the condition you want to clear.")
        key = HEREDITARY_PREFIX + _slug(name)
        if key == HEREDITARY_PREFIX:
            raise ProfileError("The condition name must contain letters or digits.")
    else:
        raise ProfileError("Unknown family-history condition.")
    if status not in FAMILY_STATUSES + (NOT_PROVIDED,):
        raise ProfileError("Status must be yes, no, unknown or not_provided.")
    relatives = _normalise_relatives(raw.get("relatives"))
    if status != "yes" and relatives:
        raise ProfileError("Relatives can only be recorded when the answer is Yes.")
    return {"key": key, "name": name, "status": status, "relatives": relatives, "notes": _text(raw.get("notes"), "Notes")}


def save_family_history(patient_id: str, entries: Any) -> dict[str, Any]:
    """Upsert the supplied conditions. Conditions not mentioned are left exactly as they were."""
    if not isinstance(entries, list) or not entries:
        raise ProfileError("Provide at least one family-history entry.")
    if len(entries) > 30:
        raise ProfileError("Too many entries in one request.")
    normalised: dict[str, dict[str, Any]] = {}
    for raw in entries:
        entry = _normalise_family_entry(raw)
        normalised[entry["key"]] = entry  # the last mention of a condition wins
    now = to_iso()
    changed = False
    with get_db() as connection:
        if not _patient_exists(connection, patient_id):
            raise LookupError("Patient record not found.")
        for entry in normalised.values():
            existing = connection.execute(
                "SELECT status, relatives, notes, condition_name FROM patient_family_history WHERE patient_id = ? AND condition_key = ?",
                (patient_id, entry["key"]),
            ).fetchone()
            if entry["status"] == NOT_PROVIDED:
                if existing:
                    connection.execute("DELETE FROM patient_family_history WHERE patient_id = ? AND condition_key = ?", (patient_id, entry["key"]))
                    changed = True
                continue
            relatives_json = json.dumps(entry["relatives"], ensure_ascii=False)
            if existing is None:
                connection.execute(
                    """INSERT INTO patient_family_history
                       (patient_id, condition_key, condition_name, status, relatives, notes, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (patient_id, entry["key"], entry["name"], entry["status"], relatives_json, entry["notes"], now, now),
                )
                changed = True
            elif (existing["status"], existing["relatives"], existing["notes"], existing["condition_name"]) != (
                entry["status"], relatives_json, entry["notes"], entry["name"]
            ):
                connection.execute(
                    """UPDATE patient_family_history SET status = ?, relatives = ?, notes = ?, condition_name = ?, updated_at = ?
                       WHERE patient_id = ? AND condition_key = ?""",
                    (entry["status"], relatives_json, entry["notes"], entry["name"], now, patient_id, entry["key"]),
                )
                changed = True
    if changed:
        _audit(patient_id, "profile_family_history_updated", ["family_history"])
    return get_profile(patient_id)  # type: ignore[return-value]


def _family_rows(patient_id: str) -> dict[str, Any]:
    with get_db() as connection:
        return {r["condition_key"]: dict(r) for r in connection.execute(
            "SELECT * FROM patient_family_history WHERE patient_id = ? ORDER BY id", (patient_id,)).fetchall()}


def _family_view(patient_id: str) -> dict[str, Any]:
    rows = _family_rows(patient_id)
    conditions = []
    for key, label in FAMILY_CONDITIONS.items():
        row = rows.get(key)
        conditions.append(_family_item(key, label, row))
    hereditary = [_family_item(k, r["condition_name"] or k[len(HEREDITARY_PREFIX):], r) for k, r in rows.items() if k.startswith(HEREDITARY_PREFIX)]
    answered = sum(1 for c in conditions if c["status"] != NOT_PROVIDED)
    return {"conditions": conditions, "hereditary": hereditary, "answered": answered, "total": len(FAMILY_CONDITIONS)}


def _family_item(key: str, label: str, row: dict[str, Any] | None) -> dict[str, Any]:
    if row is None:
        return {"condition": key, "label": label, "status": NOT_PROVIDED, "relatives": [], "notes": None, "updated_at": None}
    return {
        "condition": "hereditary" if key.startswith(HEREDITARY_PREFIX) else key, "label": label, "status": row["status"],
        "relatives": json.loads(row["relatives"] or "[]"), "notes": row["notes"], "updated_at": row["updated_at"],
        "provenance": "patient_reported", "origin": "saved_profile",
    }


# ------------------------------------------------------------------
# Personal history
# ------------------------------------------------------------------

def _normalise_habit(field: str, raw: Any) -> dict[str, Any] | None:
    """Return the cleaned habit, or None to clear it (not_provided)."""
    if not isinstance(raw, dict):
        raise ProfileError(f"{field.capitalize()} must be an object.")
    value = raw.get("value")
    if value == NOT_PROVIDED:
        return None
    if value not in PERSONAL_OPTIONS[field]:
        raise ProfileError(f"Unsupported value for {field}.")
    habit: dict[str, Any] = {"value": value}
    for extra in PERSONAL_EXTRA[field]:
        habit[extra] = _text(raw.get(extra), f"{field.capitalize()} {extra}")
    if field in _USE_FIELDS and value in ("never", "unknown"):
        if any(habit[e] for e in PERSONAL_EXTRA[field]):
            raise ProfileError(f"Duration, frequency and details can only be recorded for former or current {field}.")
    return {k: v for k, v in habit.items() if v is not None}


def save_personal_history(patient_id: str, updates: Any) -> dict[str, Any]:
    """Partial update: only the habits present in ``updates`` change; the rest stay intact."""
    if not isinstance(updates, dict) or not updates:
        raise ProfileError("Provide at least one personal-history answer.")
    unknown = set(updates) - set(PERSONAL_OPTIONS)
    if unknown:
        raise ProfileError("Unknown personal-history field.")
    cleaned = {field: _normalise_habit(field, raw) for field, raw in updates.items()}
    now = to_iso()
    changed = False
    with get_db() as connection:
        if not _patient_exists(connection, patient_id):
            raise LookupError("Patient record not found.")
        row = connection.execute("SELECT data FROM patient_personal_history WHERE patient_id = ?", (patient_id,)).fetchone()
        data = json.loads(row["data"]) if row else {}
        before = json.dumps(data, sort_keys=True)
        for field, habit in cleaned.items():
            if habit is None:
                data.pop(field, None)
            else:
                data[field] = habit
        changed = json.dumps(data, sort_keys=True) != before
        if changed or row is None:
            payload = json.dumps(data, ensure_ascii=False)
            if row is None:
                connection.execute("INSERT INTO patient_personal_history (patient_id, data, created_at, updated_at) VALUES (?, ?, ?, ?)",
                                   (patient_id, payload, now, now))
            else:
                connection.execute("UPDATE patient_personal_history SET data = ?, updated_at = ? WHERE patient_id = ?", (payload, now, patient_id))
    if changed:
        _audit(patient_id, "profile_personal_history_updated", ["personal_history"])
    return get_profile(patient_id)  # type: ignore[return-value]


def _personal_view(patient_id: str) -> dict[str, Any]:
    with get_db() as connection:
        row = connection.execute("SELECT data, updated_at FROM patient_personal_history WHERE patient_id = ?", (patient_id,)).fetchone()
    data = json.loads(row["data"]) if row else {}
    fields = {}
    for field in PERSONAL_OPTIONS:
        habit = data.get(field)
        fields[field] = ({"value": NOT_PROVIDED} if habit is None else {**habit, "provenance": "patient_reported", "origin": "saved_profile"})
    answered = sum(1 for f in fields.values() if f["value"] != NOT_PROVIDED)
    return {"fields": fields, "answered": answered, "total": len(PERSONAL_OPTIONS), "updated_at": row["updated_at"] if row else None}


def get_profile(patient_id: str) -> dict[str, Any] | None:
    """The patient's own view: every question with its explicit state (never blank)."""
    with get_db() as connection:
        if not _patient_exists(connection, patient_id):
            return None
    return {
        "patient_id": patient_id,
        "family_history": _family_view(patient_id),
        "personal_history": _personal_view(patient_id),
        "note": "Saved profile. It is reused across consultations and is only shared with a doctor if you choose to.",
    }


def profile_section(patient_id: str, section: str) -> dict[str, Any]:
    """One section for sharing (OPD report or approved historical access)."""
    profile = get_profile(patient_id) or {}
    return profile.get(section) or {}
