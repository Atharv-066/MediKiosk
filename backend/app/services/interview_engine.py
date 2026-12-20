from typing import Any


# -------------------------------------------------------------------
# MediKiosk Adaptive Clinical Interview Engine
#
# This engine only asks about the patient's CURRENT problem (Instant OPD).
# Long-term background (family history, lifestyle) lives in the patient's saved
# profile and is deliberately never asked here.
# -------------------------------------------------------------------

# A patient may skip a question. The skip is stored as this marker so the question is not
# asked again, and so it is never mistaken for a real answer ("no") by reports or red flags.
SKIPPED = "__skipped__"


def is_skipped(value: Any) -> bool:
    return isinstance(value, str) and value.strip() == SKIPPED


def _field(field: str, question: str, category: str = "HPI") -> dict[str, str]:
    return {"field": field, "question": question, "category": category}


_DURATION = _field("duration", "How long has this been going on, for example a few hours, days or weeks?")
_ONSET = _field("onset", "When did it start, and did it begin suddenly or slowly?")
_SEVERITY = _field("severity", "On a scale from 0 to 10, how severe is it right now? You can skip this if you are not sure.")
_AGGRAVATING = _field("aggravating_factors", "Does anything make it worse?")
_RELIEVING = _field("relieving_factors", "Does anything make it better?")
_ASSOCIATED = _field("associated_symptoms", "Do you have any other symptoms along with it?")
_PREVIOUS = _field("previous_episodes", "Have you had the same problem before? If yes, when?")

# Used when the complaint is not one of the supported pathways. Short on purpose.
GENERAL_FIELDS = [
    _field("free_text", "Please describe your main problem in your own words.", "Chief Complaint"),
    _ONSET, _DURATION, _SEVERITY, _ASSOCIATED, _PREVIOUS,
]

QUESTION_PATHWAYS = {
    "chest_pain": {
        "display_name": "Chest Pain",
        "fields": [
            {
                "field": "onset",
                "question": "When did the chest pain start?",
                "category": "HPI",
            },
            {
                "field": "duration",
                "question": "How long has the chest pain been going on, and is it constant or does it come and go?",
                "category": "HPI",
            },
            {
                "field": "location",
                "question": "Where exactly do you feel the pain?",
                "category": "HPI",
            },
            {
                "field": "character",
                "question": (
                    "How would you describe the pain, for example "
                    "pressure, burning, stabbing, or tightness?"
                ),
                "category": "HPI",
            },
            {
                "field": "severity",
                "question": "On a scale from 0 to 10, how severe is the chest pain right now?",
                "category": "HPI",
            },
            {
                "field": "radiation",
                "question": (
                    "Does the pain spread to another part of your body, "
                    "such as your arm, shoulder, jaw, back, or neck?"
                ),
                "category": "HPI",
            },
            {
                "field": "aggravating_factors",
                "question": (
                    "Does anything make the pain worse, such as walking, "
                    "breathing, eating, or movement?"
                ),
                "category": "HPI",
            },
            {
                "field": "relieving_factors",
                "question": (
                    "Does anything make the pain better, such as resting "
                    "or changing position?"
                ),
                "category": "HPI",
            },
            {
                "field": "associated_symptoms",
                "question": (
                    "Are you experiencing any other symptoms along with "
                    "the chest pain, such as breathlessness, sweating, "
                    "nausea, dizziness, or palpitations?"
                ),
                "category": "HPI",
            },
            {
                "field": "previous_episodes",
                "question": "Have you experienced similar chest pain before?",
                "category": "HPI",
            },
        ],
    },

    "fever": {
        "display_name": "Fever",
        "fields": [
            {
                "field": "onset",
                "question": "When did the fever start?",
                "category": "HPI",
            },
            {
                "field": "duration",
                "question": "How long have you had the fever?",
                "category": "HPI",
            },
            {
                "field": "severity",
                "question": "Do you know the highest temperature you measured (in °C)?",
                "category": "HPI",
            },
            {
                "field": "associated_symptoms",
                "question": (
                    "Are you experiencing any other symptoms along with "
                    "the fever?"
                ),
                "category": "HPI",
            },
            {
                "field": "previous_episodes",
                "question": "Have you had similar episodes of fever before?",
                "category": "HPI",
            },
        ],
    },

    "abdominal_pain": {
        "display_name": "Abdominal Pain",
        "fields": [
            {
                "field": "onset",
                "question": "When did the abdominal pain start?",
                "category": "HPI",
            },
            {
                "field": "duration",
                "question": "How long has the abdominal pain been going on?",
                "category": "HPI",
            },
            {
                "field": "location",
                "question": "Where exactly in your abdomen do you feel the pain?",
                "category": "HPI",
            },
            {
                "field": "character",
                "question": "How would you describe the pain?",
                "category": "HPI",
            },
            {
                "field": "severity",
                "question": "On a scale from 0 to 10, how severe is the abdominal pain right now?",
                "category": "HPI",
            },
            {
                "field": "aggravating_factors",
                "question": "Does anything make the pain worse?",
                "category": "HPI",
            },
            {
                "field": "relieving_factors",
                "question": "Does anything make the pain better?",
                "category": "HPI",
            },
            {
                "field": "associated_symptoms",
                "question": (
                    "Do you have any other symptoms such as vomiting, "
                    "diarrhoea, constipation, or loss of appetite?"
                ),
                "category": "HPI",
            },
            {
                "field": "previous_episodes",
                "question": "Have you had similar abdominal pain before?",
                "category": "HPI",
            },
        ],
    },

    "headache": {
        "display_name": "Headache",
        "fields": [
            {
                "field": "onset",
                "question": "When did the headache start?",
                "category": "HPI",
            },
            {
                "field": "duration",
                "question": "How long has the headache been going on?",
                "category": "HPI",
            },
            {
                "field": "location",
                "question": "Where on your head do you feel the headache?",
                "category": "HPI",
            },
            {
                "field": "character",
                "question": "How would you describe the headache?",
                "category": "HPI",
            },
            {
                "field": "severity",
                "question": "On a scale from 0 to 10, how severe is the headache?",
                "category": "HPI",
            },
            {
                "field": "aggravating_factors",
                "question": "Does anything make the headache worse, such as light, noise, movement or stress?",
                "category": "HPI",
            },
            {
                "field": "relieving_factors",
                "question": "Does anything make the headache better, such as rest, medicine or a dark room?",
                "category": "HPI",
            },
            {
                "field": "associated_symptoms",
                "question": (
                    "Do you have any other symptoms such as vomiting, "
                    "vision changes, weakness, dizziness, or sensitivity to light?"
                ),
                "category": "HPI",
            },
            {
                "field": "previous_episodes",
                "question": "Have you experienced similar headaches before?",
                "category": "HPI",
            },
        ],
    },
}


