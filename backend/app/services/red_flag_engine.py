"""Rule-based red-flag screening for MediKiosk intake text.

This is **decision support for clinical staff, not a diagnosis and not an
emergency detector.** It only recognises a fixed list of phrases (English,
Hindi and Marathi). A result of "no red flags" never means a patient is safe.
See ``docs/RED_FLAG_RULES.md`` for the rules and their limitations.

How a symptom mention is classified
-----------------------------------
Text is split into *clauses* (sentence punctuation, ``but``/``however``/
``लेकिन``/``पण`` ...). Each symptom phrase found in a clause is then marked:

* ``negated``    – a negation cue applies to it (``no``, ``not``, ``denies``,
                   ``without``; Hindi/Marathi ``नहीं``/``नाही`` after the phrase).
* ``historical`` – it is described as past/resolved (``history of``,
                   ``2 years ago``, ``पहले``, ``पूर्वी``) with no cue that it is
                   happening now.
* ``current``    – everything else. Only *current* mentions trigger flags.

When unsure the engine prefers to keep a symptom active: ``not sure if I have
chest pain`` is *not* treated as a denial, and ``no chest pain but sweating``
negates only the chest pain.
"""

import re
import unicodedata
from typing import Any

# ------------------------------------------------------------------
# Symptom lexicon (lower-case; Devanagari as written)
# ------------------------------------------------------------------

