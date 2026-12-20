"""Structured information extraction from raw OCR text (rule-based, offline).

Design rules (see docs/OCR_WORKFLOW.md):

* Nothing is invented. A value is only returned when it is literally present in
  the OCR text. Missing values stay ``None`` with status ``"missing"``.
* Values that look damaged (``?``, ``[illegible]``, ``###``, letter/digit
  confusions inside a number) get status ``"uncertain"`` and are never treated
  as valid results.
* Every field is ``{"value", "status", "confidence", "evidence"}`` where
  ``status`` is ``extracted | uncertain | missing`` and ``confidence`` is a
  coarse heuristic (0-1), **not** a calibrated probability.
* Abnormal/high/low markers are copied only when the report itself prints them;
  they are never computed here.
* The output is OCR-extracted data. It is not patient-confirmed and not
  doctor-verified; those states live elsewhere.
"""

import re
from typing import Any

EXTRACTOR_VERSION = "rules-v1"

STATUS_EXTRACTED = "extracted"
STATUS_UNCERTAIN = "uncertain"
STATUS_MISSING = "missing"

_UNREADABLE = re.compile(r"\?{1,}|\[?\s*(?:illegible|unreadable|unclear)\s*\]?|#{2,}|_{3,}|\bxx+\b", re.I)
_UNIT = r"(?:mg|mcg|µg|ug|g|ml|iu|units?|%)"
_STRENGTH = re.compile(rf"(?<![\w.])(\d{{1,4}}(?:\.\d+)?)\s*({_UNIT})(?![a-z])", re.I)
_FORM_PREFIX = re.compile(r"^\s*(?:\d+[.)]\s*)?(?:rx\s*[:.]?\s*)?(tab(?:let)?s?|cap(?:sule)?s?|syp|syrup|inj(?:ection)?|oint(?:ment)?|drops?|susp(?:ension)?)\b\.?\s*", re.I)
_NUMBERED = re.compile(r"^\s*\d+[.)]\s+")

_FREQ_PATTERNS = [
    (re.compile(r"\b(\d)\s*-\s*(\d)\s*-\s*(\d)(?:\s*-\s*(\d))?\b"), None),
    (re.compile(r"\b(once|twice|thrice|three times|four times)\s+(?:a\s+|per\s+)?(?:daily|day)\b", re.I), None),
    (re.compile(r"\bevery\s+\d+\s*(?:hours?|hrs?)\b", re.I), None),
    (re.compile(r"\b(?:od|bd|bid|tds|tid|qid|qds|hs|sos|prn|stat)\b", re.I), None),
    (re.compile(r"\b(?:at\s+bed\s*time|at night|in the morning|after (?:food|meals?)|before (?:food|meals?))\b", re.I), None),
]
_DURATION = re.compile(
    r"(?:\bfor\s+|\bx\s*|\bfor the next\s+)?(\d{1,3})\s*(days?|d|weeks?|wks?|months?|mos?)\b(?!\s*ago)", re.I)
_DURATION_WORDS = re.compile(r"\b(?:continue|ongoing|lifelong|long\s*term)\b", re.I)

_DATE = re.compile(
    r"\b(\d{1,2}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{2,4}|\d{4}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{1,2}|"
    r"\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?,?\s+\d{2,4})\b", re.I)
_DATE_LABEL = re.compile(r"(?:report(?:ed)?\s*date|date\s*of\s*report|reported|collected|collection\s*date|sample\s*date|"
                         r"test\s*date|date\s*of\s*test|dated?|visit\s*date|reg(?:istration)?\s*date)\s*[:\-]?\s*", re.I)

_LABS = re.compile(
    r"^\s*(?P<test>[A-Za-z][A-Za-z0-9 ()/,.+\-]{2,48}?)\s{1,}[:\-]?\s*"
    r"(?P<result>[<>]?\s*\d+(?:[.,]\d+)?|[<>]\s*\d+|[A-Za-z0-9]*[?#]+[A-Za-z0-9?#.]*)\s*"
    r"(?P<unit>(?:mg/d[lL]|g/d[lL]|mmol/[lL]|mEq/[lL]|U/[lL]|IU/[lL]|ng/m[lL]|pg/m[lL]|µIU/m[lL]|uIU/m[lL]|"
    r"mIU/[lL]|%|fL|pg|g%|/c?mm|cells/[a-zA-Z]+|x?10\^?\d+/?[a-zA-Z]*|million/[a-zA-Z]+|lakhs?/[a-zA-Z]+|"
    r"mm/hr|mm Hg|sec|seconds|ratio))?\s*"
    r"(?P<rest>.*)$")