def normalize_complaint(complaint: str) -> str:
    """
    Match common English and supported Indian-language symptom wording
    to a language-neutral interview pathway.
    """

    text = complaint.casefold().strip()

    keyword_pathways = {
        "chest_pain": (
            "chest pain",
            "pain in chest",
            "chest discomfort",
            "सीने में दर्द",
            "छाती में दर्द",
            "छातीत दुखणे",
            "छातीत वेदना",
            "বুকে ব্যথা",
            "மார்பு வலி",
            "ఛాతీ నొప్పి",
        ),
        "fever": (
            "fever",
            "high temperature",
            "बुखार",
            "ताप",
            "ताप आला",
            "জ্বর",
            "காய்ச்சல்",
            "జ్వరం",
        ),
        "abdominal_pain": (
            "abdominal pain",
            "stomach pain",
            "belly pain",
            "पेट में दर्द",
            "पेट दर्द",
            "पोटदुखी",
            "पोटात दुखणे",
            "পেট ব্যথা",
            "வயிற்று வலி",
            "కడుపు నొప్పి",
        ),
        "headache": (
            "headache",
            "head pain",
            "सिरदर्द",
            "सिर में दर्द",
            "सर में दर्द",
            "डोकेदुखी",
            "डोक्यात दुखत आहे",
            "মাথা ব্যথা",
            "தலைவலி",
            "தலையில் வலி",
            "తలనొప్పి",
            "తల నొప్పి",
        ),
    }

    for pathway_key, keywords in keyword_pathways.items():
        if any(keyword in text for keyword in keywords):
            return pathway_key

    return "general"


def get_next_question(
    complaint: str,
    answers: dict[str, Any],
) -> dict[str, Any]:
    """
    Return the next unanswered clinical interview question.
    """

    pathway_key = normalize_complaint(complaint)

    # Unsupported symptom: a short, common sequence (description, onset, duration,
    # severity, associated symptoms, previous episodes) so the doctor still gets the basics.
    if pathway_key == "general":
        fields = GENERAL_FIELDS
    else:
        fields = QUESTION_PATHWAYS[pathway_key]["fields"]

    for item in fields:
        field = item["field"]
        value = answers.get(field)
        if is_skipped(value) and field != "free_text":
            continue  # the patient chose to skip: record it, do not ask again
        if value is None or (isinstance(value, str) and not value.strip()) or is_skipped(value):
            return {
                "completed": False,
                "question": item["question"],
                "field": field,
                "category": item["category"],
                "pathway": pathway_key,
                "skippable": field != "free_text",
            }

    return {
        "completed": True,
        "question": None,
        "field": None,
        "category": None,
        "pathway": pathway_key,
    }