SYMPTOMS: dict[str, list[str]] = {
    "chest_pain": [
        "chest pain", "pain in chest", "pain in the chest", "chest discomfort",
        "pressure in chest", "pressure in the chest", "chest pressure",
        "tightness in chest", "tightness in the chest", "chest tightness",
        "सीने में दर्द", "छाती में दर्द", "सीने में जकड़न", "सीने में भारीपन",
        "सीने में दबाव", "छातीत दुखणे", "छातीत दुखते", "छातीत दुखतं", "छातीत दुखत",
        "छातीत वेदना", "छातीत जडपणा", "छातीत दाब", "छातीमध्ये दुखणे",
        "सीने में दर्द", "सीने मे दर्द", "छाती मे दर्द", "छातीत दुखतंय", "छातीत दुखतय", "छातीत दुखतेय",
        # Latin-script Hindi/Marathi (typed or speech-to-text output)
        "seene mein dard", "seene me dard", "sine mein dard", "chhati mein dard", "chhati me dard",
        "chhatit dukhte", "chhatit dukhtay", "chhatit dukhat",
    ],
    "breathing_difficulty": [
        "difficulty breathing", "breathing difficulty", "difficulty in breathing",
        "trouble breathing", "shortness of breath", "short of breath",
        "breathlessness", "breathless",
        "सांस लेने में तकलीफ", "साँस लेने में तकलीफ", "सांस लेने में कठिनाई",
        "साँस लेने में कठिनाई", "सांस फूलना", "साँस फूलना", "सांस फूल",
        "श्वास घेण्यास त्रास", "श्वास घेताना त्रास", "धाप लागणे", "धाप लागते",
        "दम लागतो", "दम लागणे", "श्वासोच्छवासास त्रास",
        "सांस लेने मे तकलीफ", "साँस लेने मे तकलीफ", "सांस लेने में दिक्कत", "सांस लेने मे दिक्कत",
        "saans lene mein takleef", "saans lene me takleef", "sans lene me taklif", "saans phoolna",
        "dhaap lagte", "dhap lagte", "dam lagto", "shwas gheta yet nahi",
    ],
    "severe_breathing": [
        "cannot breathe", "can't breathe", "can not breathe", "unable to breathe",
        "not able to breathe", "very difficult to breathe", "severe breathing difficulty",
        "सांस नहीं ले पा", "साँस नहीं ले पा", "सांस नहीं आ रही", "साँस नहीं आ रही",
        "श्वास घेता येत नाही", "श्वास घेता येत नव्हता", "दम घुटत",
        "साँस नहीं ले पा रहा", "सांस नहीं ले पा रहा", "सांस नही आ रही", "साँस नही आ रही",
        "saans nahi aa rahi", "sans nahi aa rahi", "saans nahi le pa", "saans nahin le pa",
        "shwas gheta yet nahi", "dam ghutat",
    ],
    "sweating": [
        "sweating", "sweating heavily", "cold sweat", "cold sweats", "sweaty",
        "पसीना", "पसीना आना", "ठंडा पसीना", "घाम", "घाम येणे", "थंड घाम",
        "पसीने", "पसीने से तर", "pasina", "paseena", "thanda pasina", "ghaam", "thand ghaam",
    ],
    "fainting": [
        "fainted", "fainting", "passed out", "loss of consciousness",
        "बेहोश", "बेहोशी", "चक्कर आकर गिर", "बेशुद्ध", "भोवळ", "चक्कर येऊन पडल",
        "behosh", "behoshi", "bhoval", "bhowal", "chakkar aakar gir",
    ],
    "unconscious": [
        "unconscious", "unresponsive", "not responding",
        "होश में नहीं", "प्रतिक्रिया नहीं दे", "शुद्धीवर नाही", "प्रतिसाद देत नाही",
    ],
    "severe_headache": [
        "severe headache", "worst headache", "very severe headache",
        "sudden severe headache", "thunderclap headache",
        "तेज सिरदर्द", "तेज़ सिरदर्द", "तेज सिर दर्द", "तेज़ सिर दर्द",
        "tez sar dard", "tez sir dard", "bahut tez sar dard", "khoop doke dukhi", "khup dokedukhi",
        "बहुत तेज सिर दर्द", "बहुत तेज़ सिर दर्द", "भयंकर सिरदर्द", "सबसे बुरा सिरदर्द",
        "तीव्र डोकेदुखी", "खूप डोकेदुखी", "असह्य डोकेदुखी", "भयंकर डोकेदुखी",
    ],
    "neurological": [
        "weakness", "numbness", "confusion", "confused", "difficulty speaking",
        "slurred speech", "vision loss", "loss of vision", "blurred vision",
        "seizure", "convulsion", "face drooping",
        "कमजोरी", "कमज़ोरी", "सुन्न", "सुन्नपन", "धुंधला दिखाई", "धुंधला दिख",
        "बोलने में दिक्कत", "बोलने में तकलीफ", "लड़खड़ाती आवाज", "दौरा", "मिर्गी",
        "भ्रम", "उलझन",
        "अशक्तपणा", "अशक्त", "बधिरता", "सुन्नपणा", "अंधुक दिसणे", "अंधुक दिसत",
        "बोलण्यास त्रास", "आकडी", "फिट आली", "गोंधळ",
    ],
    "seizure": [
        "seizure", "convulsion", "convulsions",
        "दौरा", "मिर्गी", "आकडी", "फिट आली", "झटके",
    ],
    "severe_bleeding": [
        "severe bleeding", "heavy bleeding", "bleeding heavily", "profuse bleeding",
        "vomiting blood", "vomited blood", "blood in vomit", "blood in stool",
        "black stool", "black stools", "coughing blood", "coughing up blood",
        "खून की उल्टी", "उल्टी में खून", "बहुत खून बह", "भारी रक्तस्राव",
        "khoon ki ulti", "ulti mein khoon", "khoon beh raha", "bahut khoon", "kala mal", "rakt asleli ulti",
        "काला मल", "खून की खांसी",
        "रक्ताची उलटी", "उलटीतून रक्त", "खूप रक्तस्राव", "काळा मल", "काळी शौच",
    ],
    "fever": [
        "fever", "high temperature", "बुखार", "ताप", "ताप आला", "ताप आलाय",
        # Other languages offered by the kiosk UI (recognised for temperature only).
        "জ্বর", "காய்ச்சல்", "జ్వరం",
    ],
}

# Compound-rule building blocks.
_CHEST_COMPANIONS = ("breathing_difficulty", "severe_breathing", "sweating", "fainting")
_NEURO_COMPANIONS = ("neurological", "seizure")