_RANGE = re.compile(r"(?:\(?\s*)((?:[<>]=?\s*)?\d+(?:\.\d+)?\s*[-–to]+\s*\d+(?:\.\d+)?|[<>]=?\s*\d+(?:\.\d+)?)\s*\)?")
_ABNORMAL = re.compile(r"(?<![A-Za-z])(H|L|HIGH|LOW|CRITICAL|ABNORMAL|\*)(?![A-Za-z])", re.I)
_NOT_A_TEST = re.compile(r"\b(?:page|phone|tel|mobile|age|dob|date|time|id|no|reg|uhid|pin|room|bed|ward|dr|mr|mrs|ms)\b", re.I)


def _field(value: str | None, status: str | None = None, confidence: float | None = None, evidence: str | None = None) -> dict[str, Any]:
    if value is None or not str(value).strip():
        return {"value": None, "status": STATUS_MISSING, "confidence": 0.0, "evidence": None}
    value = re.sub(r"\s+", " ", str(value)).strip(" :-\t")
    if _UNREADABLE.search(value):
        return {"value": value, "status": STATUS_UNCERTAIN, "confidence": 0.2, "evidence": evidence}
    return {
        "value": value,
        "status": status or STATUS_EXTRACTED,
        "confidence": confidence if confidence is not None else 0.8,
        "evidence": evidence,
    }


def _missing(evidence: str | None = None) -> dict[str, Any]:
    return {"value": None, "status": STATUS_MISSING, "confidence": 0.0, "evidence": evidence}


def _labelled(text: str, labels: list[str], max_len: int = 120) -> tuple[str, str] | None:
    pattern = re.compile(rf"(?im)^[ \t]*(?:{'|'.join(labels)})[ \t]*[:\-][ \t]*(.+?)[ \t]*$")
    match = pattern.search(text)
    if match:
        return match.group(1)[:max_len], match.group(0).strip()[:160]
    return None


def _split_items(raw: str) -> list[str]:
    parts = re.split(r"[;,]|\band\b|\n", raw)
    return [p.strip(" .-") for p in parts if p.strip(" .-")]


def _mixed_digit_confusion(token: str) -> bool:
    """e.g. ``5O0``, ``1l0``: a numeric token mixing digits with look-alike letters."""
    return bool(re.search(r"\d", token) and re.search(r"(?<=\d)[OolIS](?=\d)|^[OolI](?=\d)|(?<=\d)[OolI]$", token))


# ------------------------------------------------------------------
# Section extractors
# ------------------------------------------------------------------

def _extract_patient(text: str) -> dict[str, Any]:
    name = _labelled(text, [r"patient(?:'s)?\s*name", r"name\s*of\s*(?:the\s*)?patient", r"pt\.?\s*name", r"name"], 80)
    age = None
    sex = None
    age_sex = re.search(r"(?im)\bage\s*/\s*(?:sex|gender)\s*[:\-]?\s*(\d{1,3})\s*(?:y(?:rs?|ears?)?)?\s*/?\s*(male|female|m|f|other)?\b", text)
    if age_sex:
        age = _field(age_sex.group(1), confidence=0.85, evidence=age_sex.group(0).strip())
        if age_sex.group(2):
            sex = _field({"m": "Male", "f": "Female"}.get(age_sex.group(2).lower(), age_sex.group(2).title()),
                         confidence=0.85, evidence=age_sex.group(0).strip())
    if age is None:
        m = re.search(r"(?im)\bage\s*[:\-]?\s*(\d{1,3})\b(?:\s*(?:years?|yrs?|y))?", text)
        age = _field(m.group(1), confidence=0.85, evidence=m.group(0).strip()) if m else _missing()
    if sex is None:
        m = re.search(r"(?im)\b(?:sex|gender)\s*[:\-]\s*(male|female|other|m|f)\b", text)
        sex = (_field({"m": "Male", "f": "Female"}.get(m.group(1).lower(), m.group(1).title()), confidence=0.85, evidence=m.group(0).strip())
               if m else _missing())
    if age["value"] is not None and age["status"] == STATUS_EXTRACTED:
        try:
            if not 0 <= int(age["value"]) <= 120:
                age = {**age, "status": STATUS_UNCERTAIN, "confidence": 0.2}
        except ValueError:
            age = {**age, "status": STATUS_UNCERTAIN, "confidence": 0.2}
    return {
        "name": _field(name[0], confidence=0.85, evidence=name[1]) if name else _missing(),
        "age": age,
        "sex": sex,
    }


