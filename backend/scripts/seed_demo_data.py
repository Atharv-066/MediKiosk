"""Create a fresh demo database containing ONLY synthetic patient data.

    python scripts/seed_demo_data.py [--db path/to/demo.db] [--force]

By default this writes ``backend/medikiosk.db``. It refuses to overwrite an
existing database unless ``--force`` is given. All names, IDs and clinical
text below are invented; nothing here is real patient information.
"""

import argparse
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

SYNTHETIC_PATIENTS = [
    ("DEMO-PAT-001", "Asha Demo", 34, "Female"),
    ("DEMO-PAT-002", "Ravi Sample", 58, "Male"),
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=BACKEND_DIR / "medikiosk.db")
    parser.add_argument("--force", action="store_true", help="overwrite an existing database")
    args = parser.parse_args()

    db_path = args.db if args.db.is_absolute() else Path.cwd() / args.db
    if db_path.exists():
        if not args.force:
            print(f"{db_path} already exists. Use --force to replace it.")
            return 1
        db_path.unlink()
    os.environ["MEDIKIOSK_DB_PATH"] = str(db_path)

    from app import database
    from app.services.history_intake_service import save_completed_history_intake
    from app.services.patient_record_service import (
        add_allergy,
        add_medical_history,
        add_medication,
        get_or_create_patient_record,
    )
    from app.services.red_flag_engine import detect_red_flags
    from app.services import session_service

    database.DATABASE_PATH = db_path
    database.initialize_database()

    for patient_id, name, age, sex in SYNTHETIC_PATIENTS:
        get_or_create_patient_record(patient_id=patient_id, name=name, age=age, sex=sex)

    add_medical_history("DEMO-PAT-001", "Synthetic example: seasonal allergic rhinitis")
    add_medication("DEMO-PAT-001", "Synthetic example: cetirizine 10 mg as needed")
    add_allergy("DEMO-PAT-001", "Synthetic example: no known drug allergies")
    add_medical_history("DEMO-PAT-002", "Synthetic example: mild hypertension")

    # One completed (not yet submitted) history so the patient can demonstrate
    # the explicit "submit to OPD" step.
    session = session_service.create_session(language="English", patient_id="DEMO-PAT-001")
    session_service.grant_consent(session["session_id"], ["patient_history_intake"])
    session_service.update_patient(session["session_id"], name="Asha Demo", age=34, sex="Female")
    session_service.update_session(session["session_id"], chief_complaint="Fever for two days")
    session_service.update_session(session["session_id"], field="duration", answer="2 days")
    session_service.update_session(session["session_id"], field="severity", answer=38.5)
    completed = session_service.complete_session(session["session_id"])
    flags = detect_red_flags(completed.get("chief_complaint") or "", completed.get("answers") or {})
    session_service.attach_red_flags(session["session_id"], flags)
    save_completed_history_intake(completed, flags)

    # Synthetic saved profile for DEMO-PAT-001 (family + personal history). DEMO-PAT-002 is left
    # incomplete on purpose to show that missing answers appear as "Not provided".
    from app.services import profile_service

    profile_service.save_family_history("DEMO-PAT-001", [
        {"condition": "diabetes", "status": "yes", "relatives": [{"relative": "mother", "age_at_diagnosis": 52}]},
        {"condition": "hypertension", "status": "no"},
        {"condition": "heart_disease", "status": "unknown"},
    ])
    profile_service.save_personal_history("DEMO-PAT-001", {
        "diet": {"value": "vegetarian"}, "sleep": {"value": "disturbed"}, "activity": {"value": "low"},
        "smoking": {"value": "former", "duration": "5 years"},
    })

    # Synthetic prescription extraction so the OCR follow-up question can be demonstrated without a scan.
    from app.services.extraction_service import extract_structured
    from app.services.followup_service import build_followups, save_extraction
    from app.services.patient_record_service import add_document, update_document_ocr
    from app.utils.timeutil import to_iso

    sample_text = (
        "Synthetic Demo Clinic\nPatient Name: Ravi Sample\nAge/Sex: 58/M\nDate: 05/09/2026\n"
        "Diagnosis: Hypertension\n1. Tab. Amlodipine 5 mg once daily for ?? days\n"
    )
    add_document("DEMO-PAT-002", {
        "document_id": "DEMO-DOC-001", "file_name": "synthetic-prescription.txt", "stored_file": "uploads/medical_documents/none",
        "content_type": "application/pdf", "file_size": len(sample_text), "document_type": "Prescription",
        "uploaded_at": to_iso(), "source": "seed", "ocr_status": "processing", "ocr_text": "", "verified": False,
        "patient_review_text": None, "patient_confirmed": False, "patient_confirmed_at": None, "clinical_validation": None,
    })
    update_document_ocr("DEMO-PAT-002", "DEMO-DOC-001", sample_text, "completed")
    extraction = extract_structured(sample_text, "Prescription")
    save_extraction("DEMO-PAT-002", "DEMO-DOC-001", extraction, build_followups(extraction, "English", "Ravi Sample"))

    print(f"Demo database created at {db_path}")
    print("Synthetic patients: " + ", ".join(p[0] for p in SYNTHETIC_PATIENTS))
    print("Demo doctors: DOC-001, DOC-002")
    print("Demo administrator: ADM-001 (demo PIN: admin-demo, override with MEDIKIOSK_ADMIN_DEMO_PIN)")
    print("DEMO-PAT-001 has a synthetic saved profile; DEMO-PAT-002 has none (shows \"Not provided\").")
    print("DEMO-PAT-002 has a synthetic prescription with an unreadable duration (OCR follow-up demo).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