# ------------------------------------------------------------------
# Negation / temporal cues
# ------------------------------------------------------------------

# Pre-cues that also cover later items joined by "and" / "or" / commas.
_LIST_NEGATORS = (
    r"denies", r"denied", r"deny", r"denying", r"without", r"negative for",
    r"free of", r"free from", r"absence of", r"absent", r"rules? out",
)
# Pre-cues whose scope stops at "and" (conservative: "no chest pain and
# sweating" keeps the sweating active).
# Hindi/Marathi "नहीं"/"नाही" follow the symptom and are handled by _POST_RE;
# they are deliberately NOT pre-cues, or "दर्द नहीं है, पसीना आ रहा है" would
# wrongly negate the sweating as well.
_SIMPLE_NEGATORS = (
    "no", "not", "never", "nil", "none", "didn't", "don't", "doesn't",
    "hasn't", "haven't", "isn't", "wasn't", "aren't", "no history of",
    "बिना", "शिवाय",
)
_UNCERTAIN_AFTER_NOT = re.compile(r"^\s*(?:sure|certain|clear|know|knowing)\b")

_POST_NEGATORS = [
    "नहीं है", "नहीं हैं", "नहीं थी", "नहीं था", "नहीं", "नही", "नहि",
    "नाही", "नाहीत", "नव्हते", "नव्हती", "नव्हता",
    "nahi hai", "nahin hai", "nahi", "nahin", "nahee", "nahi aahe", "nahi aahet",
    "absent", "denied", "negative", "not present", "nil",
]

# Words after which a negation no longer applies (the clause turns positive).
_RESUMERS = (
    r"reports?", r"reported", r"complains?(?: of)?", r"complaining of", r"c/o",
    r"has", r"have", r"having", r"experiencing", r"positive for", r"admits",
    r"also", r"presents? with", r"with", r"now has", r"developed",
)

_CLAUSE_SPLIT = re.compile(
    r"[.;!?\n।]+|\bbut\b|\bhowever\b|\balthough\b|\bthough\b|\byet\b|\bexcept\b"
    r"|(?<![\w\u0900-\u097F])(?:लेकिन|मगर|परंतु|परन्तु|किंतु|पण|तथापि)(?![\w\u0900-\u097F])",
    re.IGNORECASE,
)

_HISTORICAL = re.compile(
    r"\b(?:history of|h/o|past history|previous(?:ly)?|in the past|childhood|as a child|"
    r"used to|resolved|no longer|(?:\d+|a|one|two|three|several|many)\s+(?:years?|yrs?|months?)\s+ago|"
    r"last year|years ago|months ago)\b"
    r"|(?:\d+|कई|दो|तीन)\s*(?:साल|वर्ष|महीने)\s*पहले|पहले\s*(?:कभी)?|पुराना|"
    r"पूर्वी|वर्षांपूर्वी|महिन्यांपूर्वी|आधी",
    re.IGNORECASE,
)
_CURRENT = re.compile(
    r"\b(?:now|currently|today|tonight|this morning|this evening|right now|present|again|"
    r"recurr\w*|since (?:yesterday|morning|last night)|last night|worse|worsening|"
    r"ongoing|still)\b|अभी|आज|आता|सध्या|फिर से|पुन्हा|आत्ता",
    re.IGNORECASE,
)

_DEVANAGARI = "\u0900-\u097F"
_WORD_CHARS = rf"\w{_DEVANAGARI}'"


def normalize_text(value: Any) -> str:
    if value is None:
        return ""
    text = unicodedata.normalize("NFC", str(value))
    # Drop zero-width joiners/non-joiners that break phrase matching.
    text = text.replace("\u200b", "").replace("\u200c", "").replace("\u200d", "")
    text = text.replace("’", "'").replace("‘", "'")
    return text.strip().lower()


def _compile_phrase(phrase: str) -> re.Pattern:
    escaped = r"\s+".join(re.escape(part) for part in phrase.split())
    return re.compile(rf"(?<![{_WORD_CHARS}]){escaped}", re.IGNORECASE)


