"""Risk flags: multilingual rules, severity, provenance, reassessment and doctor review."""

import unittest

from support import PortalTestCase

from app.database import get_db
from app.services.extraction_service import extract_structured
from app.services.risk_flag_service import (
    SOURCE_OCR, SOURCE_OCR_CONFIRMED, SOURCE_PATIENT, consolidate, evaluate_ocr, evaluate_patient_reported,
    list_visit_flags, review_flag, sync_flags,
)

CASES = [  # (language, text, expected rule)
    ("English", "I have chest pain and I am sweating heavily", "chest_pain"),
    ("English", "I cannot breathe", "breathing"),
    ("English", "he fainted this morning", "fainting"),
    ("English", "severe headache and slurred speech", "neurological"),
    ("English", "I am vomiting blood", "general"),
    ("Hindi", "सीने में दर्द और पसीना आ रहा है", "chest_pain"),
    ("Hindi", "सांस नहीं ले पा रहा हूँ", "breathing"),
    ("Hindi", "सीने मे दर्द और पसीना", "chest_pain"),          # missing-anusvara spelling variant
    ("Hindi", "seene mein dard aur pasina", "chest_pain"),      # speech-to-text / Latin script
    ("Hindi", "saans nahi aa rahi", "breathing"),
    ("Marathi", "छातीत दुखते आहे आणि घाम येतो", "chest_pain"),
    ("Marathi", "श्वास घेता येत नाही", "breathing"),
    ("Marathi", "chhatit dukhtay, ghaam yet aahe", "chest_pain"),
]


class RuleTests(unittest.TestCase):
    def test_every_language_case_raises_the_expected_rule_with_source(self):
        for language, text, rule in CASES:
            with self.subTest(text=text):
                flags = evaluate_patient_reported(text, {}, language)
                self.assertIn(rule, [f["rule_id"] for f in flags])
                flag = next(f for f in flags if f["rule_id"] == rule)
                self.assertEqual(flag["source"], SOURCE_PATIENT)
                for key in ("title", "trigger", "explanation", "recommended_action", "raised_at"):
                    self.assertTrue(flag[key], key)
                self.assertFalse(flag["reviewed_by_doctor"])

    def test_text_is_localised(self):
        hi = evaluate_patient_reported("सांस नहीं ले पा रहा हूँ", {}, "Hindi")[0]
        mr = evaluate_patient_reported("श्वास घेता येत नाही", {}, "Marathi")[0]
        self.assertIn("साँस", hi["title"])
        self.assertIn("श्वास", mr["title"])
        self.assertIn("112", hi["recommended_action"])

    def test_negation_history_and_absence_do_not_flag(self):
        for language, text in [("English", "no chest pain, no breathing difficulty"), ("English", "chest pain 3 years ago, resolved"),
                               ("Hindi", "सीने में दर्द नहीं है"), ("Marathi", "छातीत दुखत नाही"),
                               ("Hindi", "seene mein dard nahi hai"), ("English", "mild cough"), ("English", "")]:
            with self.subTest(text=text):
                self.assertEqual(evaluate_patient_reported(text, {}, language), [])

    def test_extreme_fever_is_emergency_and_boundary(self):
        flags = evaluate_patient_reported("fever", {"temperature": "41"}, "English")
        self.assertEqual([f["severity"] for f in flags if f["rule_id"] == "extreme_fever"], ["emergency"])
        self.assertEqual([f for f in evaluate_patient_reported("fever", {"temperature": "40.0"}, "English") if f["rule_id"] == "extreme_fever"], [])

    def test_severity_levels_and_sorting(self):
        flags = evaluate_patient_reported("fever and chest pain with sweating", {"temperature": "41"}, "English")
        self.assertEqual(flags[0]["severity"], "emergency")
        self.assertIn("emergency number", flags[0]["recommended_action"])

    def test_duplicates_are_consolidated(self):
        flags = evaluate_patient_reported("cannot breathe", {"a": "I cannot breathe", "b": "cannot breathe"}, "English")
        self.assertEqual(len(flags), 1)
        self.assertEqual(len(consolidate(flags + flags)), 1)


