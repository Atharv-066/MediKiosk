"""Red-flag engine: positive, negated, mixed, historical and multilingual input."""

import unittest

import support  # noqa: F401  (sets up sys.path)
from app.services.red_flag_engine import detect_red_flags


def flag_types(complaint, answers=None):
    return [flag["type"] for flag in detect_red_flags(complaint, answers or {})["flags"]]


class PositiveSymptoms(unittest.TestCase):
    def test_chest_pain_with_sweating_is_urgent(self):
        result = detect_red_flags("I have chest pain and sweating", {})
        self.assertTrue(result["has_red_flags"])
        self.assertEqual(result["urgency"], "urgent")
        self.assertIn("chest_pain", flag_types("I have chest pain and sweating"))

    def test_chest_pain_alone_is_not_flagged(self):
        self.assertEqual(flag_types("chest pain after exercise"), [])

    def test_cannot_breathe_is_not_mistaken_for_a_negation(self):
        self.assertIn("breathing", flag_types("I cannot breathe"))
        self.assertIn("breathing", flag_types("I can't breathe at all"))
        self.assertIn("breathing", flag_types("I am not able to breathe"))

    def test_fainting_and_bleeding(self):
        self.assertIn("fainting", flag_types("she fainted this morning"))
        self.assertIn("general", flag_types("he is vomiting blood"))

    def test_severe_headache_with_neurological_symptom(self):
        self.assertIn("neurological", flag_types("worst headache with blurred vision"))

    def test_fit_in_ordinary_speech_is_not_a_seizure(self):
        self.assertEqual(flag_types("I feel fit and fine"), [])


class Temperature(unittest.TestCase):
    def test_threshold_is_strictly_above_40(self):
        self.assertEqual(flag_types("fever", {"severity": 40.0}), [])
        result = detect_red_flags("fever", {"severity": 40.1})
        self.assertEqual(result["urgency"], "life_threatening")

    def test_headache_severity_is_never_read_as_temperature(self):
        self.assertEqual(flag_types("headache", {"severity": 10}), [])

    def test_dedicated_temperature_field(self):
        self.assertIn("extreme_fever", flag_types("unwell", {"temperature": "41.5"}))

    def test_negated_fever_does_not_use_severity_as_temperature(self):
        self.assertEqual(flag_types("no fever", {"severity": 41}), [])

    def test_fever_words_in_other_ui_languages_still_count(self):
        self.assertIn("extreme_fever", flag_types("காய்ச்சல்", {"severity": 41}))
        self.assertIn("extreme_fever", flag_types("बुखार", {"severity": 41}))


class NegatedSymptoms(unittest.TestCase):
    def test_no_and_not(self):
        self.assertEqual(flag_types("no chest pain and no sweating"), [])
        self.assertEqual(flag_types("chest pain, no sweating"), [])

    def test_denies_covers_a_whole_list(self):
        result = detect_red_flags("patient denies chest pain, sweating or fainting", {})
        self.assertFalse(result["has_red_flags"])
        self.assertCountEqual(result["negated_symptoms"], ["chest_pain", "sweating", "fainting"])

    def test_without(self):
        self.assertEqual(flag_types("without chest pain or sweating"), [])

    def test_yes_no_answers_keep_their_question_context(self):
        self.assertEqual(flag_types("chest pain", {"sweating": "no", "fainting": "No"}), [])
        self.assertIn("chest_pain", flag_types("chest pain", {"sweating": "yes"}))
        self.assertIn("fainting", flag_types("cough", {"fainting": "yes"}))


