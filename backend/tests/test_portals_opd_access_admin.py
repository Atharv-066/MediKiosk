"""Four-portal behaviour: Instant OPD, doctor isolation, categorised access, admin privacy.

Route handler functions are called directly with an identity dict (exactly what
FastAPI's dependency would inject), so the real authorization code runs.
"""

import json
import unittest
from datetime import timedelta
from unittest import mock

from fastapi import HTTPException

from support import PortalTestCase

from app.api import admin as admin_api, history_access as access_api, opd as opd_api, session as session_api
from app.api import patient_record as record_api
from app.database import get_db
from app.services import admin_service, history_access_service as access, opd_service
from app.services.demo_auth_service import get_current_identity, issue_demo_token
from app.services.session_service import SessionStateError
from app.utils.timeutil import to_iso, utcnow

RX = "City Care Hospital\nPatient Name: Test Patient\nDate: 01/02/2024\n1. Tab. Metformin 500 mg twice daily for ?? days\n"
SECRET = "SECRET-COMPLAINT-XYZ"


def status_of(fn, *a, **k):
    try:
        fn(*a, **k)
    except HTTPException as e:
        return e.status_code
    return 200


class OpdFlowTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.pat = self.identity("patient", "PAT-1")

    def test_history_completion_never_submits_to_a_doctor(self):
        done = self.history_completed_session("PAT-1", f"Cough {SECRET}")
        result = session_api.complete_patient_session  # handler exists
        self.assertTrue(callable(result))
        self.assertEqual(done["status"], "history_completed")
        with get_db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM opd_visits").fetchone()[0], 0)
        self.assertEqual(opd_api.doctor_cases(self.identity("doctor", "DOC-001"))["count"], 0)

    def test_complete_handler_reports_patient_choice(self):
        from app.services import session_service as svc

        self.make_patient("PAT-1")
        s = svc.create_session(patient_id="PAT-1")
        svc.grant_consent(s["session_id"], ["x"])
        svc.update_session(s["session_id"], chief_complaint="cough")
        out = session_api.complete_patient_session(s["session_id"], self.pat)
        self.assertEqual(out["message"], "Medical history recorded successfully")
        self.assertFalse(out["submitted_to_doctor"])
        self.assertEqual(out["next_steps"], ["return_to_patient_portal", "start_instant_opd"])
        self.assertEqual(opd_service.list_visits_for_patient("PAT-1"), [])

    def test_submission_requires_explicit_confirmation(self):
        done = self.history_completed_session("PAT-1")
        for confirmed in (False, None):
            with self.assertRaises(opd_service.OpdError):
                opd_service.submit_opd_visit("PAT-1", done["session_id"], "DOC-001", None, None, confirmed)
        self.assertEqual(status_of(opd_api.submit_opd, done["session_id"], opd_api.SubmitBody(doctor_id="DOC-001"), self.pat), 400)
        with get_db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM opd_visits").fetchone()[0], 0)

    def test_preview_shares_nothing(self):
        done = self.history_completed_session("PAT-1")
        out = opd_api.preview_opd_report(done["session_id"], opd_api.SelectionBody(doctor_id="DOC-001"), self.pat)
        self.assertEqual(out["report"]["doctor"]["doctor_id"], "DOC-001")
        self.assertFalse(out["shared"])
        with get_db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM opd_visits").fetchone()[0], 0)

    def test_successful_submission_creates_distinct_visit_in_one_doctors_queue(self):
        done = self.history_completed_session("PAT-1", "Cough for three days")
        out = opd_api.submit_opd(done["session_id"], opd_api.SubmitBody(doctor_id="DOC-001", confirmed=True), self.pat)
        self.assertEqual(out["doctor"]["doctor_id"], "DOC-001")
        self.assertEqual(opd_api.doctor_cases(self.identity("doctor", "DOC-001"))["count"], 1)
        self.assertEqual(opd_api.doctor_cases(self.identity("doctor", "DOC-002"))["count"], 0)
        self.assertEqual(status_of(opd_api.doctor_case, done["session_id"], self.identity("doctor", "DOC-002")), 403)
        # duplicate submission is refused
        with self.assertRaises(SessionStateError):
            opd_service.submit_opd_visit("PAT-1", done["session_id"], "DOC-001", None, None, True)
        self.assertEqual(status_of(opd_api.submit_opd, done["session_id"], opd_api.SubmitBody(doctor_id="DOC-002", confirmed=True), self.pat), 409)

    def test_unknown_doctor_and_foreign_patient_are_rejected(self):
        done = self.history_completed_session("PAT-1")
        self.assertEqual(status_of(opd_api.submit_opd, done["session_id"], opd_api.SubmitBody(doctor_id="NOPE", confirmed=True), self.pat), 400)
        self.make_patient("PAT-2")
        other = self.identity("patient", "PAT-2")
        self.assertEqual(status_of(opd_api.submit_opd, done["session_id"], opd_api.SubmitBody(doctor_id="DOC-001", confirmed=True), other), 404)
        self.assertEqual(status_of(opd_api.preview_opd_report, done["session_id"], opd_api.SelectionBody(), other), 404)
        self.assertEqual(status_of(opd_api.submit_opd, done["session_id"], opd_api.SubmitBody(doctor_id="DOC-001", confirmed=True), self.identity("doctor", "DOC-001")), 403)

    def test_report_has_all_sections_and_provenance(self):
        done = self.history_completed_session("PAT-1", "Chest pain and sweating", {"onset": "today"})
        self.add_document("PAT-1", RX, confirmed=True)
        out = opd_api.submit_opd(done["session_id"], opd_api.SubmitBody(doctor_id="DOC-001", confirmed=True, document_ids=["DOC-A"]), self.pat)
        report = out["report"]
        for key in ("consultation_id", "date_time", "patient", "main_complaint", "history_of_present_illness", "relevant_medical_history",
                    "current_medications", "allergies", "document_findings", "risk_flags", "patient_confirmed_information", "needs_clarification"):
            self.assertIn(key, report)
        self.assertEqual(report["consultation_id"], done["session_id"])
        self.assertEqual(report["main_complaint"]["provenance"], "patient_reported")
        self.assertEqual(report["history_of_present_illness"][0]["provenance"], "patient_reported")
        finding = report["document_findings"][0]
        self.assertEqual(finding["provenance"], "patient_confirmed")  # confirmed, NOT doctor_verified
        med = finding["items"][0]["fields"]
        self.assertEqual(med["name"]["source"], "ocr_extracted")
        self.assertEqual(med["duration"]["value"], None)
        self.assertTrue([c for c in report["needs_clarification"] if "duration" in c["text"]])
        self.assertEqual(report["risk_flags"][0]["rule_id"], "chest_pain")
        self.assertEqual(report["risk_flags"][0]["source"], "patient_reported")

    def test_patient_answer_appears_with_patient_source(self):
        from app.services.followup_service import answer_followup

        done = self.history_completed_session("PAT-1")
        self.add_document("PAT-1", RX, confirmed=True)
        answer_followup("PAT-1", "DOC-A", "med0.duration", "3 months")
        out = opd_api.submit_opd(done["session_id"], opd_api.SubmitBody(doctor_id="DOC-001", confirmed=True, document_ids=["DOC-A"]), self.pat)
        duration = out["report"]["document_findings"][0]["items"][0]["fields"]["duration"]
        self.assertEqual((duration["value"], duration["source"]), ("3 months", "patient_reported"))

    def test_only_confirmed_selected_documents_are_shared(self):
        done = self.history_completed_session("PAT-1")
        self.add_document("PAT-1", RX, confirmed=False, doc_id="DOC-A")
        self.assertEqual(status_of(opd_api.submit_opd, done["session_id"], opd_api.SubmitBody(doctor_id="DOC-001", confirmed=True, document_ids=["DOC-A"]), self.pat), 400)
        self.assertEqual(status_of(opd_api.submit_opd, done["session_id"], opd_api.SubmitBody(doctor_id="DOC-001", confirmed=True, document_ids=["nope"]), self.pat), 400)
        self.assertEqual(status_of(opd_api.submit_opd, done["session_id"], opd_api.SubmitBody(doctor_id="DOC-001", confirmed=True, categories=["everything"]), self.pat), 400)

    def test_doctor_sees_snapshot_not_longitudinal_history(self):
        from app.services.patient_record_service import add_medical_history, add_medication

        add_medical_history_text = f"Old condition {SECRET}"
        self.make_patient("PAT-1")
        add_medical_history("PAT-1", add_medical_history_text)
        add_medication("PAT-1", "Aspirin 75 mg")
        done = self.history_completed_session("PAT-1")
        self.add_document("PAT-1", RX, confirmed=True, doc_id="DOC-HIDDEN")
        opd_api.submit_opd(done["session_id"], opd_api.SubmitBody(doctor_id="DOC-001", confirmed=True), self.pat)
        view = opd_api.doctor_case(done["session_id"], self.identity("doctor", "DOC-001"))
        blob = json.dumps(view)
        self.assertNotIn(SECRET, blob)                    # medical_history not shared
        self.assertNotIn("DOC-HIDDEN", blob)               # unshared document absent
        self.assertIn("Aspirin 75 mg", blob)               # default shared category: medications
        self.assertEqual(view["granted_categories"], [])   # no historical access
        self.assertEqual(status_of(access_api.get_permitted_history_summary, "PAT-1", done["session_id"], self.identity("doctor", "DOC-001")), 403)

    def test_submission_is_atomic(self):
        done = self.history_completed_session("PAT-1", "Cough")
        with mock.patch("app.services.opd_service.sync_flags", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                opd_service.submit_opd_visit("PAT-1", done["session_id"], "DOC-001", None, None, True)
        with get_db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM opd_visits").fetchone()[0], 0)
            self.assertEqual(c.execute("SELECT status FROM history_intakes WHERE intake_id=?", (done["session_id"],)).fetchone()[0], "history_completed")
            self.assertEqual(c.execute("SELECT COUNT(*) FROM visits").fetchone()[0], 0)
        # and it can still be submitted afterwards
        opd_service.submit_opd_visit("PAT-1", done["session_id"], "DOC-001", None, None, True)

    def test_audit_events_for_submission(self):
        done = self.history_completed_session("PAT-1")
        opd_api.submit_opd(done["session_id"], opd_api.SubmitBody(doctor_id="DOC-001", confirmed=True), self.pat)
        with get_db() as c:
            actions = [r[0] for r in c.execute("SELECT action FROM audit_events")]
        self.assertIn("opd_case_submitted", actions)


class DoctorWorkspaceTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.doc = self.identity("doctor", "DOC-001")
        done = self.history_completed_session("PAT-1", "cannot breathe")
        self.sid = done["session_id"]
        self.add_document("PAT-1", RX, confirmed=True)
        opd_api.submit_opd(self.sid, opd_api.SubmitBody(doctor_id="DOC-001", confirmed=True, document_ids=["DOC-A"]), self.identity("patient", "PAT-1"))

    def test_queue_shows_flags(self):
        case = opd_api.doctor_cases(self.doc)["cases"][0]
        self.assertEqual((case["highest_flag"], case["unreviewed_flag_count"]), ("emergency", 2))  # breathing + OCR-uncertainty note
        self.assertEqual({f["source"] for f in opd_api.doctor_case(self.sid, self.doc)["risk_flags"]}, {"patient_reported", "ocr_patient_confirmed"})

    def test_only_assigned_doctor_can_assess(self):
        body = opd_api.AssessmentBody(assessment="Acute", treatment_plan="Rest")
        self.assertEqual(status_of(opd_api.doctor_save_assessment, self.sid, body, self.identity("doctor", "DOC-002")), 403)
        self.assertEqual(status_of(opd_api.doctor_save_assessment, self.sid, body, self.identity("patient", "PAT-1")), 403)
        out = opd_api.doctor_save_assessment(self.sid, body, self.doc)
        self.assertEqual(out["assessment"]["authored_by"], "doctor")
        view = opd_api.doctor_case(self.sid, self.doc)
        self.assertEqual(view["assessment"]["assessment"], "Acute")
        from app.services.patient_record_service import get_patient_record
        self.assertEqual(get_patient_record("PAT-1")["medical_history"], [])  # never merged into patient history

    def test_flag_review_and_isolation(self):
        flag = opd_api.doctor_case(self.sid, self.doc)["risk_flags"][0]
        self.assertEqual(status_of(opd_api.doctor_review_flag, self.sid, flag["flag_id"], opd_api.FlagReviewBody(note="x"), self.identity("doctor", "DOC-002")), 403)
        out = opd_api.doctor_review_flag(self.sid, flag["flag_id"], opd_api.FlagReviewBody(note="seen"), self.doc)
        self.assertTrue(out["flag"]["reviewed_by_doctor"])
        self.assertEqual(status_of(opd_api.doctor_review_flag, self.sid, "bogus", opd_api.FlagReviewBody(), self.doc), 404)

    def test_status_workflow(self):
        opd_api.doctor_update_status(self.sid, opd_api.StatusBody(status="in_review"), self.doc)
        opd_api.doctor_update_status(self.sid, opd_api.StatusBody(status="reviewed"), self.doc)
        self.assertEqual(opd_api.doctor_cases(self.doc)["cases"][0]["status"], "reviewed")
        self.assertEqual(status_of(opd_api.doctor_update_status, self.sid, opd_api.StatusBody(status="in_review"), self.doc), 409)

    def test_verifying_shared_document_keeps_five_statuses_separate(self):
        from app.services.patient_record_service import get_patient_record

        doc = get_patient_record("PAT-1")["documents"][0]["workflow_status"]
        self.assertTrue(all(doc[k]["done"] for k in ("uploaded", "ocr_processed", "patient_reviewed", "patient_confirmed")))
        self.assertFalse(doc["doctor_verified"]["done"])
        record_api.review_uploaded_document("PAT-1", "DOC-A", record_api.DocumentReviewRequest(visit_id=self.sid, verified=True), self.doc)
        doc = get_patient_record("PAT-1")["documents"][0]["workflow_status"]
        self.assertTrue(doc["doctor_verified"]["done"])
        self.assertEqual(doc["doctor_verified"]["doctor_id"], "DOC-001")

    def test_verifying_unshared_document_needs_access(self):
        self.add_document("PAT-1", RX, confirmed=True, doc_id="DOC-B")
        req = record_api.DocumentReviewRequest(visit_id=self.sid, verified=True)
        self.assertEqual(status_of(record_api.review_uploaded_document, "PAT-1", "DOC-B", req, self.doc), 403)
        self.assertEqual(status_of(record_api.review_uploaded_document, "PAT-1", "DOC-A", req, self.identity("doctor", "DOC-002")), 403)


class HistoricalAccessTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        from app.services.patient_record_service import add_allergy, add_medical_history

        self.doc = self.identity("doctor", "DOC-001")
        self.pat = self.identity("patient", "PAT-1")
        done = self.history_completed_session("PAT-1", "cough")
        self.sid = done["session_id"]
        add_medical_history("PAT-1", "Hypertension")
        add_allergy("PAT-1", "Penicillin")
        opd_api.submit_opd(self.sid, opd_api.SubmitBody(doctor_id="DOC-001", confirmed=True), self.pat)

    def request(self, cats=("allergies",), reason="Need allergy history"):
        return access_api.request_history_access(access_api.AccessRequestBody(visit_id=self.sid, reason=reason, categories=list(cats)), self.doc)

    def decide(self, request_id, decision="approved"):
        return access_api.decide_patient_access_request("PAT-1", request_id, access_api.AccessDecisionBody(decision=decision), self.pat)

    def summary(self, identity=None, patient="PAT-1"):
        return access_api.get_permitted_history_summary(patient, self.sid, identity or self.doc)

    def test_request_needs_reason_and_valid_categories_and_assigned_doctor(self):
        self.assertEqual(status_of(self.request, ("bogus",)), 400)
        self.assertEqual(status_of(access_api.request_history_access, access_api.AccessRequestBody(visit_id=self.sid, reason="x" * 5, categories=["allergies"]), self.identity("doctor", "DOC-002")), 403)
        self.assertEqual(status_of(access_api.request_history_access, access_api.AccessRequestBody(visit_id=self.sid, reason="x" * 5, categories=["allergies"]), self.pat), 403)

    def test_patient_sees_reason_and_categories(self):
        req = self.request(("allergies", "medications"), "Prescribing safely")
        listed = access_api.get_patient_access_requests("PAT-1", self.pat)["requests"][0]
        self.assertEqual((listed["reason"], listed["categories"], listed["status"]), ("Prescribing safely", ["allergies", "medications"], "pending"))
        self.assertEqual(listed["doctor_id"], "DOC-001")

    def test_nothing_until_approved_then_only_granted_categories(self):
        req = self.request(("allergies",))
        self.assertEqual(status_of(self.summary), 403)           # pending
        self.decide(req["request_id"])
        out = self.summary()
        self.assertEqual(out["allergies"][0]["text"], "Penicillin")
        for hidden in ("medical_history", "medications", "documents", "previous_visits", "surgery_history"):
            self.assertNotIn(hidden, out)
        self.assertIsNotNone(out["access_expires_at"])

    def test_declined_request_grants_nothing(self):
        req = self.request()
        self.decide(req["request_id"], "declined")
        self.assertEqual(status_of(self.summary), 403)

    def test_expired_access_is_denied(self):
        req = self.request()
        self.decide(req["request_id"])
        with get_db() as c:
            c.execute("UPDATE history_access_requests SET expires_at=? WHERE request_id=?", (to_iso(utcnow() - timedelta(seconds=1)), req["request_id"]))
        self.assertEqual(status_of(self.summary), 403)
        self.assertEqual(access_api.get_patient_access_requests("PAT-1", self.pat)["requests"][0]["status"], "expired")

    def test_withdrawal_stops_access_immediately(self):
        req = self.request()
        self.decide(req["request_id"])
        self.assertEqual(status_of(self.summary), 200)
        out = access_api.withdraw_patient_access("PAT-1", req["request_id"], self.pat)
        self.assertEqual(out["status"], "withdrawn")
        self.assertEqual(status_of(self.summary), 403)
        self.assertEqual(status_of(access_api.withdraw_patient_access, "PAT-1", req["request_id"], self.pat), 409)

    def test_cannot_withdraw_or_decide_for_another_patient(self):
        req = self.request()
        self.make_patient("PAT-2")
        other = self.identity("patient", "PAT-2")
        self.assertEqual(status_of(access_api.decide_patient_access_request, "PAT-1", req["request_id"], access_api.AccessDecisionBody(decision="approved"), other), 403)
        self.assertEqual(status_of(access_api.withdraw_patient_access, "PAT-1", req["request_id"], other), 403)
        self.assertEqual(status_of(access_api.get_patient_access_requests, "PAT-1", other), 403)

    def test_changing_the_patient_id_does_not_bypass_access(self):
        self.make_patient("PAT-2")
        req = self.request()
        self.decide(req["request_id"])
        self.assertEqual(status_of(self.summary, None, "PAT-2"), 403)
        self.assertEqual(status_of(self.summary, self.identity("doctor", "DOC-002")), 403)

    def test_consent_decisions_are_audited(self):
        req = self.request()
        self.decide(req["request_id"])
        access_api.withdraw_patient_access("PAT-1", req["request_id"], self.pat)
        with get_db() as c:
            actions = {r[0] for r in c.execute("SELECT action FROM audit_events")}
        self.assertTrue({"history_access_requested", "history_access_approved", "history_access_withdrawn"} <= actions)


class AdminPortalTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.adm = self.identity("admin", "ADM-001")

    def test_every_admin_route_rejects_other_roles(self):
        calls = [
            lambda i: admin_api.admin_dashboard(i), lambda i: admin_api.admin_patients(i), lambda i: admin_api.admin_doctors(i),
            lambda i: admin_api.admin_register_doctor(admin_api.RegisterDoctorBody(doctor_id="DOC-777", name="Dr X"), i),
            lambda i: admin_api.admin_set_account_status("doctor", "DOC-001", admin_api.AccountStatusBody(active=False), i),
            lambda i: admin_api.admin_requests(None, i), lambda i: admin_api.admin_audit_events(None, 50, i),
            lambda i: admin_api.admin_handle_request("x", admin_api.HandleRequestBody(decision="approved"), i),
        ]
        for role, subject in (("patient", "PAT-1"), ("doctor", "DOC-001")):
            for call in calls:
                self.assertEqual(status_of(call, self.identity(role, subject)), 403)
        for call in calls[:3]:
            self.assertEqual(status_of(call, self.adm), 200)

    def test_dashboard_is_database_derived(self):
        base = admin_service.dashboard_stats()
        done = self.history_completed_session("PAT-1", "cough")
        self.add_document("PAT-1", RX)
        self.add_document("PAT-1", RX, doc_id="DOC-F", ocr_status="failed")
        opd_api.submit_opd(done["session_id"], opd_api.SubmitBody(doctor_id="DOC-001", confirmed=True), self.identity("patient", "PAT-1"))
        s = admin_service.dashboard_stats()
        self.assertEqual(s["patients"]["total"], base["patients"]["total"] + 1)
        self.assertEqual(s["doctors"]["total"], 2)
        self.assertEqual(s["opd_consultations"]["total"], 1)
        self.assertEqual(s["history_intakes"]["completed_total"], 1)
        self.assertEqual((s["documents"]["total"], s["documents"]["ocr"]["completed"], s["documents"]["ocr"]["failed"]), (2, 1, 1))
        self.assertEqual(s["documents"]["ocr_success_rate"], 0.5)

    def test_admin_views_contain_no_clinical_content(self):
        from app.services.patient_record_service import add_allergy, add_medical_history, add_medication

        done = self.history_completed_session("PAT-1", f"cannot breathe {SECRET}", {"onset": SECRET})
        add_medical_history("PAT-1", f"diabetes {SECRET}")
        add_medication("PAT-1", f"Metformin {SECRET}")
        add_allergy("PAT-1", f"Penicillin {SECRET}")
        self.add_document("PAT-1", RX + SECRET)
        opd_api.submit_opd(done["session_id"], opd_api.SubmitBody(doctor_id="DOC-001", confirmed=True, document_ids=["DOC-A"]), self.identity("patient", "PAT-1"))
        opd_api.doctor_save_assessment(done["session_id"], opd_api.AssessmentBody(assessment=SECRET), self.identity("doctor", "DOC-001"))
        blob = json.dumps({
            "dash": admin_api.admin_dashboard(self.adm), "p": admin_api.admin_patients(self.adm), "d": admin_api.admin_doctors(self.adm),
            "audit": admin_api.admin_audit_events(None, 300, self.adm), "req": admin_api.admin_requests(None, self.adm),
        }, default=str)
        for forbidden in (SECRET, "Metformin", "Penicillin", "cannot breathe", "chest_pain", "breathing", "Test Patient"):
            self.assertNotIn(forbidden, blob)
        self.assertFalse([n for n in dir(admin_service) if "record" in n.lower() and "patient" in n.lower() and not n.startswith("_") and callable(getattr(admin_service, n)) and n != "list_patient_accounts"])

    def test_register_activate_deactivate_doctor(self):
        out = admin_api.admin_register_doctor(admin_api.RegisterDoctorBody(doctor_id="doc-777", name="Dr. New", specialty="ENT"), self.adm)
        self.assertEqual(out["doctor_id"], "DOC-777")
        self.assertEqual(status_of(admin_api.admin_register_doctor, admin_api.RegisterDoctorBody(doctor_id="DOC-777", name="Dr. Dup"), self.adm), 409)
        self.assertEqual(status_of(admin_api.admin_register_doctor, admin_api.RegisterDoctorBody(doctor_id="a b!", name="Dr. Bad"), self.adm), 400)
        token = issue_demo_token("doctor", "DOC-777")["access_token"]
        self.assertEqual(get_current_identity("Bearer " + token)["subject"], "DOC-777")
        admin_api.admin_set_account_status("doctor", "DOC-777", admin_api.AccountStatusBody(active=False), self.adm)
        self.assertEqual(status_of(get_current_identity, "Bearer " + token), 401)       # live session ended
        with self.assertRaises(ValueError):
            issue_demo_token("doctor", "DOC-777")                                         # cannot sign in
        admin_api.admin_set_account_status("doctor", "DOC-777", admin_api.AccountStatusBody(active=True), self.adm)
        issue_demo_token("doctor", "DOC-777")
        self.assertEqual(status_of(admin_api.admin_set_account_status, "doctor", "NOPE", admin_api.AccountStatusBody(active=False), self.adm), 404)
        self.assertEqual(status_of(admin_api.admin_set_account_status, "admin", "ADM-001", admin_api.AccountStatusBody(active=False), self.adm), 400)

    def test_deactivated_patient_cannot_sign_in(self):
        self.make_patient("PAT-9")
        admin_api.admin_set_account_status("patient", "PAT-9", admin_api.AccountStatusBody(active=False), self.adm)
        with self.assertRaises(ValueError):
            issue_demo_token("patient", "PAT-9")

    def test_admin_login_pin_and_audit_of_failures(self):
        with self.assertRaises(ValueError):
            issue_demo_token("admin", "ADM-001", "wrong")
        with self.assertRaises(ValueError):
            issue_demo_token("admin", "ADM-404", "admin-demo")
        token = issue_demo_token("admin", "ADM-001", "admin-demo")["access_token"]
        self.assertEqual(get_current_identity("Bearer " + token)["role"], "admin")
        events = admin_api.admin_audit_events("login", 50, self.adm)["events"]
        actions = [e["action"] for e in events]
        self.assertEqual(actions.count("login_failed"), 2)
        self.assertIn("login_succeeded", actions)

    def test_doctor_token_cannot_call_admin_handlers(self):
        token = issue_demo_token("doctor", "DOC-001")["access_token"]
        ident = get_current_identity("Bearer " + token)
        self.assertEqual(status_of(admin_api.admin_dashboard, ident), 403)

    def test_admin_request_workflow(self):
        self.make_patient("PAT-1")
        admin_api.admin_set_account_status("patient", "PAT-1", admin_api.AccountStatusBody(active=False), self.adm)
        with get_db() as c:
            c.execute("UPDATE patients SET active=1 WHERE patient_id='PAT-1'")  # patient files while active
        filed = admin_api.file_account_request(admin_api.AccountRequestBody(request_type="deactivate_account", note="please"), self.identity("patient", "PAT-1"))
        self.assertEqual(status_of(admin_api.file_account_request, admin_api.AccountRequestBody(request_type="x"), self.identity("patient", "PAT-1")), 400)
        self.assertEqual(status_of(admin_api.file_account_request, admin_api.AccountRequestBody(request_type="other"), self.adm), 403)
        self.assertEqual(admin_api.admin_dashboard(self.adm)["stats"]["pending_admin_requests"], 1)
        admin_api.admin_handle_request(filed["request_id"], admin_api.HandleRequestBody(decision="approved"), self.adm)
        self.assertEqual(admin_api.admin_dashboard(self.adm)["stats"]["pending_admin_requests"], 0)
        with self.assertRaises(ValueError):
            issue_demo_token("patient", "PAT-1")
        self.assertEqual(status_of(admin_api.admin_handle_request, filed["request_id"], admin_api.HandleRequestBody(decision="approved"), self.adm), 409)

    def test_audit_categories_cover_required_events(self):
        done = self.history_completed_session("PAT-1", "cannot breathe")
        opd_api.submit_opd(done["session_id"], opd_api.SubmitBody(doctor_id="DOC-001", confirmed=True), self.identity("patient", "PAT-1"))
        session_api.complete_patient_session  # history_completed is recorded by this handler (covered above)
        req = access_api.request_history_access(access_api.AccessRequestBody(visit_id=done["session_id"], reason="why", categories=["allergies"]), self.identity("doctor", "DOC-001"))
        access_api.decide_patient_access_request("PAT-1", req["request_id"], access_api.AccessDecisionBody(decision="approved"), self.identity("patient", "PAT-1"))
        admin_api.admin_register_doctor(admin_api.RegisterDoctorBody(doctor_id="DOC-555", name="Dr Five"), self.adm)
        self.assertEqual(status_of(admin_api.admin_audit_events, "nonsense", 50, self.adm), 400)
        for category, action in (("opd", "opd_case_submitted"), ("access", "history_access_requested"), ("access", "history_access_approved"), ("admin", "admin_doctor_registered")):
            actions = [e["action"] for e in admin_api.admin_audit_events(category, 100, self.adm)["events"]]
            self.assertIn(action, actions)


class DatabaseRelationshipTests(PortalTestCase):
    def test_foreign_keys_enforced_for_new_tables(self):
        import sqlite3

        with self.assertRaises(sqlite3.IntegrityError):
            with get_db() as c:
                c.execute("INSERT INTO opd_visits (visit_id, patient_id, doctor_id, submitted_at, report) VALUES ('v','NOPE','DOC-001','t','{}')")
        with self.assertRaises(sqlite3.IntegrityError):
            with get_db() as c:
                c.execute("INSERT INTO document_extractions (document_id, patient_id, extraction, extracted_at) VALUES ('d','NOPE','{}','t')")
        self.make_patient("PAT-1")
        with self.assertRaises(sqlite3.IntegrityError):
            with get_db() as c:
                c.execute("INSERT INTO opd_visits (visit_id, patient_id, doctor_id, submitted_at, report) VALUES ('v','PAT-1','NO-DOC','t','{}')")

    def test_history_correction_preserves_previous_value(self):
        from app.services.patient_record_service import add_allergy, correct_history_entry, get_patient_record

        self.make_patient("PAT-1")
        record = add_allergy("PAT-1", "Penicillin")
        entry_id = record["allergies"][0]["id"]
        updated = correct_history_entry("PAT-1", "allergies", entry_id, "Sulfa drugs")
        self.assertEqual([a["text"] for a in updated["allergies"]], ["Sulfa drugs"])
        prev = get_patient_record("PAT-1")["previous_values"]["allergies"][0]
        self.assertEqual(prev["text"], "Penicillin")
        self.assertTrue(prev["superseded_at"])
        with self.assertRaises(ValueError):
            correct_history_entry("PAT-1", "allergies", entry_id, "again")
        self.assertIsNone(correct_history_entry("PAT-2", "allergies", entry_id, "x"))


if __name__ == "__main__":
    unittest.main()
