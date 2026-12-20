"""Risk flags: structured, sourced, persisted and reviewable.

This layer sits on top of ``red_flag_engine`` (it does not replace it). The
engine decides *whether* a warning pattern is present in patient-reported text;
this module turns that into display-ready flags with a severity level, trigger,
source, explanation, recommended action and review state, and adds
document-based observations from OCR data.

Severity levels (most to least urgent)::

    emergency      immediate attention
    urgent         urgent clinical review
    important      important clinical attention
    informational  observation only

Flags are decision support. They are not diagnoses and not a substitute for a
doctor or emergency services. The rule set has not been clinically validated.

Sources (never merged): ``patient_reported`` (typed/spoken answers),
``ocr_extracted`` (OCR value nobody has confirmed yet) and
``ocr_patient_confirmed`` (OCR value the patient confirmed). A document value is
never treated as a patient-reported symptom.
"""

import json
from typing import Any
from uuid import uuid4

from app.database import get_db
from app.services.followup_service import language_code
from app.services.red_flag_engine import detect_red_flags
from app.utils.timeutil import to_iso

SEVERITY_ORDER = ["emergency", "urgent", "important", "informational"]
_ENGINE_SEVERITY = {"life_threatening": "emergency", "urgent": "urgent"}
# Display severity per rule. Warning signs that may need emergency care are shown as
# "emergency"; the engine's own urgency is kept as the fallback. Unreviewed clinically.
_RULE_SEVERITY = {
    "breathing": "emergency", "chest_pain": "emergency", "fainting": "emergency", "general": "emergency",
    "extreme_fever": "emergency", "neurological": "urgent",
}

SOURCE_PATIENT = "patient_reported"
SOURCE_OCR = "ocr_extracted"
SOURCE_OCR_CONFIRMED = "ocr_patient_confirmed"

_EMERGENCY_ACTION = {
    "en": "Seek immediate medical attention. If this is an emergency, call your local emergency number (112 in India) or go to the nearest emergency department. Tell the clinic staff now.",
    "hi": "तुरंत चिकित्सा सहायता लें। आपात स्थिति में 112 पर कॉल करें या नज़दीकी आपातकालीन विभाग में जाएँ। अभी क्लिनिक स्टाफ को बताएँ।",
    "mr": "ताबडतोब वैद्यकीय मदत घ्या. आणीबाणीच्या वेळी 112 वर कॉल करा किंवा जवळच्या आपत्कालीन विभागात जा. आत्ताच क्लिनिक कर्मचाऱ्यांना सांगा.",
}
_URGENT_ACTION = {
    "en": "Please tell a healthcare professional now. This should be reviewed urgently by a doctor.",
    "hi": "कृपया अभी किसी स्वास्थ्य कर्मी को बताएँ। डॉक्टर द्वारा इसकी तुरंत समीक्षा आवश्यक है।",
    "mr": "कृपया आत्ताच आरोग्य कर्मचाऱ्याला सांगा. डॉक्टरांनी याची तातडीने तपासणी करणे आवश्यक आहे.",
}
_IMPORTANT_ACTION = {
    "en": "Mention this to your doctor during the consultation.",
    "hi": "परामर्श के दौरान अपने डॉक्टर को यह बताएँ।",
    "mr": "सल्ल्यादरम्यान तुमच्या डॉक्टरांना हे सांगा.",
}
_INFO_ACTION = {
    "en": "No immediate action. Your doctor can review this observation.",
    "hi": "तुरंत किसी कार्रवाई की आवश्यकता नहीं। आपके डॉक्टर इस अवलोकन की समीक्षा कर सकते हैं।",
    "mr": "तातडीने कारवाईची गरज नाही. तुमचे डॉक्टर या निरीक्षणाचा आढावा घेऊ शकतात.",
}

