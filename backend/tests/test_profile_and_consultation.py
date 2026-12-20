"""Longitudinal profile (family + personal history) versus Instant OPD consultations.

Covers the acceptance scenarios: explicit Yes/No/Unknown/Not-provided, editing without
duplicates, separate consultations, doctor display with consent, incomplete profiles,
ownership checks, and an upgrade of an existing database.
"""

import json
import unittest

from fastapi import HTTPException
from pydantic import ValidationError

from support import PortalTestCase

from app.api import history_access as access_api, opd as opd_api, patient_record as record_api
from app.database import get_db
from app.services import opd_service, profile_service as ps
from app.services.interview_engine import SKIPPED, get_next_question
from app.services.patient_record_service import get_patient_record


def status_of(fn, *a, **k):
    try:
        fn(*a, **k)
    except HTTPException as e:
        return e.status_code
    return 200


def fam(condition, status, relatives=None, **extra):
    return {"condition": condition, "status": status, "relatives": relatives or [], **extra}


def by_condition(profile, key):
    return next(c for c in profile["family_history"]["conditions"] if c["condition"] == key)


class FamilyHistoryTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.make_patient("PAT-1")

    def test_1_family_history_persists_with_relative(self):
        ps.save_family_history("PAT-1", [fam("diabetes", "yes", [{"relative": "mother", "age_at_diagnosis": 50, "notes": "on tablets"}], notes="since 2015")])
        reloaded = record_api.get_medical_profile("PAT-1", self.identity("patient", "PAT-1"))  # "leave and return"
        d = by_condition(reloaded, "diabetes")
        self.assertEqual(d["status"], "yes")
        self.assertEqual(d["relatives"], [{"relative": "mother", "age_at_diagnosis": 50, "notes": "on tablets"}])
        self.assertEqual(d["notes"], "since 2015")

    def test_2_no_unknown_and_not_provided_are_three_different_states(self):
        ps.save_family_history("PAT-1", [fam("hypertension", "no"), fam("heart_disease", "unknown")])  # cancer is skipped
        p = ps.get_profile("PAT-1")
        self.assertEqual(by_condition(p, "hypertension")["status"], "no")
        self.assertEqual(by_condition(p, "heart_disease")["status"], "unknown")
        self.assertEqual(by_condition(p, "cancer")["status"], "not_provided")
        self.assertEqual(by_condition(p, "diabetes")["status"], "not_provided")
        self.assertEqual(len({by_condition(p, k)["status"] for k in ("hypertension", "heart_disease", "cancer")}), 3)
        self.assertEqual(p["family_history"]["answered"], 2)
        with get_db() as c:  # a skipped question has no row at all
            self.assertEqual(c.execute("SELECT COUNT(*) FROM patient_family_history WHERE condition_key='cancer'").fetchone()[0], 0)

    def test_multiple_relatives_and_dedupe_of_identical_repeats(self):
        rel = [{"relative": "father"}, {"relative": "grandparent", "age_at_diagnosis": 70}, {"relative": "father"}]
        ps.save_family_history("PAT-1", [fam("cancer", "yes", rel)])
        self.assertEqual([r["relative"] for r in by_condition(ps.get_profile("PAT-1"), "cancer")["relatives"]], ["father", "grandparent"])

    def test_other_hereditary_conditions_allow_several_named_entries(self):
        ps.save_family_history("PAT-1", [fam("hereditary", "yes", [{"relative": "sibling"}], condition_name="Thalassemia"),
                                         fam("hereditary", "yes", [{"relative": "other_relative", "notes": "uncle"}], condition_name="Sickle cell disease")])
        names = sorted(h["label"] for h in ps.get_profile("PAT-1")["family_history"]["hereditary"])
        self.assertEqual(names, ["Sickle cell disease", "Thalassemia"])
        with self.assertRaises(ps.ProfileError):
            ps.save_family_history("PAT-1", [fam("hereditary", "yes")])  # needs a name

    def test_4_editing_updates_in_place_without_duplicates_or_side_effects(self):
        ps.save_family_history("PAT-1", [fam("diabetes", "yes", [{"relative": "mother"}]), fam("cancer", "no")])
        ps.save_personal_history("PAT-1", {"diet": {"value": "vegetarian"}})
        ps.save_family_history("PAT-1", [fam("diabetes", "yes", [{"relative": "mother"}, {"relative": "father", "age_at_diagnosis": 61}])])
        ps.save_family_history("PAT-1", [fam("diabetes", "yes", [{"relative": "mother"}, {"relative": "father", "age_at_diagnosis": 61}])])  # repeat
        p = ps.get_profile("PAT-1")
        self.assertEqual([r["relative"] for r in by_condition(p, "diabetes")["relatives"]], ["mother", "father"])
        self.assertEqual(by_condition(p, "cancer")["status"], "no")           # untouched
        self.assertEqual(p["personal_history"]["fields"]["diet"]["value"], "vegetarian")  # untouched
        with get_db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM patient_family_history WHERE condition_key='diabetes'").fetchone()[0], 1)

    def test_identical_resave_does_not_change_timestamps_or_audit_again(self):
        ps.save_family_history("PAT-1", [fam("diabetes", "no")])
        first = by_condition(ps.get_profile("PAT-1"), "diabetes")["updated_at"]
        ps.save_family_history("PAT-1", [fam("diabetes", "no")])
        self.assertEqual(by_condition(ps.get_profile("PAT-1"), "diabetes")["updated_at"], first)
        with get_db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM audit_events WHERE action='profile_family_history_updated'").fetchone()[0], 1)

    def test_changing_yes_to_no_requires_clearing_relatives(self):
        ps.save_family_history("PAT-1", [fam("diabetes", "yes", [{"relative": "mother"}])])
        with self.assertRaises(ps.ProfileError):
            ps.save_family_history("PAT-1", [fam("diabetes", "no", [{"relative": "mother"}])])
        ps.save_family_history("PAT-1", [fam("diabetes", "no")])
        self.assertEqual(by_condition(ps.get_profile("PAT-1"), "diabetes")["relatives"], [])

    def test_not_provided_clears_an_earlier_answer(self):
        ps.save_family_history("PAT-1", [fam("diabetes", "yes", [{"relative": "mother"}])])
        ps.save_family_history("PAT-1", [fam("diabetes", "not_provided")])
        self.assertEqual(by_condition(ps.get_profile("PAT-1"), "diabetes")["status"], "not_provided")

    def test_validation(self):
        bad = [
            [fam("diabetes", "maybe")], [fam("asthma", "yes")], [fam("diabetes", "yes", [{"relative": "cousin"}])],
            [fam("diabetes", "yes", [{"relative": "mother", "age_at_diagnosis": 300}])],
            [fam("diabetes", "yes", [{"relative": "mother", "age_at_diagnosis": "abc"}])],
            [fam("diabetes", "unknown", [{"relative": "mother"}])], [fam("diabetes", "yes", notes="x" * 600)], [], "nope",
        ]
        for entries in bad:
            with self.subTest(entries=entries):
                with self.assertRaises(ps.ProfileError):
                    ps.save_family_history("PAT-1", entries)
        with get_db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM patient_family_history").fetchone()[0], 0)

    def test_unknown_patient_is_not_found(self):
        with self.assertRaises(LookupError):
            ps.save_family_history("NOBODY", [fam("diabetes", "no")])
        self.assertIsNone(ps.get_profile("NOBODY"))


class PersonalHistoryTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.make_patient("PAT-1")

    def test_3_personal_history_persists(self):
        ps.save_personal_history("PAT-1", {
            "diet": {"value": "vegetarian"}, "sleep": {"value": "disturbed", "details": "wakes at 3 am"},
            "activity": {"value": "low"}, "smoking": {"value": "former", "duration": "8 years", "frequency": "10 a day", "details": "quit 2019"},
        })
        f = record_api.get_medical_profile("PAT-1", self.identity("patient", "PAT-1"))["personal_history"]["fields"]
        self.assertEqual(f["diet"]["value"], "vegetarian")
        self.assertEqual((f["sleep"]["value"], f["sleep"]["details"]), ("disturbed", "wakes at 3 am"))
        self.assertEqual(f["activity"]["value"], "low")
        self.assertEqual((f["smoking"]["value"], f["smoking"]["duration"], f["smoking"]["frequency"], f["smoking"]["details"]), ("former", "8 years", "10 a day", "quit 2019"))
        self.assertEqual(f["alcohol"]["value"], "not_provided")   # never answered -> not "never"
        self.assertEqual(f["tobacco"]["value"], "not_provided")

    def test_unknown_is_not_never_and_not_not_provided(self):
        ps.save_personal_history("PAT-1", {"alcohol": {"value": "unknown"}, "tobacco": {"value": "never"}})
        f = ps.get_profile("PAT-1")["personal_history"]["fields"]
        self.assertEqual((f["alcohol"]["value"], f["tobacco"]["value"], f["smoking"]["value"]), ("unknown", "never", "not_provided"))

    def test_tobacco_type_and_partial_update_keeps_others(self):
        ps.save_personal_history("PAT-1", {"tobacco": {"value": "current", "type": "chewing tobacco", "duration": "5 years"}, "diet": {"value": "mixed"}})
        ps.save_personal_history("PAT-1", {"diet": {"value": "other", "details": "mostly fruit"}})
        f = ps.get_profile("PAT-1")["personal_history"]["fields"]
        self.assertEqual(f["tobacco"]["type"], "chewing tobacco")
        self.assertEqual((f["diet"]["value"], f["diet"]["details"]), ("other", "mostly fruit"))
        with get_db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM patient_personal_history").fetchone()[0], 1)

    def test_not_provided_clears_only_that_habit(self):
        ps.save_personal_history("PAT-1", {"diet": {"value": "mixed"}, "sleep": {"value": "normal"}})
        ps.save_personal_history("PAT-1", {"diet": {"value": "not_provided"}})
        f = ps.get_profile("PAT-1")["personal_history"]["fields"]
        self.assertEqual((f["diet"]["value"], f["sleep"]["value"]), ("not_provided", "normal"))

    def test_validation(self):
        bad = [{"diet": {"value": "keto"}}, {"smoking": {"value": "sometimes"}}, {"coffee": {"value": "high"}}, {}, [],
               {"smoking": {"value": "never", "duration": "5 years"}}, {"diet": {"value": "mixed", "details": "x" * 600}}, {"diet": "mixed"}]
        for updates in bad:
            with self.subTest(updates=updates):
                with self.assertRaises(ps.ProfileError):
                    ps.save_personal_history("PAT-1", updates)

    def test_handler_partial_update_uses_only_sent_fields(self):
        from app.models.clinical import PersonalHistoryUpdate

        me = self.identity("patient", "PAT-1")
        record_api.save_personal_history("PAT-1", PersonalHistoryUpdate(diet={"value": "mixed"}), me)
        out = record_api.save_personal_history("PAT-1", PersonalHistoryUpdate(sleep={"value": "normal"}), me)
        self.assertEqual((out["personal_history"]["fields"]["diet"]["value"], out["personal_history"]["fields"]["sleep"]["value"]), ("mixed", "normal"))


