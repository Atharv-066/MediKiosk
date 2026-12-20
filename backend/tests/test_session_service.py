"""Session state machine, doctor validation and persistence (Phase 1 / 5)."""

import json
import unittest

from support import DatabaseTestCase
from app.services import session_service as svc
from app.services.history_intake_service import (
    get_history_intake,
    list_patient_history_intakes,
    submit_history_intake_record,
)


class StatusTransitions(DatabaseTestCase):
    def test_normal_lifecycle(self):
        s = svc.create_session(patient_id="PAT-1")
        sid = s["session_id"]
        self.assertEqual(svc.get_session(sid)["status"], "created")
        self.assertEqual(svc.grant_consent(sid, ["x"])["status"], "consented")
        self.assertEqual(svc.update_session(sid, chief_complaint="Cough")["status"], "interview_started")
        self.assertEqual(svc.update_session(sid, field="onset", answer="2 days")["status"], "interview_in_progress")
        done = svc.complete_session(sid)
        self.assertEqual(done["status"], "history_completed")
        self.assertIsNotNone(done["completed_at"])

    def test_complete_is_idempotent_and_keeps_first_timestamp(self):
        s = svc.create_session(patient_id="PAT-1")
        first = svc.complete_session(s["session_id"])
        second = svc.complete_session(s["session_id"])
        self.assertEqual(first["completed_at"], second["completed_at"])

    def test_completed_history_cannot_be_edited_or_reverted(self):
        s = svc.create_session(patient_id="PAT-1")
        sid = s["session_id"]
        svc.complete_session(sid)
        with self.assertRaises(svc.SessionStateError):
            svc.update_session(sid, field="onset", answer="changed")
        with self.assertRaises(svc.SessionStateError):
            svc.update_session(sid, chief_complaint="changed")
        with self.assertRaises(svc.SessionStateError):
            svc.update_patient(sid, name="Changed")
        # Consent after completion must not move the status backwards.
        self.assertEqual(svc.grant_consent(sid, ["late"])["status"], "history_completed")
        self.assertEqual(svc.get_session(sid)["status"], "history_completed")

    def test_submitted_case_cannot_be_reverted_by_any_mutation(self):
        done = self.make_completed_session()
        sid = done["session_id"]
        submitted = self.submit_to_opd(done)
        self.assertEqual(submitted["status"], "waiting")

        with self.assertRaises(svc.SessionStateError):
            svc.complete_session(sid)
        with self.assertRaises(svc.SessionStateError):
            svc.update_session(sid, field="onset", answer="x")
        self.assertEqual(svc.grant_consent(sid, ["again"])["status"], "waiting")
        self.assertEqual(svc.get_session(sid)["status"], "waiting")
        self.assertEqual(svc.get_session(sid)["doctor_id"], "DOC-001")

    def test_review_workflow_only_moves_forward(self):
        done = self.make_completed_session()
        sid = done["session_id"]
        self.submit_to_opd(done)
        self.assertEqual(svc.update_review_status(sid, "in_review")["status"], "in_review")
        self.assertEqual(svc.update_review_status(sid, "reviewed")["status"], "reviewed")
        self.assertIsNotNone(svc.get_session(sid)["reviewed_at"])
        with self.assertRaises(svc.SessionStateError):
            svc.update_review_status(sid, "waiting")
        with self.assertRaises(ValueError):
            svc.update_review_status(sid, "bogus")

    def test_review_status_rejected_before_submission(self):
        done = self.make_completed_session()
        with self.assertRaises(svc.SessionStateError):
            svc.update_review_status(done["session_id"], "reviewed")