# rule_id -> (title, explanation) per language. Explanations say *why* the flag was raised.
_RULES: dict[str, dict[str, tuple[str, str]]] = {
    "chest_pain": {
        "en": ("Chest pain with other warning symptoms", "Chest pain was reported together with breathing difficulty, sweating or fainting. This combination needs prompt clinical attention."),
        "hi": ("सीने में दर्द के साथ अन्य चेतावनी लक्षण", "सीने में दर्द के साथ साँस की तकलीफ़, पसीना या बेहोशी बताई गई है। इस संयोजन पर शीघ्र चिकित्सकीय ध्यान आवश्यक है।"),
        "mr": ("छातीत दुखण्यासोबत इतर इशारा लक्षणे", "छातीत दुखण्यासोबत श्वास घेण्यास त्रास, घाम किंवा भोवळ नोंदवली आहे. या संयोजनाकडे तातडीने वैद्यकीय लक्ष आवश्यक आहे."),
    },
    "breathing": {
        "en": ("Severe difficulty breathing", "The patient described being unable to breathe or very severe breathing difficulty."),
        "hi": ("साँस लेने में गंभीर तकलीफ़", "मरीज ने साँस न ले पाने या बहुत गंभीर साँस की तकलीफ़ बताई है।"),
        "mr": ("श्वास घेण्यास तीव्र त्रास", "रुग्णाने श्वास घेता येत नसल्याचे किंवा अतिशय तीव्र श्वास त्रास असल्याचे सांगितले आहे."),
    },
    "fainting": {
        "en": ("Fainting or loss of consciousness", "Fainting, passing out or being unresponsive was reported."),
        "hi": ("बेहोशी या होश खोना", "बेहोश होना, गिर जाना या प्रतिक्रिया न देना बताया गया है।"),
        "mr": ("भोवळ किंवा शुद्ध हरपणे", "भोवळ येणे, बेशुद्ध होणे किंवा प्रतिसाद न देणे नोंदवले आहे."),
    },
    "neurological": {
        "en": ("Severe headache with a neurological symptom", "A severe headache was reported together with weakness, numbness, confusion, speech/vision change or seizure."),
        "hi": ("तेज़ सिरदर्द के साथ तंत्रिका संबंधी लक्षण", "तेज़ सिरदर्द के साथ कमज़ोरी, सुन्नपन, भ्रम, बोलने/देखने में बदलाव या दौरा बताया गया है।"),
        "mr": ("तीव्र डोकेदुखीसह मज्जासंस्थेशी संबंधित लक्षण", "तीव्र डोकेदुखीसोबत अशक्तपणा, बधिरता, गोंधळ, बोलण्या/दिसण्यात बदल किंवा आकडी नोंदवली आहे."),
    },
    "general": {
        "en": ("Potentially serious symptom", "Severe bleeding, vomiting or coughing blood, black stool, seizure or unresponsiveness was reported."),
        "hi": ("संभावित गंभीर लक्षण", "गंभीर रक्तस्राव, खून की उल्टी/खाँसी, काला मल, दौरा या प्रतिक्रिया न देना बताया गया है।"),
        "mr": ("संभाव्य गंभीर लक्षण", "तीव्र रक्तस्राव, रक्ताची उलटी/खोकला, काळा मल, आकडी किंवा प्रतिसाद न देणे नोंदवले आहे."),
    },
    "extreme_fever": {
        "en": ("Very high body temperature", "A body temperature above 40.0 °C was reported."),
        "hi": ("बहुत अधिक शारीरिक तापमान", "40.0 °C से अधिक शारीरिक तापमान बताया गया है।"),
        "mr": ("शरीराचे अत्यंत जास्त तापमान", "40.0 °C पेक्षा जास्त शरीराचे तापमान नोंदवले आहे."),
    },
    "ocr_report_flag": {
        "en": ("Laboratory value marked abnormal in the report", "The uploaded report itself marks this value as outside its reference range. MediKiosk did not judge the value; this is copied from the document."),
        "hi": ("रिपोर्ट में असामान्य चिह्नित प्रयोगशाला मान", "अपलोड की गई रिपोर्ट ने स्वयं इस मान को सामान्य सीमा से बाहर चिह्नित किया है। MediKiosk ने मान का आकलन नहीं किया; यह दस्तावेज़ से लिया गया है।"),
        "mr": ("अहवालात असामान्य म्हणून चिन्हांकित प्रयोगशाळा मूल्य", "अपलोड केलेल्या अहवालानेच हे मूल्य संदर्भ मर्यादेबाहेर असल्याचे दर्शवले आहे. MediKiosk ने मूल्याचे मूल्यमापन केले नाही; हे दस्तावेजातून घेतले आहे."),
    },
    "ocr_critical": {
        "en": ("Report marks a value as critical", "The uploaded report labels this value as critical. This is copied from the document and has not been verified."),
        "hi": ("रिपोर्ट ने एक मान को गंभीर बताया है", "अपलोड की गई रिपोर्ट इस मान को गंभीर (क्रिटिकल) बताती है। यह दस्तावेज़ से लिया गया है और सत्यापित नहीं है।"),
        "mr": ("अहवालात एक मूल्य गंभीर म्हणून नमूद", "अपलोड केलेला अहवाल हे मूल्य गंभीर (क्रिटिकल) असल्याचे नमूद करतो. हे दस्तावेजातून घेतले आहे आणि पडताळलेले नाही."),
    },
    "ocr_allergy": {
        "en": ("Allergy mentioned in a document", "A document lists an allergy. It is shown for the doctor's attention until the patient confirms it."),
        "hi": ("दस्तावेज़ में एलर्जी का उल्लेख", "एक दस्तावेज़ में एलर्जी लिखी है। मरीज द्वारा पुष्टि होने तक यह डॉक्टर के ध्यान के लिए दिखाई जा रही है।"),
        "mr": ("कागदपत्रात अ‍ॅलर्जीचा उल्लेख", "एका कागदपत्रात अ‍ॅलर्जी नमूद आहे. रुग्णाने पुष्टी करेपर्यंत ती डॉक्टरांच्या लक्षासाठी दाखवली आहे."),
    },
    "ocr_uncertain": {
        "en": ("Some document values could not be read reliably", "Parts of an uploaded document were unreadable or ambiguous. They are not treated as valid results."),
        "hi": ("दस्तावेज़ के कुछ मान भरोसेमंद ढंग से नहीं पढ़े जा सके", "अपलोड किए गए दस्तावेज़ के कुछ भाग अपठनीय या अस्पष्ट थे। उन्हें मान्य परिणाम नहीं माना गया है।"),
        "mr": ("दस्तावेजातील काही मूल्ये विश्वासार्हपणे वाचता आली नाहीत", "अपलोड केलेल्या दस्तावेजाचे काही भाग अवाचनीय किंवा अस्पष्ट होते. ते वैध निकाल मानलेले नाहीत."),
    },
}