def _extract_report_date(text: str) -> dict[str, Any]:
    for line in text.splitlines():
        label = _DATE_LABEL.search(line)
        if label:
            match = _DATE.search(line[label.end() - 1:] if label.end() > 0 else line)
            if match:
                return _field(match.group(1), confidence=0.85, evidence=line.strip()[:160])
            if _UNREADABLE.search(line[label.end():]):
                return {"value": line[label.end():].strip(), "status": STATUS_UNCERTAIN, "confidence": 0.2, "evidence": line.strip()[:160]}
    match = _DATE.search(text)
    if match:
        return _field(match.group(1), confidence=0.5, evidence=match.group(0))
    return _missing()


def _extract_facility(text: str) -> dict[str, Any]:
    for line in text.splitlines()[:15]:
        clean = line.strip()
        if 4 <= len(clean) <= 90 and re.search(r"hospital|clinic|laborator|diagnostic|pathology|centre|center|nursing home|polyclinic|medical", clean, re.I):
            return _field(clean, confidence=0.7, evidence=clean)
    return _missing()


def _extract_clinical(text: str) -> dict[str, Any]:
    diagnosis = _labelled(text, [r"(?:provisional\s+|final\s+|clinical\s+)?diagnosis", r"dx", r"(?:clinical\s+)?impression"], 200)
    conditions: list[dict[str, Any]] = []
    for m in re.finditer(r"(?im)(?:\bh/o|\bk/c/o|\bknown\s+case\s+of|\bhistory\s+of|\bpast\s+history)\s*[:\-]?\s*(.+)$", text):
        for item in _split_items(m.group(1)):
            conditions.append(_field(item, confidence=0.7, evidence=m.group(0).strip()[:160]))
    symptoms: list[dict[str, Any]] = []
    raw = _labelled(text, [r"(?:chief\s+|presenting\s+)?complaints?", r"c/o", r"symptoms?"], 250)
    if raw:
        for item in _split_items(raw[0]):
            symptoms.append(_field(item, confidence=0.75, evidence=raw[1]))
    allergies: list[dict[str, Any]] = []
    raw = _labelled(text, [r"known\s+allerg(?:y|ies)", r"allerg(?:y|ies)", r"drug\s+allerg(?:y|ies)"], 200)
    if raw:
        if re.search(r"\b(?:nkda|nil|none|no\s+known|not\s+known)\b", raw[0], re.I):
            allergies.append(_field("No known allergies (as printed in the document)", confidence=0.8, evidence=raw[1]))
        else:
            for item in _split_items(raw[0]):
                allergies.append(_field(item, confidence=0.8, evidence=raw[1]))
    surgeries: list[dict[str, Any]] = []
    for m in re.finditer(r"(?im)^[ \t]*(?:surgery|surgical\s+history|operation|operative\s+procedure|procedure)\s*[:\-]\s*(.+)$", text):
        for item in _split_items(m.group(1)):
            surgeries.append(_field(item, confidence=0.75, evidence=m.group(0).strip()[:160]))
    for m in re.finditer(r"(?i)\b(?:underwent|s/p|status post)\s+([A-Za-z][A-Za-z ]{3,50}?)(?:\s+(?:in|on|during)\s+[\w ,]+)?(?:[.\n]|$)", text):
        surgeries.append(_field(m.group(1), confidence=0.6, evidence=m.group(0).strip()[:160]))
    return {
        "diagnosis": _field(diagnosis[0], confidence=0.85, evidence=diagnosis[1]) if diagnosis else _missing(),
        "conditions": conditions,
        "symptoms": symptoms,
        "allergies": allergies,
        "surgeries": surgeries,
    }