class ProfileAccessTests(PortalTestCase):
    def test_only_the_owner_can_read_or_write_the_profile(self):
        from app.models.clinical import FamilyHistoryUpdate

        self.make_patient("PAT-1")
        self.make_patient("PAT-2")
        body = FamilyHistoryUpdate(entries=[fam("diabetes", "no")])
        for identity in (self.identity("patient", "PAT-2"), self.identity("doctor", "DOC-001"), self.identity("admin", "ADM-001")):
            self.assertEqual(status_of(record_api.get_medical_profile, "PAT-1", identity), 403)
            self.assertEqual(status_of(record_api.save_family_history, "PAT-1", body, identity), 403)
        self.assertEqual(status_of(record_api.save_family_history, "PAT-1", body, self.identity("patient", "PAT-1")), 200)
        with self.assertRaises(ValidationError):
            FamilyHistoryUpdate(entries=[fam("diabetes", "maybe")])

    def test_saving_the_profile_never_creates_a_consultation(self):
        self.make_patient("PAT-1")
        ps.save_family_history("PAT-1", [fam("diabetes", "yes")])
        ps.save_personal_history("PAT-1", {"diet": {"value": "mixed"}})
        with get_db() as c:
            for table in ("opd_visits", "history_intakes", "visits", "sessions"):
                self.assertEqual(c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0, table)


class InstantOpdSeparationTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.pat = self.identity("patient", "PAT-1")
        self.doc = self.identity("doctor", "DOC-001")
        self.make_patient("PAT-1")
        ps.save_family_history("PAT-1", [fam("heart_disease", "yes", [{"relative": "father", "age_at_diagnosis": 55}]), fam("diabetes", "no")])
        ps.save_personal_history("PAT-1", {"smoking": {"value": "former", "duration": "5 years"}, "diet": {"value": "vegetarian"}})
        self.profile_before = json.dumps(ps.get_profile("PAT-1"), sort_keys=True)

    def run_consultation(self, complaint, answers=None, share=None, doctor="DOC-001"):
        done = self.history_completed_session("PAT-1", complaint, answers)
        out = opd_api.submit_opd(done["session_id"], opd_api.SubmitBody(doctor_id=doctor, confirmed=True, categories=share), self.pat)
        return done["session_id"], out

    def test_interview_never_asks_family_or_lifestyle_questions(self):
        for complaint in ("chest pain", "fever", "stomach pain", "headache", "knee hurts"):
            answers, asked = {}, []
            for _ in range(20):
                step = get_next_question(complaint, answers)
                if step["completed"]:
                    break
                asked.append(step["question"].lower())
                answers[step["field"]] = "x"
            self.assertTrue(asked)
            for text in asked:
                for word in ("family", "mother", "father", "smok", "alcohol", "diet", "tobacco", "sleep", "hereditary"):
                    self.assertNotIn(word, text, complaint)

    def test_pathways_adapt_and_cover_common_fields(self):
        def fields(complaint):
            answers, out = {}, []
            while not (step := get_next_question(complaint, answers))["completed"]:
                out.append(step["field"]); answers[step["field"]] = "x"
            return out
        self.assertNotEqual(fields("chest pain"), fields("fever"))
        for complaint in ("chest pain", "fever", "stomach pain", "headache"):
            self.assertTrue({"onset", "duration", "associated_symptoms"} <= set(fields(complaint)), complaint)
        self.assertIn("radiation", fields("chest pain"))
        self.assertNotIn("radiation", fields("headache"))
        self.assertEqual(fields("my knee hurts")[0], "free_text")
        self.assertIn("duration", fields("my knee hurts"))

    def test_skipped_questions_are_recorded_not_repeated_and_not_answers(self):
        answers = {"onset": SKIPPED}
        self.assertEqual(get_next_question("fever", answers)["field"], "duration")
        self.assertTrue(get_next_question("fever", answers)["skippable"])
        self.assertFalse(get_next_question("my knee hurts", {})["skippable"])  # the complaint itself cannot be skipped
        sid, out = self.run_consultation("fever", {"onset": SKIPPED, "duration": "2 days"})
        hpi = {h["field"]: h for h in out["report"]["history_of_present_illness"]}
        self.assertTrue(hpi["onset"]["skipped"])
        self.assertEqual(hpi["onset"]["text"], "Not answered (skipped by patient)")
        self.assertEqual(hpi["duration"]["text"], "2 days")

    def test_5_and_6_consultations_are_separate_and_profile_is_untouched(self):
        sid1, out1 = self.run_consultation("fever", {"duration": "2 days"})
        sid2, out2 = self.run_consultation("headache", {"duration": "1 week"})
        self.assertNotEqual(sid1, sid2)
        cases = {c["visit_id"]: c for c in opd_api.doctor_cases(self.doc)["cases"]}
        self.assertEqual({cases[sid1]["main_complaint"], cases[sid2]["main_complaint"]}, {"fever", "headache"})
        self.assertEqual(len(opd_service.list_visits_for_patient("PAT-1")), 2)
        v1 = opd_api.doctor_case(sid1, self.doc)["report"]
        self.assertEqual(v1["main_complaint"]["text"], "fever")   # the second consultation did not overwrite the first
        self.assertEqual(json.dumps(ps.get_profile("PAT-1"), sort_keys=True), self.profile_before)
        record = get_patient_record("PAT-1")
        self.assertEqual(record["medical_history"], [])           # current complaints are not permanent history

    def test_current_data_is_marked_current_and_profile_is_not_in_the_report_by_default(self):
        sid, out = self.run_consultation("chest pain", {"duration": "1 hour"})
        report = out["report"]
        self.assertEqual(report["main_complaint"]["origin"], "current_consultation")
        self.assertTrue(all(h["origin"] == "current_consultation" for h in report["history_of_present_illness"]))
        self.assertIsNone(report["relevant_medical_history"]["family_history"])
        self.assertIsNone(report["relevant_medical_history"]["personal_history"])
        self.assertNotIn("heart_disease", json.dumps(opd_api.doctor_case(sid, self.doc)))

    def test_patient_can_choose_to_share_profile_sections_and_states_are_explicit(self):
        sid, out = self.run_consultation("chest pain", None, share=["family_history", "personal_history"])
        rmh = opd_api.doctor_case(sid, self.doc)["report"]["relevant_medical_history"]
        fam_states = {c["condition"]: c["status"] for c in rmh["family_history"]["conditions"]}
        self.assertEqual(fam_states, {"diabetes": "no", "hypertension": "not_provided", "heart_disease": "yes", "cancer": "not_provided"})
        self.assertEqual(rmh["family_history"]["conditions"][2]["origin"], "saved_profile")
        self.assertEqual(rmh["personal_history"]["fields"]["alcohol"]["value"], "not_provided")
        self.assertEqual(rmh["personal_history"]["fields"]["smoking"]["value"], "former")
        # the snapshot is frozen: a later profile edit does not rewrite what this doctor received
        ps.save_family_history("PAT-1", [fam("diabetes", "yes", [{"relative": "mother"}])])
        again = opd_api.doctor_case(sid, self.doc)["report"]["relevant_medical_history"]["family_history"]["conditions"]
        self.assertEqual({c["condition"]: c["status"] for c in again}["diabetes"], "no")

    def test_7_doctor_needs_patient_approval_for_historical_categories(self):
        sid, _ = self.run_consultation("chest pain", {"duration": "1 hour"})
        view = opd_api.doctor_case(sid, self.doc)
        self.assertEqual(view["granted_categories"], [])
        self.assertEqual(view["report"]["main_complaint"]["text"], "chest pain")
        summary = lambda ident=self.doc: access_api.get_permitted_history_summary("PAT-1", sid, ident)  # noqa: E731
        self.assertEqual(status_of(summary), 403)
        req = access_api.request_history_access(access_api.AccessRequestBody(visit_id=sid, reason="Cardiac risk assessment", categories=["family_history"]), self.doc)
        self.assertEqual(status_of(summary), 403)  # pending
        access_api.decide_patient_access_request("PAT-1", req["request_id"], access_api.AccessDecisionBody(decision="approved"), self.pat)
        out = summary()
        self.assertEqual(out["granted_categories"], ["family_history"])
        self.assertEqual({c["condition"]: c["status"] for c in out["family_history"]["conditions"]}["heart_disease"], "yes")
        self.assertNotIn("personal_history", out)      # approved category only
        self.assertNotIn("medications", out)
        self.assertEqual(status_of(summary, self.identity("doctor", "DOC-002")), 403)
        access_api.withdraw_patient_access("PAT-1", req["request_id"], self.pat)
        self.assertEqual(status_of(summary), 403)

    def test_access_category_validation_includes_profile_sections(self):
        sid, _ = self.run_consultation("fever")
        for cat in ("family_history", "personal_history"):
            access_api.request_history_access(access_api.AccessRequestBody(visit_id=sid, reason="needed", categories=[cat]), self.doc)

    def test_8_incomplete_profile_does_not_block_and_missing_is_never_no(self):
        self.make_patient("PAT-9")
        self.assertEqual(ps.get_profile("PAT-9")["family_history"]["answered"], 0)
        done = self.history_completed_session("PAT-9", "headache", {"duration": "3 days"})
        out = opd_api.submit_opd(done["session_id"], opd_api.SubmitBody(doctor_id="DOC-001", confirmed=True, categories=["family_history", "personal_history"]), self.identity("patient", "PAT-9"))
        rmh = out["report"]["relevant_medical_history"]
        self.assertEqual({c["status"] for c in rmh["family_history"]["conditions"]}, {"not_provided"})
        self.assertEqual({f["value"] for f in rmh["personal_history"]["fields"].values()}, {"not_provided"})
        self.assertNotIn('"no"', json.dumps(rmh))

    def test_failed_submission_leaves_the_profile_intact(self):
        from unittest import mock

        done = self.history_completed_session("PAT-1", "fever")
        with mock.patch("app.services.opd_service.sync_flags", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                opd_service.submit_opd_visit("PAT-1", done["session_id"], "DOC-001", ["family_history"], None, True)
        self.assertEqual(json.dumps(ps.get_profile("PAT-1"), sort_keys=True), self.profile_before)

    def test_duplicate_submission_still_blocked(self):
        sid, _ = self.run_consultation("fever")
        self.assertEqual(status_of(opd_api.submit_opd, sid, opd_api.SubmitBody(doctor_id="DOC-001", confirmed=True), self.pat), 409)

    def test_unknown_share_category_rejected(self):
        done = self.history_completed_session("PAT-1", "fever")
        self.assertEqual(status_of(opd_api.submit_opd, done["session_id"], opd_api.SubmitBody(doctor_id="DOC-001", confirmed=True, categories=["secrets"]), self.pat), 400)


class ExistingInstallationUpgradeTests(PortalTestCase):
    def test_older_database_without_profile_tables_is_upgraded_without_data_loss(self):
        self.make_patient("PAT-1")
        from app.services.patient_record_service import add_allergy, add_medical_history

        add_medical_history("PAT-1", "Hypertension")
        add_allergy("PAT-1", "Penicillin")
        done = self.history_completed_session("PAT-1", "fever")
        opd_api.submit_opd(done["session_id"], opd_api.SubmitBody(doctor_id="DOC-001", confirmed=True), self.identity("patient", "PAT-1"))
        with get_db() as c:  # simulate an install from before this feature
            c.execute("DROP TABLE patient_family_history")
            c.execute("DROP TABLE patient_personal_history")
        self.database.initialize_database()
        self.database.initialize_database()  # idempotent
        record = get_patient_record("PAT-1")
        self.assertEqual([e["text"] for e in record["medical_history"]], ["Hypertension"])
        self.assertEqual([e["text"] for e in record["allergies"]], ["Penicillin"])
        self.assertEqual(len(opd_service.list_visits_for_patient("PAT-1")), 1)
        ps.save_family_history("PAT-1", [fam("diabetes", "unknown")])
        self.assertEqual(by_condition(ps.get_profile("PAT-1"), "diabetes")["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