class DoctorValidation(DatabaseTestCase):
    def test_unknown_or_inactive_doctor_is_rejected(self):
        done = self.make_completed_session()
        with self.assertRaises(svc.InvalidDoctorError):
            svc.submit_session_to_opd(done["session_id"], "DOC-999")
        with self.assertRaises(svc.InvalidDoctorError):
            svc.submit_session_to_opd(done["session_id"], "   ")
        with self.database.get_db() as c:
            c.execute("UPDATE doctors SET active = 0 WHERE doctor_id = 'DOC-002'")
        with self.assertRaises(svc.InvalidDoctorError):
            svc.submit_session_to_opd(done["session_id"], "DOC-002")
        self.assertEqual(svc.get_session(done["session_id"])["status"], "history_completed")

    def test_doctor_id_is_canonicalised(self):
        done = self.make_completed_session()
        self.assertEqual(svc.submit_session_to_opd(done["session_id"], " doc-001 ")["doctor_id"], "DOC-001")

    def test_cannot_resubmit_to_another_doctor(self):
        done = self.make_completed_session()
        self.submit_to_opd(done, "DOC-001")
        with self.assertRaises(svc.SessionStateError):
            svc.submit_session_to_opd(done["session_id"], "DOC-002")

    def test_cannot_submit_an_unfinished_interview(self):
        s = svc.create_session(patient_id="PAT-1")
        with self.assertRaises(svc.SessionStateError):
            svc.submit_session_to_opd(s["session_id"], "DOC-001")


class DoctorQueue(DatabaseTestCase):
    def test_submitted_case_is_visible_only_to_the_chosen_doctor(self):
        done = self.make_completed_session()
        self.assertEqual(svc.get_completed_sessions("DOC-001"), [])  # not submitted yet
        self.submit_to_opd(done, "DOC-001")
        self.assertEqual([c["session_id"] for c in svc.get_completed_sessions("DOC-001")], [done["session_id"]])
        self.assertEqual(svc.get_completed_sessions("DOC-002"), [])

    def test_queue_entry_survives_loss_of_the_sessions_row(self):
        """Even if the sessions row is lost, the persisted intake re-creates the queue entry."""
        done = self.make_completed_session()
        self.submit_to_opd(done, "DOC-001")
        with self.database.get_db() as c:
            c.execute("DELETE FROM sessions")
        queue = svc.get_completed_sessions("DOC-001")
        self.assertEqual(len(queue), 1)
        self.assertEqual(queue[0]["status"], "waiting")
        self.assertEqual(queue[0]["doctor_id"], "DOC-001")

    def test_review_status_survives_rehydration(self):
        from app.services.history_intake_service import update_history_intake_opd_status

        done = self.make_completed_session()
        self.submit_to_opd(done, "DOC-001")
        svc.update_review_status(done["session_id"], "in_review")
        update_history_intake_opd_status(done["session_id"], "DOC-001", "in_review")
        with self.database.get_db() as c:
            c.execute("DELETE FROM sessions")
        self.assertEqual(svc.get_completed_sessions("DOC-001")[0]["status"], "in_review")


class RestartPersistence(DatabaseTestCase):
    def test_interview_progress_survives_restart(self):
        s = svc.create_session(patient_id="PAT-1")
        sid = s["session_id"]
        svc.grant_consent(sid, ["x"])
        svc.update_session(sid, chief_complaint="Fever")
        svc.update_session(sid, field="duration", answer="2 days")
        # A "restart" drops every in-process object; only SQLite remains.
        import importlib
        importlib.reload(svc)
        restored = svc.get_session(sid)
        self.assertEqual(restored["chief_complaint"], "Fever")
        self.assertEqual(restored["answers"], {"duration": "2 days"})
        self.assertEqual(restored["status"], "interview_in_progress")

    def test_no_duplicate_visit_when_submitted_twice(self):
        done = self.make_completed_session()
        self.submit_to_opd(done)
        again = submit_history_intake_record(
            intake_id=done["session_id"], patient_id="PAT-1", doctor_id="DOC-001",
            chief_complaint="x", answers={}, red_flags=None, submitted_at="2026-01-01T00:00:00+00:00",
        )
        self.assertFalse(again)
        with self.database.get_db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM visits").fetchone()[0], 1)

    def test_completed_history_survives_restart(self):
        done = self.make_completed_session(complaint="Headache")
        intakes = list_patient_history_intakes("PAT-1")
        self.assertEqual(len(intakes), 1)
        self.assertEqual(intakes[0]["chief_complaint"], "Headache")
        self.assertEqual(get_history_intake(done["session_id"], "PAT-1")["status"], "history_completed")

    def test_session_row_is_valid_json(self):
        s = svc.create_session(patient_id="PAT-1")
        with self.database.get_db() as c:
            raw = c.execute("SELECT data FROM sessions WHERE session_id = ?", (s["session_id"],)).fetchone()[0]
        self.assertEqual(json.loads(raw)["session_id"], s["session_id"])


if __name__ == "__main__":
    unittest.main()
