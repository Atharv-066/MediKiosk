"""OCR structured extraction and targeted follow-up questions (service level, real SQLite)."""

import json
import unittest

from support import PortalTestCase  # noqa: F401  (also puts backend/ on sys.path)

from app.services.extraction_service import extract_structured
from app.services.followup_service import (
    FollowupError, answer_followup, build_followups, correct_field, get_extraction_record,
    open_followups, save_extraction, skip_followup,
)

PRESCRIPTION = """City Care Hospital
Patient Name: Ramesh Patil
Age/Sex: 54/M
Date: 12/03/2024
Diagnosis: Type 2 Diabetes Mellitus
Allergies: Penicillin
1. Tab. Metformin 500 mg twice daily for ?? days
2. Tab. Glimepiride 1 mg 1-0-0 for 30 days
"""
LAB_NO_DATE = """Sunrise Diagnostics
Patient Name: Asha Kulkarni
Fasting Blood Glucose 126 mg/dL 70-100 H
HbA1c 7.1 % 4.0-5.6
"""


class ExtractionTests(unittest.TestCase):
    def test_prescription_fields_are_extracted(self):
        e = extract_structured(PRESCRIPTION, "Prescription")
        self.assertEqual(e["patient"]["name"]["value"], "Ramesh Patil")
        self.assertEqual(e["patient"]["age"]["value"], "54")
        self.assertEqual(e["patient"]["sex"]["value"], "Male")
        self.assertEqual(e["facility"]["value"], "City Care Hospital")
        self.assertEqual(e["clinical"]["diagnosis"]["value"], "Type 2 Diabetes Mellitus")
        self.assertEqual([a["value"] for a in e["clinical"]["allergies"]], ["Penicillin"])
        metformin, glim = e["medications"]
        self.assertEqual((metformin["name"]["value"], metformin["strength"]["value"], metformin["frequency"]["value"]),
                         ("Metformin", "500 mg", "twice daily"))
        self.assertEqual(glim["duration"]["value"], "30 days")

    def test_unreadable_duration_is_uncertain_not_a_value(self):
        metformin = extract_structured(PRESCRIPTION)["medications"][0]
        self.assertEqual(metformin["duration"]["status"], "uncertain")
        self.assertIsNone(metformin["duration"]["value"])

    def test_strength_is_never_read_as_duration(self):
        e = extract_structured("1. Tab. Omeprazole 20 mg OD")
        self.assertEqual(e["medications"][0]["duration"]["status"], "missing")

    def test_lab_values_and_report_flag_only_when_printed(self):
        labs = extract_structured(LAB_NO_DATE)["lab_results"]
        glucose, hba1c = labs
        self.assertEqual((glucose["result"]["value"], glucose["unit"]["value"], glucose["reference_range"]["value"]), ("126", "mg/dL", "70-100"))
        self.assertEqual(glucose["report_flag"]["value"], "H")
        self.assertEqual(hba1c["report_flag"]["status"], "missing")  # 7.1 is above range but the report did not mark it

    def test_unreadable_lab_result_is_uncertain(self):
        labs = extract_structured("Hemoglobin ?? g/dL 12-15").get("lab_results")
        self.assertEqual(labs[0]["result"]["status"], "uncertain")

    def test_digit_letter_confusion_is_flagged_uncertain(self):
        e = extract_structured("1. Tab. Telmisartan 4O mg OD")
        self.assertIn(e["medications"][0]["strength"]["status"], {"uncertain", "missing"})

    def test_nothing_is_invented(self):
        e = extract_structured("Follow up after two weeks. Take rest.")
        self.assertEqual(e["medications"], [])
        self.assertEqual(e["lab_results"], [])
        self.assertIsNone(e["patient"]["name"]["value"])
        self.assertEqual(e["report_date"]["status"], "missing")

    def test_empty_and_garbage_input_do_not_raise(self):
        self.assertFalse(extract_structured("")["readable"])
        self.assertFalse(extract_structured(None)["readable"])
        extract_structured("\x00\x01 ### ??? ;;; \n\n 1) \n Tab.")

    def test_multi_page_text_is_handled(self):
        text = "--- Page 1 ---\nPatient Name: A B Kumar\n--- Page 2 ---\n1. Tab. Atorvastatin 10 mg HS for 30 days"
        e = extract_structured(text)
        self.assertEqual(e["patient"]["name"]["value"], "A B Kumar")
        self.assertEqual(e["medications"][0]["name"]["value"], "Atorvastatin")

    def test_uncertain_fields_listed(self):
        self.assertIn("medications[0].duration", extract_structured(PRESCRIPTION)["uncertain_fields"])