class MixedSymptoms(unittest.TestCase):
    """A negation must never suppress an urgent symptom it does not apply to."""

    def test_but_starts_a_new_clause(self):
        self.assertIn(
            "fainting", flag_types("no chest pain but she fainted this morning")
        )

    def test_negated_item_does_not_hide_a_positive_companion(self):
        self.assertIn("chest_pain", flag_types("denies shortness of breath, has chest pain and sweating"))
        self.assertIn("chest_pain", flag_types("I don't have fever, I have chest pain and sweating"))

    def test_plain_no_does_not_reach_across_and_or_comma(self):
        # Conservative: sweating stays active, so chest pain + sweating flags.
        self.assertIn("chest_pain", flag_types("chest pain, no fever, sweating heavily"))
        self.assertIn("chest_pain", flag_types("chest pain and no fever and sweating"))

    def test_uncertainty_is_not_a_denial(self):
        self.assertIn("chest_pain", flag_types("not sure if it is chest pain; sweating heavily"))

    def test_negated_symptom_reported_in_result(self):
        result = detect_red_flags("chest pain, no sweating, fainted", {})
        self.assertIn("sweating", result["negated_symptoms"])
        self.assertIn("chest_pain", [f["type"] for f in result["flags"]])


class HistoricalSymptoms(unittest.TestCase):
    def test_past_only_mention_is_not_current(self):
        result = detect_red_flags("chest pain with sweating 3 years ago", {})
        self.assertFalse(result["has_red_flags"])
        self.assertIn("chest_pain", result["historical_symptoms"])

    def test_history_of_phrase(self):
        result = detect_red_flags("history of fainting in childhood", {})
        self.assertFalse(result["has_red_flags"])

    def test_current_cue_in_same_clause_wins(self):
        # Mixed past + present in one sentence is treated as current (conservative).
        self.assertIn("chest_pain", flag_types("chest pain 3 years ago, again now with sweating"))

    def test_past_mention_does_not_hide_a_separate_current_one(self):
        self.assertIn("chest_pain", flag_types("fainted last year. Now chest pain and sweating"))


class HindiAndMarathi(unittest.TestCase):
    def test_hindi_positive(self):
        self.assertIn("chest_pain", flag_types("सीने में दर्द और पसीना आ रहा है"))
        self.assertIn("breathing", flag_types("मुझे सांस नहीं ले पा रहा"))
        self.assertIn("general", flag_types("उल्टी में खून"))
        self.assertIn("fainting", flag_types("वह बेहोश हो गया"))

    def test_hindi_negated_post_position(self):
        self.assertEqual(flag_types("सीने में दर्द नहीं है और पसीना नहीं है"), [])
        self.assertEqual(flag_types("सीने में दर्द, पसीना या बेहोशी नहीं"), [])

    def test_hindi_negation_does_not_leak_to_a_later_positive_symptom(self):
        self.assertIn("fainting", flag_types("सीने में दर्द नहीं है, लेकिन बेहोश हो गया"))
        self.assertIn("chest_pain", flag_types("पसीना आ रहा है, सीने में दर्द है"))

    def test_marathi_positive(self):
        self.assertIn("chest_pain", flag_types("छातीत दुखते आहे आणि घाम येतोय"))
        self.assertIn("breathing", flag_types("श्वास घेता येत नाही"))
        self.assertIn("general", flag_types("रक्ताची उलटी झाली"))

    def test_marathi_negated(self):
        self.assertEqual(flag_types("छातीत दुखत नाही आणि घाम नाही"), [])
        self.assertEqual(flag_types("रक्ताची उलटी नाही"), [])

    def test_marathi_mixed(self):
        self.assertIn("fainting", flag_types("छातीत दुखत नाही पण भोवळ आली"))

    def test_hindi_historical(self):
        result = detect_red_flags("पांच साल पहले सीने में दर्द था", {})
        self.assertFalse(result["has_red_flags"])
        self.assertIn("chest_pain", result["historical_symptoms"])


class ResultShape(unittest.TestCase):
    def test_result_is_labelled_decision_support(self):
        result = detect_red_flags("cough", {})
        self.assertFalse(result["has_red_flags"])
        self.assertEqual(result["urgency"], "routine")
        self.assertIn("does not diagnose", result["disclaimer"])
        self.assertIn("negated_symptoms", result)
        self.assertIn("historical_symptoms", result)

    def test_none_and_empty_inputs(self):
        self.assertFalse(detect_red_flags("", {})["has_red_flags"])
        self.assertFalse(detect_red_flags(None, {"a": None})["has_red_flags"])


if __name__ == "__main__":
    unittest.main()