_SYMPTOM_LABELS = {
    "chest_pain": "chest pain", "breathing_difficulty": "breathing difficulty", "severe_breathing": "cannot breathe / severe breathing difficulty",
    "sweating": "sweating", "fainting": "fainting", "unconscious": "unresponsive / unconscious", "severe_headache": "severe headache",
    "neurological": "neurological symptom", "seizure": "seizure", "severe_bleeding": "severe bleeding / blood loss", "fever_temperature": "body temperature",
}


def _action_for(severity: str, lang: str) -> str:
    return {"emergency": _EMERGENCY_ACTION, "urgent": _URGENT_ACTION, "important": _IMPORTANT_ACTION}.get(severity, _INFO_ACTION)[lang]


def _flag(rule_id: str, severity: str, source: str, trigger: str, lang: str, context: str | None = None,
          document_id: str | None = None) -> dict[str, Any]:
    title, explanation = _RULES[rule_id][lang]
    return {
        "rule_id": rule_id,
        "severity": severity,
        "title": title,
        "trigger": trigger,
        "source": source,
        "source_context": context,
        "document_id": document_id,
        "explanation": explanation,
        "recommended_action": _action_for(severity, lang),
        "language": lang,
        "raised_at": to_iso(),
        "reviewed_by_doctor": False,
    }


def severity_rank(severity: str) -> int:
    return SEVERITY_ORDER.index(severity) if severity in SEVERITY_ORDER else len(SEVERITY_ORDER)


