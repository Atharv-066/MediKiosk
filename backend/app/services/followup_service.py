"""OCR-driven, targeted follow-up questions.

Given the structured extraction of a document, only the *gaps* are turned into
questions: an unreadable medicine duration, a missing report date that a lab
result needs, an unreadable lab value, a document name that does not match the
profile, two documents disagreeing about a strength, or an allergy printed in a
document but absent from the confirmed history.

Rules:
* Nothing already known is asked again (confirmed history, answered questions).
* Every question can be skipped; "I don't know" and "Please confirm with my
  doctor" are always offered and are stored as explicit *unknown* answers.
* Answers are stored as patient-supplied data (``answered_by = "patient"``) in
  their own column. They never overwrite the OCR extraction and never become
  doctor-verified.
* Missing medical information is never filled with assumptions.

Question text is available in English, Hindi and Marathi. The Hindi and Marathi
wording has not been reviewed by a clinical linguist.
"""

import json
import re
from typing import Any

from app.database import get_db
from app.utils.timeutil import to_iso

SUPPORTED_LANGUAGES = {"English": "en", "Hindi": "hi", "Marathi": "mr", "en": "en", "hi": "hi", "mr": "mr"}

UNKNOWN_VALUES = {"unknown", "ask_doctor"}

_TEXT = {
    "duration": {
        "en": "The duration of {name} could not be clearly identified. Can you confirm how long you were instructed to take this medicine?",
        "hi": "दवा {name} की अवधि स्पष्ट रूप से नहीं पढ़ी जा सकी। क्या आप बता सकते हैं कि डॉक्टर ने यह दवा कितने समय तक लेने को कहा था?",
        "mr": "{name} औषधाचा कालावधी स्पष्टपणे वाचता आला नाही. डॉक्टरांनी हे औषध किती कालावधीसाठी घ्यायला सांगितले होते ते तुम्ही सांगू शकता का?",
    },
    "strength": {
        "en": "The strength of {name} is not clear in the document. Can you check the pack or prescription and tell us the strength?",
        "hi": "दवा {name} की मात्रा (स्ट्रेंथ) स्पष्ट नहीं है। क्या आप दवा के पैकेट या पर्चे को देखकर बता सकते हैं?",
        "mr": "{name} औषधाची मात्रा (स्ट्रेंथ) स्पष्ट नाही. औषधाच्या पाकिटावर किंवा चिठ्ठीवर पाहून तुम्ही सांगू शकता का?",
    },
    "frequency": {
        "en": "It is not clear how often {name} should be taken. Can you tell us how often you were told to take it?",
        "hi": "दवा {name} दिन में कितनी बार लेनी है, यह स्पष्ट नहीं है। क्या आप बता सकते हैं?",
        "mr": "{name} औषध दिवसातून किती वेळा घ्यायचे ते स्पष्ट नाही. तुम्ही सांगू शकता का?",
    },
    "report_date": {
        "en": "The date of this report could not be clearly identified. Can you confirm the report date?",
        "hi": "इस रिपोर्ट की तारीख स्पष्ट रूप से नहीं पढ़ी जा सकी। क्या आप रिपोर्ट की तारीख बता सकते हैं?",
        "mr": "या अहवालाची तारीख स्पष्टपणे वाचता आली नाही. तुम्ही अहवालाची तारीख सांगू शकता का?",
    },
    "lab_result": {
        "en": "The result for {test} could not be read clearly. Can you check your report and tell us the correct value?",
        "hi": "{test} का परिणाम स्पष्ट रूप से नहीं पढ़ा जा सका। क्या आप अपनी रिपोर्ट देखकर सही मान बता सकते हैं?",
        "mr": "{test} चा निकाल स्पष्ट वाचता आला नाही. तुमचा अहवाल पाहून योग्य मूल्य सांगू शकता का?",
    },
    "name_mismatch": {
        "en": "The name on this document ({doc_name}) is different from the name in your profile ({profile_name}). Is this document yours?",
        "hi": "इस दस्तावेज़ पर नाम ({doc_name}) आपकी प्रोफ़ाइल के नाम ({profile_name}) से अलग है। क्या यह दस्तावेज़ आपका है?",
        "mr": "या कागदपत्रावरील नाव ({doc_name}) तुमच्या प्रोफाइलमधील नावापेक्षा ({profile_name}) वेगळे आहे. हे कागदपत्र तुमचे आहे का?",
    },
    "med_conflict": {
        "en": "Two documents show different strengths for {name} ({a} and {b}). Which strength are you taking now?",
        "hi": "दो दस्तावेज़ों में {name} की मात्रा अलग है ({a} और {b})। अभी आप कौन सी मात्रा ले रहे हैं?",
        "mr": "दोन कागदपत्रांत {name} ची मात्रा वेगळी आहे ({a} आणि {b}). सध्या तुम्ही कोणती मात्रा घेत आहात?",
    },
    "allergy_add": {
        "en": "This document lists an allergy to \"{allergy}\". Is this your allergy, and should it be added to your history?",
        "hi": "दस्तावेज़ में एलर्जी \"{allergy}\" लिखी है। क्या यह आपकी एलर्जी है और क्या इसे आपके इतिहास में जोड़ा जाए?",
        "mr": "कागदपत्रात \"{allergy}\" अशी अ‍ॅलर्जी नमूद आहे. ही तुमची अ‍ॅलर्जी आहे का आणि ती तुमच्या इतिहासात जोडायची का?",
    },
}
_LABELS = {
    "unknown": {"en": "I don't know", "hi": "मुझे नहीं पता", "mr": "मला माहीत नाही"},
    "ask_doctor": {"en": "Please confirm with my doctor", "hi": "कृपया मेरे डॉक्टर से पूछें", "mr": "कृपया माझ्या डॉक्टरांना विचारा"},
    "yes": {"en": "Yes", "hi": "हाँ", "mr": "होय"},
    "no": {"en": "No", "hi": "नहीं", "mr": "नाही"},
    "skip": {"en": "Skip", "hi": "छोड़ें", "mr": "वगळा"},
}