def _compile_suffix_tolerant(phrase: str) -> re.Pattern:
    # Latin phrases need a trailing word boundary; Devanagari phrases are
    # allowed to be followed by inflection (e.g. बेहोश -> बेहोशी).
    escaped = r"\s+".join(re.escape(part) for part in phrase.split())
    if re.search(rf"[{_DEVANAGARI}]", phrase):
        return re.compile(rf"(?<![{_WORD_CHARS}]){escaped}")
    return re.compile(rf"(?<![{_WORD_CHARS}]){escaped}(?![{_WORD_CHARS}])", re.IGNORECASE)


_SYMPTOM_PATTERNS: dict[str, list[re.Pattern]] = {
    name: [_compile_suffix_tolerant(p) for p in sorted(phrases, key=len, reverse=True)]
    for name, phrases in SYMPTOMS.items()
}

_LIST_NEGATOR_RE = re.compile(rf"(?<![{_WORD_CHARS}])(?:{'|'.join(_LIST_NEGATORS)})(?![{_WORD_CHARS}])", re.IGNORECASE)
_SIMPLE_ALTERNATION = "|".join(re.escape(c) for c in sorted(_SIMPLE_NEGATORS, key=len, reverse=True))
_SIMPLE_NEGATOR_RE = re.compile(
    rf"(?<![{_WORD_CHARS}])(?:{_SIMPLE_ALTERNATION})(?![{_WORD_CHARS}])",
    re.IGNORECASE,
)
_RESUMER_RE = re.compile(rf"(?<![{_WORD_CHARS}])(?:{'|'.join(_RESUMERS)})(?![{_WORD_CHARS}])", re.IGNORECASE)
_AND_RE = re.compile(rf"(?<![{_WORD_CHARS}])(?:and|plus|और|आणि|व)(?![{_WORD_CHARS}])", re.IGNORECASE)
_OR_RE = re.compile(rf"(?<![{_WORD_CHARS}])(?:or|nor|या|अथवा|किंवा|वा)(?![{_WORD_CHARS}])", re.IGNORECASE)
_POST_RE = re.compile(
    "^[\\s:,\\-–]*(?:" + "|".join(re.escape(c) for c in sorted(_POST_NEGATORS, key=len, reverse=True)) + ")(?![" + _WORD_CHARS + "])"
)


def _find_mentions(clause: str) -> list[dict[str, Any]]:
    """All symptom phrase hits in one clause, non-overlapping per symptom."""
    mentions = []
    for symptom, patterns in _SYMPTOM_PATTERNS.items():
        taken: list[tuple[int, int]] = []
        for pattern in patterns:
            for match in pattern.finditer(clause):
                span = match.span()
                if any(span[0] < end and start < span[1] for start, end in taken):
                    continue
                taken.append(span)
                mentions.append(
                    {"symptom": symptom, "phrase": match.group(0), "start": span[0], "end": span[1]}
                )
    mentions.sort(key=lambda m: (m["start"], -(m["end"] - m["start"])))
    return mentions


def _negated_before(clause: str, start: int) -> bool:
    """Is the mention at ``start`` covered by a negation cue that precedes it?"""
    prefix = clause[:start]

    # Scope of a cue ends at the most recent resumer word after it.
    last_resumer = None
    for match in _RESUMER_RE.finditer(prefix):
        last_resumer = match.end()

    best_end = -1
    kind = None
    for match in _LIST_NEGATOR_RE.finditer(prefix):
        if match.end() > best_end:
            best_end, kind = match.end(), "list"
    for match in _SIMPLE_NEGATOR_RE.finditer(prefix):
        # "not sure / not certain" is doubt, not denial.
        if _UNCERTAIN_AFTER_NOT.match(prefix[match.end():]):
            continue
        # "cannot", "no longer" style tokens are not plain denials here.
        if prefix[match.end():].lstrip().startswith("longer"):
            continue
        if match.end() > best_end:
            best_end, kind = match.end(), "simple"

    if kind is None:
        return False
    if last_resumer is not None and last_resumer > best_end:
        return False
    between = prefix[best_end:]
    # Distance guard: a cue far away from the symptom does not apply.
    if len(between.split()) > 8:
        return False
    # Plain "no"/"not" is conservative: it stops at "and" and at a comma, so
    # "no chest pain, sweating heavily" keeps the sweating active. Explicit
    # list cues (denies / without / negative for) cover the whole list.
    if kind == "simple" and (_AND_RE.search(between) or "," in between):
        return False
    return True