def evaluate_patient_reported(complaint: str | None, answers: dict[str, Any] | None, language: str | None = "English",
                              context: str = "Patient-reported symptom during history-taking") -> list[dict[str, Any]]:
    """Run the existing rule-based engine and return structured flags (source: patient_reported)."""
    lang = language_code(language)
    result = detect_red_flags(complaint or "", answers or {})
    flags = []
    for item in result.get("flags", []):
        rule_id = item["type"]
        if rule_id not in _RULES:
            continue
        severity = _RULE_SEVERITY.get(rule_id) or _ENGINE_SEVERITY.get(item.get("severity"), "urgent")
        labels = [_SYMPTOM_LABELS.get(t, t) for t in item.get("triggers", [])]
        trigger = "Patient reports: " + ", ".join(labels) if labels else item.get("message", "")
        if item.get("value") is not None:
            trigger = f"Patient reports body temperature of {item['value']:.1f} °C"
        flags.append(_flag(rule_id, severity, SOURCE_PATIENT, trigger, lang, context))
    return consolidate(flags)


def evaluate_ocr(extraction: dict[str, Any] | None, document_id: str | None, patient_confirmed: bool,
                 language: str | None = "English", document_label: str | None = None) -> list[dict[str, Any]]:
    """Document-based observations. OCR never becomes a patient-reported symptom."""
    if not extraction:
        return []
    lang = language_code(language)
    source = SOURCE_OCR_CONFIRMED if patient_confirmed else SOURCE_OCR
    where = f"Document: {document_label}" if document_label else "Uploaded document"
    flags: list[dict[str, Any]] = []
    for lab in extraction.get("lab_results", []):
        if lab["result"]["status"] != "extracted":
            continue  # unreadable values are never interpreted
        marker = (lab["report_flag"].get("value") or "").upper()
        test = lab["test"]["value"] or "test"
        value = f"{lab['result']['value']} {lab['unit']['value'] or ''}".strip()
        ref = lab["reference_range"]["value"]
        trigger = f"{test}: {value}" + (f" (reference {ref})" if ref else "") + f" — marked '{marker}' in the report"
        if marker == "CRITICAL":
            flags.append(_flag("ocr_critical", "important", source, trigger, lang, where, document_id))
        elif marker in {"H", "HIGH", "L", "LOW", "ABNORMAL", "*"}:
            flags.append(_flag("ocr_report_flag", "informational", source, trigger, lang, where, document_id))
    for allergy in extraction.get("clinical", {}).get("allergies", []):
        value = allergy.get("value") or ""
        if allergy.get("status") == "extracted" and value and not value.lower().startswith("no known"):
            flags.append(_flag("ocr_allergy", "important", source, f"Allergy listed: {value}", lang, where, document_id))
    uncertain = extraction.get("uncertain_fields") or []
    if uncertain:
        flags.append(_flag("ocr_uncertain", "informational", source, f"{len(uncertain)} unreadable or ambiguous value(s)", lang, where, document_id))
    return consolidate(flags)