class FollowupQuestionTests(unittest.TestCase):
    def test_only_the_unreadable_duration_is_asked(self):
        qs = build_followups(extract_structured(PRESCRIPTION), "English")
        self.assertEqual([q["id"] for q in qs if q["type"] != "allergy_add"], ["med0.duration"])
        duration = qs[0]["question"]
        self.assertIn("duration of Metformin could not be clearly identified", duration)
        self.assertIn("how long you were instructed to take this medicine", duration)

    def test_always_offers_unknown_options_and_is_skippable(self):
        q = build_followups(extract_structured(PRESCRIPTION), "English")[0]
        values = {o["value"] for o in q["options"]}
        self.assertTrue({"unknown", "ask_doctor"} <= values)
        self.assertTrue(q["skippable"])

    def test_report_date_asked_only_when_needed_and_missing(self):
        ids = [q["id"] for q in build_followups(extract_structured(LAB_NO_DATE), "English")]
        self.assertIn("report_date", ids)
        with_date = extract_structured("Date: 01/02/2024\n" + LAB_NO_DATE)
        self.assertNotIn("report_date", [q["id"] for q in build_followups(with_date, "English")])
        no_labs = extract_structured("1. Tab. Metformin 500 mg BD for 5 days")
        self.assertNotIn("report_date", [q["id"] for q in build_followups(no_labs, "English")])

    def test_confirmed_history_suppresses_duplicate_questions(self):
        qs = build_followups(extract_structured(PRESCRIPTION), "English", confirmed_history={"medications": ["Metformin 500 mg twice daily"]})
        self.assertFalse([q for q in qs if q["id"].startswith("med0")])

    def test_name_mismatch_and_allergy_questions(self):
        qs = {q["id"]: q for q in build_followups(extract_structured(PRESCRIPTION), "English", profile_name="Sunita Deshmukh")}
        self.assertIn("name_mismatch", qs)
        self.assertEqual(qs["name_mismatch"]["answer_kind"], "choice")
        self.assertIn("allergy0.add", qs)
        same = build_followups(extract_structured(PRESCRIPTION), "English", profile_name="Ramesh Patil")
        self.assertNotIn("name_mismatch", [q["id"] for q in same])
        known = build_followups(extract_structured(PRESCRIPTION), "English", confirmed_history={"allergies": ["Penicillin allergy"]})
        self.assertNotIn("allergy0.add", [q["id"] for q in known])

    def test_conflict_between_documents(self):
        a = extract_structured("1. Tab. Metformin 500 mg BD for 5 days")
        b = extract_structured("1. Tab. Metformin 850 mg BD for 5 days")
        qs = build_followups(a, "English", other_extractions=[b])
        self.assertTrue([q for q in qs if q["type"] == "med_conflict"])
        same = build_followups(a, "English", other_extractions=[a])
        self.assertFalse([q for q in same if q["type"] == "med_conflict"])

    def test_questions_are_unique(self):
        qs = build_followups(extract_structured(PRESCRIPTION + PRESCRIPTION), "English")
        self.assertEqual(len({q["id"] for q in qs}), len(qs))

    def test_hindi_and_marathi_questions(self):
        hi = build_followups(extract_structured(PRESCRIPTION), "Hindi")[0]["question"]
        mr = build_followups(extract_structured(PRESCRIPTION), "Marathi")[0]["question"]
        self.assertIn("Metformin", hi)
        self.assertIn("अवधि", hi)
        self.assertIn("कालावधी", mr)
        self.assertEqual({o["value"] for o in build_followups(extract_structured(PRESCRIPTION), "Hindi")[0]["options"]}, {"unknown", "ask_doctor"})
        self.assertEqual(build_followups(extract_structured(PRESCRIPTION), "Hindi")[0]["options"][0]["label"], "मुझे नहीं पता")


class FollowupPersistenceTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.make_patient("PAT-1", "Ramesh Patil")
        self.extraction = self.add_document("PAT-1", PRESCRIPTION, confirmed=False)

    def test_answer_is_patient_supplied_and_separate_from_ocr(self):
        before = json.dumps(get_extraction_record("PAT-1", "DOC-A")["extraction"], sort_keys=True)
        record = answer_followup("PAT-1", "DOC-A", "med0.duration", "3 months")
        after = json.dumps(record["extraction"], sort_keys=True)
        self.assertEqual(before, after, "OCR extraction must never be rewritten by a patient answer")
        answer = record["followup_answers"]["med0.duration"]
        self.assertEqual((answer["value"], answer["answered_by"]), ("3 months", "patient"))
        self.assertEqual(record["patient_corrections"]["medications[0].duration"]["value"], "3 months")
        self.assertEqual(record["provenance"]["followup_answers"], "patient_reported")
        self.assertNotIn("med0.duration", [q["id"] for q in record["open_followups"]])

    def test_i_dont_know_is_stored_not_guessed(self):
        record = answer_followup("PAT-1", "DOC-A", "med0.duration", None, unknown="ask_doctor")
        self.assertEqual(record["followup_answers"]["med0.duration"]["unknown"], "ask_doctor")
        self.assertIsNone(record["followup_answers"]["med0.duration"]["value"])
        self.assertNotIn("medications[0].duration", record["patient_corrections"])

    def test_skip_marks_question_answered(self):
        record = skip_followup("PAT-1", "DOC-A", "med0.duration")
        self.assertNotIn("med0.duration", [q["id"] for q in record["open_followups"]])

    def test_validation_errors(self):
        with self.assertRaises(FollowupError):
            answer_followup("PAT-1", "DOC-A", "med0.duration", "   ")
        with self.assertRaises(FollowupError):
            answer_followup("PAT-1", "DOC-A", "nonexistent", "x")
        with self.assertRaises(FollowupError):
            answer_followup("PAT-1", "DOC-A", "med0.duration", "x", unknown="maybe")
        with self.assertRaises(FollowupError):
            answer_followup("PAT-1", "DOC-A", "allergy0.add", "perhaps")

    def test_other_patients_cannot_answer(self):
        self.make_patient("PAT-2")
        with self.assertRaises(LookupError):
            answer_followup("PAT-2", "DOC-A", "med0.duration", "3 months")

    def test_field_correction_keeps_original_ocr_value(self):
        record = correct_field("PAT-1", "DOC-A", "medications[0].strength", "850 mg")
        c = record["patient_corrections"]["medications[0].strength"]
        self.assertEqual((c["value"], c["original_ocr_value"]), ("850 mg", "500 mg"))
        self.assertEqual(record["extraction"]["medications"][0]["strength"]["value"], "500 mg")
        with self.assertRaises(FollowupError):
            correct_field("PAT-1", "DOC-A", "medications[9].strength", "1 mg")
        with self.assertRaises(FollowupError):
            correct_field("PAT-1", "DOC-A", "../../etc", "1")

    def test_reextraction_drops_stale_answers(self):
        answer_followup("PAT-1", "DOC-A", "med0.duration", "3 months")
        extraction = extract_structured("1. Tab. Metformin 500 mg BD for 30 days")
        save_extraction("PAT-1", "DOC-A", extraction, build_followups(extraction, "English"))
        self.assertEqual(get_extraction_record("PAT-1", "DOC-A")["followup_answers"], {})


if __name__ == "__main__":
    unittest.main()