class OcrFlagTests(unittest.TestCase):
    TEXT = ("Allergies: Penicillin\nFasting Blood Glucose 126 mg/dL 70-100 H\nPotassium 7.1 mmol/L 3.5-5.0 CRITICAL\n"
            "Hemoglobin ?? g/dL 12-15 L\n")

    def test_ocr_flags_are_never_patient_reported(self):
        flags = evaluate_ocr(extract_structured(self.TEXT), "D1", False, "English", "report.pdf")
        self.assertTrue(flags)
        self.assertEqual({f["source"] for f in flags}, {SOURCE_OCR})

    def test_confirmed_ocr_has_its_own_source(self):
        flags = evaluate_ocr(extract_structured(self.TEXT), "D1", True, "English")
        self.assertEqual({f["source"] for f in flags}, {SOURCE_OCR_CONFIRMED})

    def test_values_come_from_the_report_not_from_us(self):
        flags = {f["rule_id"]: f for f in evaluate_ocr(extract_structured(self.TEXT), "D1", False)}
        self.assertEqual(flags["ocr_report_flag"]["severity"], "informational")
        self.assertEqual(flags["ocr_critical"]["severity"], "important")
        self.assertIn("marked 'H'", flags["ocr_report_flag"]["trigger"])

    def test_unreadable_values_are_not_interpreted_but_noted(self):
        flags = evaluate_ocr(extract_structured(self.TEXT), "D1", False)
        self.assertFalse([f for f in flags if "Hemoglobin" in f["trigger"]])
        self.assertIn("ocr_uncertain", [f["rule_id"] for f in flags])

    def test_unflagged_high_value_is_not_judged(self):
        flags = evaluate_ocr(extract_structured("HbA1c 7.1 % 4.0-5.6\n"), "D1", False)
        self.assertEqual(flags, [])

    def test_no_known_allergies_is_not_a_flag(self):
        self.assertEqual(evaluate_ocr(extract_structured("Allergies: NKDA\n"), "D1", False), [])


class PersistenceTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.make_patient("PAT-1")
        self.make_patient("PAT-2")

    def _sync(self, text, visit="V1"):
        with get_db() as c:
            return sync_flags(c, "PAT-1", visit, evaluate_patient_reported(text, {}, "English"), "patient", "PAT-1")

    def actions(self):
        with get_db() as c:
            return [r["action"] for r in c.execute("SELECT action FROM audit_events WHERE resource_type='risk_flag'")]

    def test_flags_persist_with_audit(self):
        stored = self._sync("cannot breathe")
        self.assertEqual(len(stored), 1)
        self.assertIn("risk_flag_created", self.actions())
        self.assertEqual(len(list_visit_flags("V1")), 1)

    def test_patient_correction_triggers_reassessment(self):
        self._sync("cannot breathe")
        self.assertEqual(self._sync("mild cough"), [])
        self.assertEqual(list_visit_flags("V1"), [])
        self.assertEqual(len(list_visit_flags("V1", include_superseded=True)), 1)
        self.assertIn("risk_flag_superseded", self.actions())

    def test_resync_is_idempotent_and_keeps_review(self):
        flag = self._sync("cannot breathe")[0]
        review_flag(flag["flag_id"], "DOC-001", "seen")
        again = self._sync("cannot breathe")
        self.assertEqual(len(again), 1)
        self.assertEqual(again[0]["flag_id"], flag["flag_id"])
        self.assertTrue(again[0]["reviewed_by_doctor"])

    def test_doctor_review_recorded(self):
        flag = self._sync("cannot breathe")[0]
        updated = review_flag(flag["flag_id"], "DOC-001", "Acknowledged")
        self.assertTrue(updated["reviewed_by_doctor"])
        self.assertEqual((updated["reviewed_by"], updated["review_note"]), ("DOC-001", "Acknowledged"))
        self.assertIn("risk_flag_reviewed", self.actions())
        self.assertIsNone(review_flag("missing", "DOC-001"))


if __name__ == "__main__":
    unittest.main()