def language_code(language: str | None) -> str:
    return SUPPORTED_LANGUAGES.get((language or "English").strip(), "en")


def label(key: str, language: str | None) -> str:
    return _LABELS[key][language_code(language)]


def _options(kind: str, language: str | None) -> list[dict[str, str]]:
    base = [{"value": "yes", "label": label("yes", language)}, {"value": "no", "label": label("no", language)}] if kind == "choice" else []
    return base + [
        {"value": "unknown", "label": label("unknown", language)},
        {"value": "ask_doctor", "label": label("ask_doctor", language)},
    ]


def _q(qid: str, qtype: str, language: str | None, kind: str, field_path: str, **fmt: str) -> dict[str, Any]:
    return {
        "id": qid,
        "type": qtype,
        "field_path": field_path,
        "question": _TEXT[qtype][language_code(language)].format(**fmt),
        "answer_kind": kind,  # "text" | "choice"
        "options": _options(kind, language),
        "skippable": True,
    }


def _norm(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()


def _confirmed_texts(confirmed_history: dict[str, list[str]] | None, key: str) -> list[str]:
    return [_norm(t) for t in (confirmed_history or {}).get(key, [])]


def _names_clearly_differ(doc_name: str, profile_name: str) -> bool:
    doc_tokens = {t for t in _norm(doc_name).split() if len(t) >= 3}
    profile_tokens = {t for t in _norm(profile_name).split() if len(t) >= 3}
    return bool(doc_tokens and profile_tokens and not (doc_tokens & profile_tokens))


def build_followups(
    extraction: dict[str, Any],
    language: str | None = "English",
    profile_name: str | None = None,
    confirmed_history: dict[str, list[str]] | None = None,
    other_extractions: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Return only the questions that are still needed for this document."""
    if not extraction or not extraction.get("readable", True):
        return []
    questions: dict[str, dict[str, Any]] = {}
    confirmed_meds = _confirmed_texts(confirmed_history, "medications")
    confirmed_allergies = _confirmed_texts(confirmed_history, "allergies")

    for index, med in enumerate(extraction.get("medications", [])):
        name = med["name"]["value"]
        if not name or med["name"]["status"] != "extracted":
            continue
        if any(_norm(name) in text for text in confirmed_meds):
            continue  # already part of the confirmed history: do not ask again
        for field in ("duration", "strength", "frequency"):
            if med[field]["status"] in {"missing", "uncertain"}:
                qid = f"med{index}.{field}"
                questions[qid] = _q(qid, field, language, "text", f"medications[{index}].{field}", name=name)

    labs = extraction.get("lab_results", [])
    date_field = extraction.get("report_date", {})
    if labs and date_field.get("status") in {"missing", "uncertain"}:
        questions["report_date"] = _q("report_date", "report_date", language, "text", "report_date")
    for index, lab in enumerate(labs):
        if lab["result"]["status"] == "uncertain":
            qid = f"lab{index}.result"
            questions[qid] = _q(qid, "lab_result", language, "text", f"lab_results[{index}].result", test=lab["test"]["value"] or "")

    doc_name = (extraction.get("patient", {}).get("name") or {}).get("value")
    if doc_name and profile_name and _names_clearly_differ(doc_name, profile_name):
        questions["name_mismatch"] = _q("name_mismatch", "name_mismatch", language, "choice", "patient.name",
                                        doc_name=doc_name, profile_name=profile_name)

    # Conflicts between documents: same medicine, different strengths.
    own = {
        _norm(m["name"]["value"]): m["strength"]["value"]
        for m in extraction.get("medications", [])
        if m["name"]["value"] and m["strength"]["value"] and m["strength"]["status"] == "extracted"
    }
    for other in other_extractions or []:
        for m in other.get("medications", []):
            key = _norm(m["name"]["value"])
            other_strength = m["strength"]["value"] if m["strength"]["status"] == "extracted" else None
            if key in own and other_strength and _norm(other_strength) != _norm(own[key]):
                qid = f"conflict.{key.replace(' ', '_')}"
                questions[qid] = _q(qid, "med_conflict", language, "text", "medications.strength",
                                    name=m["name"]["value"], a=own[key], b=other_strength)

    for index, allergy in enumerate(extraction.get("clinical", {}).get("allergies", [])):
        value = allergy["value"]
        if not value or allergy["status"] != "extracted" or value.lower().startswith("no known"):
            continue
        if any(_norm(value) in text or text in _norm(value) for text in confirmed_allergies if text):
            continue
        qid = f"allergy{index}.add"
        questions[qid] = _q(qid, "allergy_add", language, "choice", f"clinical.allergies[{index}]", allergy=value)

    return list(questions.values())


def open_followups(followups: list[dict[str, Any]], answers: dict[str, Any]) -> list[dict[str, Any]]:
    """Questions that have not been answered (an 'unknown' answer counts as answered)."""
    return [q for q in followups if q["id"] not in answers]


# ------------------------------------------------------------------
# Persistence
# ------------------------------------------------------------------

def _load_json(value: Any, default: Any) -> Any:
    try:
        return json.loads(value) if value else default
    except (TypeError, json.JSONDecodeError):
        return default


def save_extraction(
    patient_id: str,
    document_id: str,
    extraction: dict[str, Any],
    followups: list[dict[str, Any]],
    method: str = "rules-v1",
) -> None:
    """Store/replace the OCR extraction. Patient answers and corrections are preserved only
    for questions that still exist (so a re-extraction cannot resurrect stale answers)."""
    with get_db() as connection:
        existing = connection.execute(
            "SELECT followup_answers, patient_corrections FROM document_extractions WHERE document_id = ?",
            (document_id,),
        ).fetchone()
        valid_ids = {q["id"] for q in followups}
        answers = _load_json(existing["followup_answers"], {}) if existing else {}
        corrections = _load_json(existing["patient_corrections"], {}) if existing else {}
        answers = {k: v for k, v in answers.items() if k in valid_ids}
        connection.execute(
            """INSERT INTO document_extractions
               (document_id, patient_id, extraction, followups, followup_answers,
                patient_corrections, extraction_method, extracted_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(document_id) DO UPDATE SET
                 extraction = excluded.extraction, followups = excluded.followups,
                 followup_answers = excluded.followup_answers,
                 patient_corrections = excluded.patient_corrections,
                 extraction_method = excluded.extraction_method,
                 extracted_at = excluded.extracted_at""",
            (document_id, patient_id,
             json.dumps(extraction, ensure_ascii=False), json.dumps(followups, ensure_ascii=False),
             json.dumps(answers, ensure_ascii=False), json.dumps(corrections, ensure_ascii=False),
             method, to_iso()),
        )


def get_extraction_record(patient_id: str, document_id: str) -> dict[str, Any] | None:
    with get_db() as connection:
        row = connection.execute(
            "SELECT * FROM document_extractions WHERE document_id = ? AND patient_id = ?",
            (document_id, patient_id),
        ).fetchone()
    if row is None:
        return None
    followups = _load_json(row["followups"], [])
    answers = _load_json(row["followup_answers"], {})
    return {
        "document_id": row["document_id"],
        "extraction": _load_json(row["extraction"], {}),
        "extraction_method": row["extraction_method"],
        "extracted_at": row["extracted_at"],
        "followups": followups,
        "followup_answers": answers,
        "open_followups": open_followups(followups, answers),
        "patient_corrections": _load_json(row["patient_corrections"], {}),
        "answers_updated_at": row["answers_updated_at"],
        # Provenance reminder for every consumer of this record.
        "provenance": {
            "extraction": "ocr_extracted_unverified",
            "followup_answers": "patient_reported",
            "patient_corrections": "patient_reported",
        },
    }


def refresh_followups(
    patient_id: str,
    document_id: str,
    language: str | None,
    profile_name: str | None,
    confirmed_history: dict[str, list[str]] | None,
    other_extractions: list[dict[str, Any]] | None,
) -> dict[str, Any] | None:
    record = get_extraction_record(patient_id, document_id)
    if record is None:
        return None
    followups = build_followups(record["extraction"], language, profile_name, confirmed_history, other_extractions)
    with get_db() as connection:
        valid = {q["id"] for q in followups}
        answers = {k: v for k, v in record["followup_answers"].items() if k in valid}
        connection.execute(
            "UPDATE document_extractions SET followups = ?, followup_answers = ? WHERE document_id = ? AND patient_id = ?",
            (json.dumps(followups, ensure_ascii=False), json.dumps(answers, ensure_ascii=False), document_id, patient_id),
        )
    return get_extraction_record(patient_id, document_id)


class FollowupError(ValueError):
    pass


def answer_followup(patient_id: str, document_id: str, question_id: str, answer: str | None, unknown: str | None = None) -> dict[str, Any]:
    """Store a patient answer. ``unknown`` may be 'unknown' or 'ask_doctor'."""
    record = get_extraction_record(patient_id, document_id)
    if record is None:
        raise LookupError("Document extraction not found.")
    question = next((q for q in record["followups"] if q["id"] == question_id), None)
    if question is None:
        raise FollowupError("This question does not apply to this document.")
    if unknown is not None and unknown not in UNKNOWN_VALUES:
        raise FollowupError("Unknown answer type is not supported.")
    value = (answer or "").strip()
    if unknown is None and not value:
        raise FollowupError("Provide an answer, or choose 'I don't know'.")
    if unknown is None and question["answer_kind"] == "choice" and value not in {"yes", "no"}:
        raise FollowupError("Answer yes or no, or choose 'I don't know'.")
    if len(value) > 500:
        raise FollowupError("The answer is too long.")
    stored = {
        "value": None if unknown else value,
        "unknown": unknown,
        "answered_by": "patient",
        "answered_at": to_iso(),
    }
    corrections = dict(record["patient_corrections"])
    if unknown is None and question["type"] in {"duration", "strength", "frequency", "report_date", "lab_result"}:
        corrections[question["field_path"]] = {"value": value, "corrected_by": "patient", "corrected_at": stored["answered_at"]}
    answers = {**record["followup_answers"], question_id: stored}
    with get_db() as connection:
        connection.execute(
            "UPDATE document_extractions SET followup_answers = ?, patient_corrections = ?, answers_updated_at = ? "
            "WHERE document_id = ? AND patient_id = ?",
            (json.dumps(answers, ensure_ascii=False), json.dumps(corrections, ensure_ascii=False),
             stored["answered_at"], document_id, patient_id),
        )
    return get_extraction_record(patient_id, document_id)  # type: ignore[return-value]


def skip_followup(patient_id: str, document_id: str, question_id: str) -> dict[str, Any]:
    """Skipping is stored as an unknown answer so the same question is not asked again."""
    return answer_followup(patient_id, document_id, question_id, None, unknown="unknown")


# ------------------------------------------------------------------
# Field-level patient corrections (kept apart from the OCR extraction)
# ------------------------------------------------------------------

_PATH_TOKEN = re.compile(r"([A-Za-z_]+)(?:\[(\d+)\])?")


def resolve_field_path(extraction: dict[str, Any], path: str) -> dict[str, Any] | None:
    """Return the extraction field dict at a dotted path such as ``medications[0].duration``."""
    node: Any = extraction
    for part in path.split("."):
        match = _PATH_TOKEN.fullmatch(part)
        if not match:
            return None
        node = node.get(match.group(1)) if isinstance(node, dict) else None
        if match.group(2) is not None:
            index = int(match.group(2))
            node = node[index] if isinstance(node, list) and index < len(node) else None
        if node is None:
            return None
    return node if isinstance(node, dict) and {"value", "status", "confidence"} <= set(node) else None


def correct_field(patient_id: str, document_id: str, path: str, value: str) -> dict[str, Any]:
    """Store a patient-corrected value for one extracted field. The OCR extraction itself is untouched."""
    record = get_extraction_record(patient_id, document_id)
    if record is None:
        raise LookupError("Document extraction not found.")
    if resolve_field_path(record["extraction"], path) is None:
        raise FollowupError("That field does not exist in this document's extraction.")
    value = (value or "").strip()
    if not value or len(value) > 500:
        raise FollowupError("Provide a value of up to 500 characters.")
    corrections = {**record["patient_corrections"], path: {"value": value, "corrected_by": "patient", "corrected_at": to_iso(),
                                                           "original_ocr_value": resolve_field_path(record["extraction"], path)["value"]}}
    with get_db() as connection:
        connection.execute(
            "UPDATE document_extractions SET patient_corrections = ? WHERE document_id = ? AND patient_id = ?",
            (json.dumps(corrections, ensure_ascii=False), document_id, patient_id),
        )
    return get_extraction_record(patient_id, document_id)  # type: ignore[return-value]