def _negated_after(clause: str, end: int, mentions: list[dict[str, Any]], index: int) -> bool:
    """Hindi/Marathi-style post-positioned negation (``... दर्द नहीं है``).

    The cue negates the nearest preceding mention, plus earlier mentions joined
    to it only by commas or "or"-words, never by "and".
    """
    if _POST_RE.match(clause[end:]):
        return True
    # Look ahead across a short "or"-list: "दर्द, पसीना या बेहोशी नहीं"
    cursor = index + 1
    previous_end = end
    while cursor < len(mentions):
        nxt = mentions[cursor]
        joiner = clause[previous_end:nxt["start"]]
        if _AND_RE.search(joiner) or len(joiner.split()) > 3:
            return False
        if not (_OR_RE.search(joiner) or joiner.strip(" ,") == ""):
            return False
        if _POST_RE.match(clause[nxt["end"]:]):
            return True
        previous_end = nxt["end"]
        cursor += 1
    return False


def classify_text(text: str) -> list[dict[str, Any]]:
    """Return every symptom mention in ``text`` tagged negated/historical/current."""
    results = []
    for raw_clause in _CLAUSE_SPLIT.split(normalize_text(text)):
        clause = raw_clause or ""
        if not clause.strip():
            continue
        mentions = _find_mentions(clause)
        for index, mention in enumerate(mentions):
            negated = _negated_before(clause, mention["start"]) or _negated_after(
                clause, mention["end"], mentions, index
            )
            historical = bool(_HISTORICAL.search(clause)) and not _CURRENT.search(clause)
            if negated:
                state = "negated"
            elif historical:
                state = "historical"
            else:
                state = "current"
            results.append({"symptom": mention["symptom"], "phrase": mention["phrase"], "state": state})
    return results


# ------------------------------------------------------------------
# Answer flattening (keeps the question context of yes/no answers)
# ------------------------------------------------------------------

_YES = {"yes", "y", "haan", "ha", "हाँ", "हां", "हो", "होय", "true"}
_NO = {"no", "n", "nahi", "नहीं", "नही", "नाही", "false", "none", "nil", "denies"}

# Answer fields whose key *is* a symptom (e.g. {"fainting": "yes"}).
_KEY_SYMPTOM_ALIASES = {
    "chest_pain": "chest pain", "fainting": "fainting", "syncope": "fainting",
    "sweating": "sweating", "shortness_of_breath": "shortness of breath",
    "breathlessness": "breathlessness", "difficulty_breathing": "difficulty breathing",
    "seizure": "seizure", "confusion": "confusion", "fever": "fever",
    "severe_headache": "severe headache", "weakness": "weakness", "numbness": "numbness",
    "vomiting_blood": "vomiting blood", "bleeding": "severe bleeding",
}


def _answer_statements(answers: dict[str, Any]) -> list[str]:
    statements = []
    for key, value in (answers or {}).items():
        text = normalize_text(value)
        if not text:
            continue
        alias = _KEY_SYMPTOM_ALIASES.get(str(key).strip().lower())
        if alias and text in _YES:
            statements.append(alias)
        elif alias and text in _NO:
            statements.append(f"no {alias}")
        else:
            statements.append(text)
    return statements


# ------------------------------------------------------------------
# Temperature
# ------------------------------------------------------------------

_TEMPERATURE_KEYS = ("temperature", "temp", "body_temperature", "temperature_celsius", "temperature_c")


