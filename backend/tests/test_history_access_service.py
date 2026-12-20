"""Historical-access approvals: valid, expired, boundary, declined, timezone handling (Phase 4)."""

import unittest
from datetime import datetime, timedelta, timezone

from support import DatabaseTestCase
from app.services import history_access_service as acc
from app.utils.timeutil import is_expired, parse_utc, to_iso


class AccessWindow(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        self.done = self.make_completed_session("PAT-1")
        self.submit_to_opd(self.done, "DOC-001")
        self.visit = self.done["session_id"]

    def approved_request(self):
        req = acc.create_access_request("PAT-1", "DOC-001", self.visit)
        return acc.decide_access_request("PAT-1", req["request_id"], "approved")

    def test_pending_and_declined_never_grant_access(self):
        req = acc.create_access_request("PAT-1", "DOC-001", self.visit)
        self.assertFalse(acc.has_valid_access("PAT-1", "DOC-001", self.visit))
        acc.decide_access_request("PAT-1", req["request_id"], "declined")
        self.assertFalse(acc.has_valid_access("PAT-1", "DOC-001", self.visit))

    def test_approved_is_valid_until_expiry(self):
        approved = self.approved_request()
        self.assertTrue(acc.has_valid_access("PAT-1", "DOC-001", self.visit))
        expiry = parse_utc(approved["expires_at"])
        self.assertTrue(acc.has_valid_access("PAT-1", "DOC-001", self.visit, now=expiry - timedelta(seconds=1)))

    def test_boundary_exact_expiry_instant_is_expired(self):
        approved = self.approved_request()
        expiry = parse_utc(approved["expires_at"])
        self.assertFalse(acc.has_valid_access("PAT-1", "DOC-001", self.visit, now=expiry))
        self.assertFalse(acc.has_valid_access("PAT-1", "DOC-001", self.visit, now=expiry + timedelta(microseconds=1)))

    def test_expired_status_is_reported(self):
        approved = self.approved_request()
        later = parse_utc(approved["expires_at"]) + timedelta(minutes=1)
        self.assertEqual(acc.effective_status(approved, later), "expired")
        self.assertEqual(acc.effective_status(approved, later - timedelta(minutes=5)), "approved")

    def test_timestamps_without_microseconds_or_timezone_compare_correctly(self):
        """String comparison breaks on '...:00+00:00' vs '...:00.5+00:00'; datetimes do not."""
        req = acc.create_access_request("PAT-1", "DOC-001", self.visit)
        acc.decide_access_request("PAT-1", req["request_id"], "approved")
        future = (datetime.now(timezone.utc) + timedelta(minutes=10)).replace(microsecond=0)
        for stored in (future.isoformat(), future.replace(tzinfo=None).isoformat(), future.isoformat().replace("+00:00", "Z")):
            with self.database.get_db() as c:
                c.execute("UPDATE history_access_requests SET expires_at = ?", (stored,))
            self.assertTrue(acc.has_valid_access("PAT-1", "DOC-001", self.visit), stored)
        past = (datetime.now(timezone.utc) - timedelta(seconds=1)).replace(microsecond=0)
        with self.database.get_db() as c:
            c.execute("UPDATE history_access_requests SET expires_at = ?", (past.isoformat(),))
        self.assertFalse(acc.has_valid_access("PAT-1", "DOC-001", self.visit))

    def test_missing_or_garbage_expiry_is_never_valid(self):
        self.approved_request()
        for bad in (None, "", "not-a-date"):
            with self.database.get_db() as c:
                c.execute("UPDATE history_access_requests SET expires_at = ?", (bad,))
            self.assertFalse(acc.has_valid_access("PAT-1", "DOC-001", self.visit))

    def test_access_is_scoped_to_patient_doctor_and_visit(self):
        self.approved_request()
        self.assertFalse(acc.has_valid_access("PAT-1", "DOC-002", self.visit))
        self.assertFalse(acc.has_valid_access("PAT-1", "DOC-001", "other-visit"))
        self.assertFalse(acc.has_valid_access("PAT-2", "DOC-001", self.visit))

    def test_only_the_owning_patient_can_decide_and_only_once(self):
        req = acc.create_access_request("PAT-1", "DOC-001", self.visit)
        self.assertIsNone(acc.decide_access_request("PAT-OTHER", req["request_id"], "approved"))
        acc.decide_access_request("PAT-1", req["request_id"], "declined")
        with self.assertRaises(ValueError):
            acc.decide_access_request("PAT-1", req["request_id"], "approved")
        with self.assertRaises(ValueError):
            acc.decide_access_request("PAT-1", req["request_id"], "maybe")

    def test_latest_valid_expiry(self):
        self.assertIsNone(acc.latest_valid_expiry("PAT-1", "DOC-001", self.visit))
        approved = self.approved_request()
        self.assertEqual(acc.latest_valid_expiry("PAT-1", "DOC-001", self.visit), approved["expires_at"])


class AuditEvents(DatabaseTestCase):
    def test_events_are_scoped_to_one_patient(self):
        acc.record_audit("doctor", "DOC-001", "history_access_granted", "patient_history", "v1", "PAT-1")
        acc.record_audit("doctor", "DOC-001", "history_access_granted", "patient_history", "v2", "PAT-2")
        events = acc.list_audit_events("PAT-1")
        self.assertEqual([e["resource_id"] for e in events], ["v1"])
        self.assertEqual(acc.list_audit_events("PAT-NONE"), [])


class TimeUtil(unittest.TestCase):
    def test_parse_and_expiry(self):
        self.assertEqual(parse_utc("2026-01-01T00:00:00Z"), parse_utc("2026-01-01T00:00:00+00:00"))
        self.assertEqual(parse_utc("2026-01-01T05:30:00+05:30"), parse_utc("2026-01-01T00:00:00+00:00"))
        self.assertIsNone(parse_utc("garbage"))
        self.assertTrue(is_expired(None))
        self.assertTrue(to_iso().endswith("+00:00"))


if __name__ == "__main__":
    unittest.main()