def _extract_frequency(segment: str) -> dict[str, Any]:
    for pattern, _ in _FREQ_PATTERNS:
        m = pattern.search(segment)
        if m:
            return _field(m.group(0), confidence=0.8, evidence=segment.strip()[:160])
    if _UNREADABLE.search(segment):
        return {"value": None, "status": STATUS_UNCERTAIN, "confidence": 0.1, "evidence": segment.strip()[:160], "reason": "unreadable_marker_on_line"}
    return _missing(segment.strip()[:160])


def _extract_duration(segment: str) -> dict[str, Any]:
    # remove strength tokens so "500 mg" is never read as a duration
    stripped = _STRENGTH.sub(" ", segment)
    m = _DURATION.search(stripped)
    if m:
        return _field(f"{m.group(1)} {m.group(2)}", confidence=0.8, evidence=segment.strip()[:160])
    m = _DURATION_WORDS.search(stripped)
    if m:
        return _field(m.group(0), confidence=0.6, evidence=segment.strip()[:160])
    if re.search(r"(?i)\bfor\s*(?:\?+|\[?\s*(?:illegible|unreadable)|_+|#+)|\bx\s*\?+|duration\s*[:\-]?\s*(?:\?+|illegible|unreadable)", stripped):
        return {"value": None, "status": STATUS_UNCERTAIN, "confidence": 0.1, "evidence": segment.strip()[:160], "reason": "unreadable"}
    return _missing(segment.strip()[:160])


def _looks_like_medication_line(line: str) -> bool:
    if _NOT_A_TEST.match(line.strip()) and not _FORM_PREFIX.match(line):
        return False
    return bool(_FORM_PREFIX.match(line) or (_NUMBERED.match(line) and _STRENGTH.search(line)))


def _extract_medications(text: str) -> list[dict[str, Any]]:
    meds: list[dict[str, Any]] = []
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if not _looks_like_medication_line(line):
            continue
        body = _FORM_PREFIX.sub("", line, count=1) if _FORM_PREFIX.match(line) else _NUMBERED.sub("", line, count=1)
        name_match = re.match(r"\s*([A-Za-z][A-Za-z\-]{2,30}(?:\s+[A-Za-z][A-Za-z\-]{2,20})?)", body)
        if not name_match:
            continue
        name = name_match.group(1).strip()
        # drop trailing frequency/duration words captured into the name
        name = re.sub(r"\s+(?:od|bd|tds|tid|once|twice|daily|for|after|before|at)\b.*$", "", name, flags=re.I).strip()
        if len(name) < 3:
            continue
        # A continuation line (indented) may carry the instructions.
        segment = line
        if index + 1 < len(lines) and re.match(r"^\s{2,}\S", lines[index + 1]) and not _looks_like_medication_line(lines[index + 1]):
            segment = f"{line} {lines[index + 1].strip()}"
        strength_match = _STRENGTH.search(body)
        if strength_match:
            raw_strength = f"{strength_match.group(1)} {strength_match.group(2).lower()}"
            strength = _field(raw_strength, confidence=0.85, evidence=line.strip()[:160])
            if _mixed_digit_confusion(strength_match.group(1)):
                strength = {**strength, "status": STATUS_UNCERTAIN, "confidence": 0.3}
        elif re.search(r"\d?[O0]?\s*\?+\s*mg|\?+\s*(?:mg|ml)", body, re.I):
            strength = {"value": None, "status": STATUS_UNCERTAIN, "confidence": 0.1, "evidence": line.strip()[:160]}
        else:
            strength = _missing(line.strip()[:160])
        meds.append({
            "name": _field(name, confidence=0.7, evidence=line.strip()[:160]),
            "strength": strength,
            "frequency": _extract_frequency(segment),
            "duration": _extract_duration(segment),
            "source_line": line.strip()[:200],
        })
    return meds