def consolidate(flags: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One flag per (rule, source, document, trigger); keep the more urgent when duplicated. Sorted by severity."""
    best: dict[tuple, dict[str, Any]] = {}
    for flag in flags:
        key = (flag["rule_id"], flag["source"], flag.get("document_id"), flag["trigger"])
        if key not in best or severity_rank(flag["severity"]) < severity_rank(best[key]["severity"]):
            best[key] = flag
    return sorted(best.values(), key=lambda f: (severity_rank(f["severity"]), f["rule_id"]))


def highest_severity(flags: list[dict[str, Any]]) -> str | None:
    return min((f["severity"] for f in flags), key=severity_rank, default=None)


# ------------------------------------------------------------------
# Persistence, reassessment and doctor review
# ------------------------------------------------------------------

def _row(row) -> dict[str, Any]:
    item = dict(row)
    return {
        "flag_id": item["flag_id"], "rule_id": item["rule_id"], "severity": item["severity"], "title": item["title"],
        "trigger": item["trigger_text"], "source": item["source"], "explanation": item["explanation"],
        "recommended_action": item["recommended_action"], "language": item["language"], "document_id": item["document_id"],
        "status": item["status"], "raised_at": item["created_at"], "superseded_at": item["superseded_at"],
        "reviewed_by_doctor": bool(item["reviewed_by"]), "reviewed_by": item["reviewed_by"],
        "reviewed_at": item["reviewed_at"], "review_note": item["review_note"],
    }


def sync_flags(connection, patient_id: str, visit_id: str, flags: list[dict[str, Any]], actor_role: str = "system",
               actor_id: str = "system") -> list[dict[str, Any]]:
    """Reassess a visit: keep matching active flags (and their review state), add new ones, supersede the rest.

    Runs on the caller's connection so it can join a larger transaction. Writes audit events for
    every creation and supersession.
    """
    now = to_iso()
    active = {
        (r["rule_id"], r["source"], r["document_id"], r["trigger_text"]): r
        for r in connection.execute(
            "SELECT * FROM risk_flags WHERE patient_id = ? AND visit_id = ? AND status = 'active'", (patient_id, visit_id)
        ).fetchall()
    }
    wanted = {(f["rule_id"], f["source"], f.get("document_id"), f["trigger"]): f for f in flags}
    for key, row in active.items():
        if key not in wanted:
            connection.execute("UPDATE risk_flags SET status = 'superseded', superseded_at = ? WHERE flag_id = ?", (now, row["flag_id"]))
            _audit(connection, actor_role, actor_id, "risk_flag_superseded", row["flag_id"], patient_id,
                   {"rule_id": row["rule_id"], "visit_id": visit_id})
    for key, flag in wanted.items():
        if key in active:
            continue
        flag_id = str(uuid4())
        connection.execute(
            """INSERT INTO risk_flags (flag_id, patient_id, visit_id, document_id, rule_id, severity, title, trigger_text,
                                       source, explanation, recommended_action, language, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)""",
            (flag_id, patient_id, visit_id, flag.get("document_id"), flag["rule_id"], flag["severity"], flag["title"],
             flag["trigger"], flag["source"], flag["explanation"], flag["recommended_action"], flag["language"], now),
        )
        _audit(connection, actor_role, actor_id, "risk_flag_created", flag_id, patient_id,
               {"rule_id": flag["rule_id"], "severity": flag["severity"], "source": flag["source"], "visit_id": visit_id})
    rows = connection.execute(
        "SELECT * FROM risk_flags WHERE patient_id = ? AND visit_id = ? AND status = 'active'", (patient_id, visit_id)
    ).fetchall()
    return sorted((_row(r) for r in rows), key=lambda f: (severity_rank(f["severity"]), f["rule_id"]))


def _audit(connection, actor_role: str, actor_id: str, action: str, resource_id: str, patient_id: str, details: dict) -> None:
    connection.execute(
        """INSERT INTO audit_events (event_id, actor_role, actor_id, action, resource_type, resource_id, patient_id, occurred_at, details)
           VALUES (?, ?, ?, ?, 'risk_flag', ?, ?, ?, ?)""",
        (str(uuid4()), actor_role, actor_id, action, resource_id, patient_id, to_iso(), json.dumps(details, ensure_ascii=False)),
    )


def list_visit_flags(visit_id: str, include_superseded: bool = False) -> list[dict[str, Any]]:
    query = "SELECT * FROM risk_flags WHERE visit_id = ?" + ("" if include_superseded else " AND status = 'active'")
    with get_db() as connection:
        rows = connection.execute(query, (visit_id,)).fetchall()
    return sorted((_row(r) for r in rows), key=lambda f: (severity_rank(f["severity"]), f["rule_id"]))


def review_flag(flag_id: str, doctor_id: str, note: str | None = None) -> dict[str, Any] | None:
    """A doctor acknowledges a flag. The caller must already have verified the case assignment."""
    with get_db() as connection:
        row = connection.execute("SELECT * FROM risk_flags WHERE flag_id = ?", (flag_id,)).fetchone()
        if row is None:
            return None
        connection.execute(
            "UPDATE risk_flags SET reviewed_by = ?, reviewed_at = ?, review_note = ? WHERE flag_id = ?",
            (doctor_id, to_iso(), (note or "")[:1000] or None, flag_id),
        )
        _audit(connection, "doctor", doctor_id, "risk_flag_reviewed", flag_id, row["patient_id"],
               {"rule_id": row["rule_id"], "visit_id": row["visit_id"]})
        updated = connection.execute("SELECT * FROM risk_flags WHERE flag_id = ?", (flag_id,)).fetchone()
    return _row(updated)
