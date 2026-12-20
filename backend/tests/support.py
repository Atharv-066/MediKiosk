"""Shared helpers for the service-layer tests (stdlib ``unittest`` only).

These tests exercise the real services against a real temporary SQLite file;
nothing is mocked. They run with ``pytest`` or ``python -m unittest``.
"""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


class DatabaseTestCase(unittest.TestCase):
    """Gives every test a fresh, initialised SQLite database."""

    def setUp(self):
        from app import database

        self._tmp = Path(tempfile.mkdtemp(prefix="medikiosk-test-"))
        self._original_path = database.DATABASE_PATH
        database.DATABASE_PATH = self._tmp / "test.db"
        database.initialize_database()
        self.database = database

    def tearDown(self):
        self.database.DATABASE_PATH = self._original_path
        shutil.rmtree(self._tmp, ignore_errors=True)

    # -- convenience -----------------------------------------------------
    def make_patient(self, patient_id="PAT-1", name="Test Patient"):
        from app.services.patient_record_service import get_or_create_patient_record

        return get_or_create_patient_record(patient_id=patient_id, name=name, age=30, sex="Female")

    def make_completed_session(self, patient_id="PAT-1", complaint="Cough for three days"):
        from app.services import session_service as svc
        from app.services.history_intake_service import save_completed_history_intake

        self.make_patient(patient_id)
        session = svc.create_session(patient_id=patient_id)
        svc.grant_consent(session["session_id"], ["patient_history_intake"])
        svc.update_session(session["session_id"], chief_complaint=complaint)
        done = svc.complete_session(session["session_id"])
        save_completed_history_intake(done, None)
        return done

    def submit_to_opd(self, session, doctor_id="DOC-001"):
        from app.services import session_service as svc
        from app.services.history_intake_service import submit_history_intake_record
        from app.utils.timeutil import to_iso

        assert submit_history_intake_record(
            intake_id=session["session_id"],
            patient_id=session["patient_id"],
            doctor_id=doctor_id,
            chief_complaint=session.get("chief_complaint"),
            answers=session.get("answers") or {},
            red_flags=None,
            submitted_at=to_iso(),
        )
        return svc.submit_session_to_opd(session["session_id"], doctor_id)


class PortalTestCase(DatabaseTestCase):
    """Adds helpers for the four-portal tests (services and handler functions, no HTTP)."""

    def identity(self, role, subject):
        return {"role": role, "subject": subject, "token": "t"}

    def history_completed_session(self, patient_id="PAT-1", complaint="Cough for three days", answers=None, language="English"):
        from app.services import session_service as svc
        from app.services.history_intake_service import save_completed_history_intake

        self.make_patient(patient_id)
        session = svc.create_session(language=language, patient_id=patient_id)
        svc.grant_consent(session["session_id"], ["patient_history_intake"])
        svc.update_session(session["session_id"], chief_complaint=complaint)
        for field, value in (answers or {}).items():
            svc.update_session(session["session_id"], field=field, answer=value)
        done = svc.complete_session(session["session_id"])
        save_completed_history_intake(done, None)
        return done

    def add_document(self, patient_id, text, confirmed=True, doc_id="DOC-A", ocr_status="completed"):
        """Insert a document row plus its structured extraction, as the upload endpoint would."""
        from app.services.extraction_service import extract_structured
        from app.services.followup_service import build_followups, save_extraction
        from app.services.patient_record_service import add_document, update_document_ocr, review_patient_document
        from app.utils.timeutil import to_iso

        add_document(patient_id, {
            "document_id": doc_id, "file_name": f"{doc_id}.png", "stored_file": f"uploads/medical_documents/{doc_id}.png",
            "content_type": "image/png", "file_size": 10, "document_type": "Prescription", "uploaded_at": to_iso(),
            "source": "patient", "ocr_status": "processing", "ocr_text": "", "verified": False,
            "patient_review_text": None, "patient_confirmed": False, "patient_confirmed_at": None, "clinical_validation": None,
        })
        update_document_ocr(patient_id, doc_id, text, ocr_status)
        extraction = extract_structured(text, "Prescription")
        save_extraction(patient_id, doc_id, extraction, build_followups(extraction, "English", None, None, None))
        if confirmed:
            review_patient_document(patient_id, doc_id, text, True)
        return extraction