def _extract_labs(text: str, default_date: dict[str, Any]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for line in text.splitlines():
        if len(line.strip()) < 6 or _looks_like_medication_line(line):
            continue
        m = _LABS.match(line)
        if not m:
            continue
        test = m.group("test").strip(" :-.")
        if _NOT_A_TEST.search(test) or len(test) < 3 or re.match(r"(?i)(?:mg|ml|tablet)", test):
            continue
        unit = (m.group("unit") or "").strip()
        rest = m.group("rest") or ""
        result_raw = m.group("result").strip()
        # a bare number with neither unit nor range is probably not a lab row
        range_match = _RANGE.search(rest)
        if not unit and not range_match:
            continue
        reference = range_match.group(1).strip() if range_match else None
        flag_match = _ABNORMAL.search(rest[range_match.end():] if range_match else rest)
        result_field = _field(result_raw.replace(",", "."), confidence=0.85, evidence=line.strip()[:160])
        if _mixed_digit_confusion(result_raw):
            result_field = {**result_field, "status": STATUS_UNCERTAIN, "confidence": 0.3}
        results.append({
            "test": _field(test, confidence=0.8, evidence=line.strip()[:160]),
            "result": result_field,
            "unit": _field(unit, confidence=0.8, evidence=line.strip()[:160]) if unit else _missing(line.strip()[:160]),
            "reference_range": _field(reference, confidence=0.8, evidence=line.strip()[:160]) if reference else _missing(line.strip()[:160]),
            # Copied only when the report itself prints a marker; never inferred.
            "report_flag": _field(flag_match.group(1).upper(), confidence=0.7, evidence=line.strip()[:160]) if flag_match else _missing(),
            "test_date": default_date,
            "source_line": line.strip()[:200],
        })
    return results


# ------------------------------------------------------------------
# Public API
# ------------------------------------------------------------------

def extract_structured(text: str | None, document_type: str | None = None) -> dict[str, Any]:
    """Extract structured fields from raw OCR text. Never raises on odd input."""
    raw = (text or "").replace("\r", "")
    # remove page separators added by the OCR service
    cleaned = re.sub(r"(?m)^---\s*Page\s+\d+\s*---\s*$", "", raw)
    if not cleaned.strip():
        return {
            "extractor_version": EXTRACTOR_VERSION,
            "document_type": document_type,
            "readable": False,
            "patient": {"name": _missing(), "age": _missing(), "sex": _missing()},
            "report_date": _missing(),
            "facility": _missing(),
            "clinical": {"diagnosis": _missing(), "conditions": [], "symptoms": [], "allergies": [], "surgeries": []},
            "medications": [],
            "lab_results": [],
            "uncertain_fields": [],
            "notes": ["No readable text was found in this document."],
        }
    report_date = _extract_report_date(cleaned)
    result = {
        "extractor_version": EXTRACTOR_VERSION,
        "document_type": document_type,
        "readable": True,
        "patient": _extract_patient(cleaned),
        "report_date": report_date,
        "facility": _extract_facility(cleaned),
        "clinical": _extract_clinical(cleaned),
        "medications": _extract_medications(cleaned),
        "lab_results": _extract_labs(cleaned, report_date),
        "notes": [
            "OCR-extracted values are unverified. The patient must review them and a doctor may verify them later.",
        ],
    }
    result["uncertain_fields"] = list_uncertain_fields(result)
    return result


def list_uncertain_fields(extraction: dict[str, Any]) -> list[str]:
    """Dotted paths of fields whose status is ``uncertain``."""
    found: list[str] = []

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            if "status" in node and "value" in node and "confidence" in node:
                if node["status"] == STATUS_UNCERTAIN:
                    found.append(path)
                return
            for key, value in node.items():
                walk(value, f"{path}.{key}" if path else key)
        elif isinstance(node, list):
            for i, value in enumerate(node):
                walk(value, f"{path}[{i}]")

    walk({k: v for k, v in extraction.items() if k in {"patient", "report_date", "facility", "clinical", "medications", "lab_results"}}, "")
    return found