def _extract_temperature(complaint_text: str, answers: dict[str, Any], fever_current: bool) -> float | None:
    for key in _TEMPERATURE_KEYS:
        if key in (answers or {}):
            try:
                value = answers[key]
                if value is None or str(value).strip() == "":
                    continue
                return float(value)
            except (TypeError, ValueError):
                continue
    # The fever pathway stores the highest measured temperature in "severity".
    # It is only read as a temperature for a (non-negated) fever complaint so a
    # headache severity of 10 is never read as 10 degrees C.
    if fever_current and "severity" in (answers or {}):
        try:
            value = answers["severity"]
            if value is not None and str(value).strip() != "":
                return float(value)
        except (TypeError, ValueError):
            pass
    return None


# ------------------------------------------------------------------
# Public API
# ------------------------------------------------------------------

def detect_red_flags(complaint: str, answers: dict[str, Any]) -> dict[str, Any]:
    complaint_text = normalize_text(complaint)
    statements = [complaint_text, *_answer_statements(answers or {})]

    mentions: list[dict[str, Any]] = []
    for statement in statements:
        mentions.extend(classify_text(statement))

    current = {m["symptom"] for m in mentions if m["state"] == "current"}
    negated = sorted({m["symptom"] for m in mentions if m["state"] == "negated"} - current)
    historical = sorted({m["symptom"] for m in mentions if m["state"] == "historical"} - current)

    flags: list[dict[str, str]] = []

    if "chest_pain" in current and any(s in current for s in _CHEST_COMPANIONS):
        flags.append({
            "type": "chest_pain", "severity": "urgent",
            "message": "Chest pain with additional concerning symptoms was reported.",
            "triggers": sorted({"chest_pain", *(s for s in _CHEST_COMPANIONS if s in current)}),
        })

    if "severe_breathing" in current:
        flags.append({
            "type": "breathing", "severity": "urgent",
            "message": "Severe breathing difficulty was reported.",
            "triggers": ["severe_breathing"],
        })

    if "fainting" in current or "unconscious" in current:
        flags.append({
            "type": "fainting", "severity": "urgent",
            "message": "Fainting or loss of consciousness was reported.",
            "triggers": sorted(current & {"fainting", "unconscious"}),
        })

    if "severe_headache" in current and any(s in current for s in _NEURO_COMPANIONS):
        flags.append({
            "type": "neurological", "severity": "urgent",
            "message": "Severe headache with a neurological symptom was reported.",
            "triggers": sorted({"severe_headache", *(s for s in _NEURO_COMPANIONS if s in current)}),
        })

    if current & {"severe_bleeding", "seizure", "unconscious"}:
        flags.append({
            "type": "general", "severity": "urgent",
            "message": "A potentially serious symptom was reported.",
            "triggers": sorted(current & {"severe_bleeding", "seizure", "unconscious"}),
        })

    temperature = _extract_temperature(complaint_text, answers or {}, "fever" in current)
    if temperature is not None and temperature > 40.0:
        flags.append({
            "type": "extreme_fever", "severity": "life_threatening",
            "message": f"Extremely high body temperature ({temperature:.1f}°C) was reported.",
            "triggers": ["fever_temperature"],
            "value": temperature,
        })

    context = {
        "current_symptoms": sorted(current),
        "negated_symptoms": negated,
        "historical_symptoms": historical,
        "disclaimer": (
            "Decision-support screening only. It does not diagnose, and the absence of "
            "a flag does not mean the patient is safe."
        ),
    }

    if flags:
        if any(flag["severity"] == "life_threatening" for flag in flags):
            urgency = "life_threatening"
            message = (
                "A potentially life-threatening warning sign was detected. "
                "Please alert a healthcare professional immediately."
            )
        else:
            urgency = "urgent"
            message = (
                "Please alert a healthcare professional immediately. Some of your "
                "responses may require urgent clinical attention."
            )
        return {"has_red_flags": True, "urgency": urgency, "message": message, "flags": flags, **context}

    return {
        "has_red_flags": False,
        "urgency": "routine",
        "message": "No predefined urgent warning pattern was detected.",
        "flags": [],
        **context,
    }
