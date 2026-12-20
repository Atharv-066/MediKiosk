"""Foreign keys, portable paths, doctor registry and persistent auth tokens (Phase 4 / 5)."""

import sqlite3
import unittest
from datetime import timedelta

from support import DatabaseTestCase
from app.services import demo_auth_service as auth
from app.services.doctor_registry import canonical_doctor_id, list_active_doctors
from app.utils.timeutil import to_iso, utcnow


class ForeignKeys(DatabaseTestCase):
    def test_foreign_keys_enforced_on_every_connection(self):
        for _ in range(2):
            with self.database.get_db() as c:
                self.assertEqual(c.execute("PRAGMA foreign_keys").fetchone()[0], 1)

    def test_orphan_rows_are_rejected(self):
        with self.assertRaises(sqlite3.IntegrityError):
            with self.database.get_db() as c:
                c.execute("INSERT INTO medications (patient_id, text, recorded_at, source) VALUES ('NOPE','x','t','s')")

    def test_orphan_check_reports_existing_violations_without_deleting(self):
        raw = sqlite3.connect(self.database.DATABASE_PATH)  # FK off, like a legacy database
        raw.execute("INSERT INTO medications (patient_id, text, recorded_at, source) VALUES ('GHOST','x','t','s')")
        raw.commit(); raw.close()
        violations = self.database.find_foreign_key_violations()
        self.assertEqual([v["table"] for v in violations], ["medications"])
        with self.database.get_db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM medications").fetchone()[0], 1)

    def test_completing_history_creates_missing_patient_row(self):
        done = self.make_completed_session("PAT-NEW")  # no pre-existing record needed
        self.assertEqual(done["status"], "history_completed")

    def test_windows_style_stored_paths_are_normalised_on_start(self):
        self.make_patient("PAT-1")
        with self.database.get_db() as c:
            c.execute(
                "INSERT INTO documents (document_id, patient_id, file_name, stored_file, uploaded_at) "
                "VALUES ('d1','PAT-1','a.pdf','uploads\\medical_documents\\d1.pdf','t')"
            )
        self.database.initialize_database()
        with self.database.get_db() as c:
            self.assertEqual(c.execute("SELECT stored_file FROM documents").fetchone()[0], "uploads/medical_documents/d1.pdf")


class DoctorRegistry(DatabaseTestCase):
    def test_seeded_and_case_insensitive(self):
        self.assertEqual(canonical_doctor_id("doc-001"), "DOC-001")
        self.assertIsNone(canonical_doctor_id("DOC-404"))
        self.assertIsNone(canonical_doctor_id(None))
        self.assertEqual([d["id"] for d in list_active_doctors()], ["DOC-001", "DOC-002"])


class AuthPersistence(DatabaseTestCase):
    def test_token_is_stored_hashed_and_survives_restart(self):
        issued = auth.issue_demo_token("patient", "PAT-1")
        token = issued["access_token"]
        with self.database.get_db() as c:
            stored = [r[0] for r in c.execute("SELECT token_hash FROM auth_sessions")]
        self.assertEqual(len(stored), 1)
        self.assertNotIn(token, stored)
        identity = auth.get_current_identity(f"Bearer {token}")
        self.assertEqual((identity["role"], identity["subject"]), ("patient", "PAT-1"))

    def test_missing_malformed_and_unknown_tokens_are_401(self):
        for header in (None, "", "Basic abc", "Bearer ", "Bearer not-a-real-token"):
            with self.assertRaises(auth.HTTPException) as ctx:
                auth.get_current_identity(header)
            self.assertEqual(ctx.exception.status_code, 401, header)

    def test_expired_token_is_rejected(self):
        token = auth.issue_demo_token("patient", "PAT-1")["access_token"]
        with self.database.get_db() as c:
            c.execute("UPDATE auth_sessions SET expires_at = ?", (to_iso(utcnow() - timedelta(seconds=1)),))
        with self.assertRaises(auth.HTTPException) as ctx:
            auth.get_current_identity(f"Bearer {token}")
        self.assertEqual(ctx.exception.status_code, 401)

    def test_logout_revokes(self):
        token = auth.issue_demo_token("doctor", "DOC-001")["access_token"]
        auth.revoke_demo_token(token)
        with self.assertRaises(auth.HTTPException):
            auth.get_current_identity(f"Bearer {token}")

    def test_doctor_login_requires_registered_doctor(self):
        with self.assertRaises(ValueError):
            auth.issue_demo_token("doctor", "DOC-777")
        self.assertEqual(auth.issue_demo_token("doctor", "doc-002")["identity"]["subject"], "DOC-002")
        with self.assertRaises(ValueError):
            auth.issue_demo_token("admin", "x")

    def test_role_and_ownership_guards(self):
        patient = {"role": "patient", "subject": "PAT-1"}
        auth.require_patient_owner("PAT-1", patient)
        with self.assertRaises(auth.HTTPException) as ctx:
            auth.require_patient_owner("PAT-2", patient)
        self.assertEqual(ctx.exception.status_code, 403)
        with self.assertRaises(auth.HTTPException):
            auth.require_role(patient, "doctor")


if __name__ == "__main__":
    unittest.main()
