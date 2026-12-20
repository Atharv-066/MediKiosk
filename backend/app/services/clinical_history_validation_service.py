"""Consistency checks for a structured ``ClinicalHistory``.

``POST /api/v1/clinical/validate`` previously returned ``valid: true`` for any
input that parsed. This service performs real, clearly-named checks and
reports exactly which checks ran, so the response never claims more than was
verified. It does **not** assess clinical correctness or make a diagnosis.
"""

from datetime import date
from typing import Any

from app.models.clinical import ClinicalHistory
from app.services.red_flag_engine import detect_red_flags

CHECKS_PERFORMED = [
    "required_text_present",
    "list_entries_not_blank",
    "recorded_date_not_in_future",
    "symptom_lists_do_not_contradict",
    "severity_requires_complaint",
    "red_flag_flag_consistent_with_content",
]


def _blank_entries(values: list[str]) -> int:
    return sum(1 for value in values if not str(value).strip())


def validate_clinical_history(history: ClinicalHistory) -> dict[str, Any]:
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []

    def error(field: str, message: str) -> None:
        errors.append({"field": field, "message": message})

    def warn(field: str, message: str) -> None:
        warnings.append({"field": field, "message": message})

    # 1. Required text is present and not just whitespace.
    if not history.patient.name.strip():
        error("patient.name", "Patient name is empty.")
    if not history.chief_complaint.complaint.strip():
        error("chief_complaint.complaint", "Chief complaint is empty.")

    # 2. Free-text list entries are not blank.
    list_fields = {
        "medical_history.conditions": history.medical_history.conditions,
        "medical_history.surgeries": history.medical_history.surgeries,
        "medical_history.medications": history.medical_history.medications,
        "medical_history.allergies": history.medical_history.allergies,
        "family_history.conditions": history.family_history.conditions,
        "hpi.associated_symptoms": history.hpi.associated_symptoms,
        "review_of_systems.positive_symptoms": history.review_of_systems.positive_symptoms,
        "review_of_systems.negative_symptoms": history.review_of_systems.negative_symptoms,
    }
    for field, values in list_fields.items():
        blanks = _blank_entries(values)
        if blanks:
            error(field, f"{blanks} blank entr{'y' if blanks == 1 else 'ies'} in list.")

    # 3. Date sanity.
    if history.recorded_date > date.today():
        error("recorded_date", "Recorded date is in the future.")

    # 4. A symptom cannot be both reported and denied.
    positive = {s.strip().lower() for s in history.review_of_systems.positive_symptoms if s.strip()}
    negative = {s.strip().lower() for s in history.review_of_systems.negative_symptoms if s.strip()}
    for symptom in sorted(positive & negative):
        error("review_of_systems", f"'{symptom}' is listed as both positive and negative.")

    # 5. A severity score needs a complaint to describe.
    if history.chief_complaint.severity is not None and not history.chief_complaint.complaint.strip():
        error("chief_complaint.severity", "A severity score was given without a chief complaint.")

    # 6. The red-flag section must not contradict the rule engine's reading.
    answers: dict[str, Any] = {
        "associated_symptoms": ", ".join(history.hpi.associated_symptoms),
        "positive_symptoms": ", ".join(history.review_of_systems.positive_symptoms),
    }
    if history.chief_complaint.severity is not None:
        answers["severity"] = history.chief_complaint.severity
    engine = detect_red_flags(history.chief_complaint.complaint, answers)
    if engine["has_red_flags"] and not history.red_flags.detected:
        warn(
            "red_flags.detected",
            "Red-flag screening found a warning pattern but the history says none was detected.",
        )
    if history.red_flags.detected and not engine["has_red_flags"]:
        warn(
            "red_flags.detected",
            "The history reports red flags that the rule engine did not detect; confirm manually.",
        )
    if history.red_flags.detected and not history.red_flags.symptoms:
        warn("red_flags.symptoms", "Red flags are marked as detected but no symptoms are listed.")

    valid = not errors
    return {
        "valid": valid,
        "message": (
            "Clinical history passed the consistency checks listed in checks_performed."
            if valid
            else "Clinical history has consistency errors."
        ),
        "errors": errors,
        "warnings": warnings,
        "checks_performed": CHECKS_PERFORMED,
        "note": (
            "These are data-consistency checks only. They do not confirm clinical accuracy "
            "or provide a diagnosis."
        ),
        "red_flag_screening": {
            "has_red_flags": engine["has_red_flags"],
            "urgency": engine["urgency"],
            "flags": engine["flags"],
        },
    }
