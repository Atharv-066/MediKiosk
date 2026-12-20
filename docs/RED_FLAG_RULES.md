# Red-flag engine: rules and limitations

`backend/app/services/red_flag_engine.py` is **decision support for clinical staff**. It is not a
diagnosis, not an emergency detector, and a result of "no red flags" never means a patient is safe.
It only recognises the fixed phrases listed in the source file. Every response carries a
`disclaimer` field saying so, and the UI must present it that way.

## Rules (all require a *current*, non-negated mention)

| Flag | Urgency | Trigger |
|---|---|---|
| `chest_pain` | urgent | chest pain **and** breathing difficulty, sweating, or fainting |
| `breathing` | urgent | "cannot / unable to breathe" style phrases |
| `fainting` | urgent | fainting / loss of consciousness / unresponsive |
| `neurological` | urgent | severe headache **and** weakness, numbness, confusion, speech or vision problem, seizure |
| `general` | urgent | severe or heavy bleeding, vomiting blood, black stool, coughing blood, seizure, unresponsive |
| `extreme_fever` | life_threatening | temperature **strictly above 40.0 °C** (40.0 does not trigger; 40.1 does) |

Temperature comes from a `temperature`-style answer, or from `severity` only when the complaint is a
current (non-negated) fever, so a headache severity of 10 is never read as 10 °C.

## How each symptom mention is classified

Text is split into clauses (`. ; ! ? ।` and `but / however / although / yet / except`,
`लेकिन / मगर / परंतु / पण`). Each phrase found is tagged:

* **negated** – English `no / not / never / denies / without / negative for / absent`;
  Hindi/Marathi `नहीं / नाही / नव्हते` placed after the symptom.
* **historical** – `history of`, `h/o`, `previous`, `N years/months ago`, `last year`, `childhood`,
  `resolved`, `पहले`, `साल पहले`, `पूर्वी`, `वर्षांपूर्वी` ... and **no** current cue in the same clause.
* **current** – everything else. Only these trigger flags.

Negated and historical symptoms are returned in `negated_symptoms` / `historical_symptoms` so a doctor can see them.

## Deliberately conservative choices (to avoid hiding urgent symptoms)

* Plain `no` / `not` stops at **`and`** and at a **comma**: "no chest pain, sweating heavily" keeps the sweating active.
  Only explicit list cues (`denies`, `without`, `negative for`) cover a whole list.
* A resumer word (`has`, `reports`, `complains of`, `with`, `also`, ...) ends a negation.
* `not sure / not certain` is treated as doubt, not denial.
* "Cannot breathe", "not able to breathe" are symptoms in themselves and are never read as negated.
* A clause mixing a past and a present cue ("chest pain 3 years ago, again now with sweating") is treated as **current**.
* Hindi/Marathi negation is only applied to the nearest preceding symptom (plus an "or"-list), never across "and".
* Yes/no answers keep their question context (`{"fainting": "yes"}` is fainting; `{"sweating": "no"}` is negated).

## Known limitations

* Phrase matching, not understanding: general misspellings, slang and Tamil/Telugu/Bengali symptom text are **not** recognised
  (only the word "fever" in those languages is, for the temperature rule). A *fixed set* of Latin-script Hindi/Marathi phrases
  and a few Devanagari spelling variants were added (see below); other transliterations are not recognised.
* Hindi/Marathi phrase lists were written without a clinical-linguistics review and need validation by native-speaking clinicians.
* Sarcasm, double negatives, long sentences and unusual word order can be misclassified.
* Free-text severity/pain scores are not interpreted, except the fever temperature above.
* Thresholds and rule combinations are examples for a prototype; they have **not** been clinically validated.
* The rules must be reviewed and signed off by a qualified clinician before any real use.

## Risk-flag layer (added in this version)

`backend/app/services/risk_flag_service.py` wraps the engine above (the engine is unchanged apart from extra phrases and a
`triggers` list per flag). It does not replace it and uses no generative AI.

**Severity levels:** `emergency` (immediate attention) · `urgent` (urgent clinical review) · `important` · `informational`.

| Rule | Displayed severity | Basis |
|---|---|---|
| `breathing`, `chest_pain`, `fainting`, `general` (bleeding / seizure / unresponsive), `extreme_fever` (> 40.0 °C) | emergency | engine rule fired |
| `neurological` (severe headache + neuro symptom) | urgent | engine rule fired |
| `ocr_critical` (report itself prints "Critical") | important | document value, copied not judged |
| `ocr_allergy` (allergy printed in a document) | important | document value |
| `ocr_report_flag` (report prints H/L/High/Low/Abnormal) | informational | document value, copied not judged |
| `ocr_uncertain` (unreadable values exist) | informational | OCR uncertainty; values themselves are not interpreted |

*The mapping of rules to "emergency" is a design choice for the prototype and needs clinical sign-off.*

**Every flag carries:** title, severity, trigger, source, explanation, recommended action, timestamp, language, and review state
(`reviewed_by_doctor`, `reviewed_by`, `reviewed_at`, note). Titles, explanations and actions are available in English, Hindi and
Marathi (the wording is unreviewed by clinicians or linguists).

**Sources are never merged:** `patient_reported` (typed/spoken answers), `ocr_extracted` (unconfirmed document value) and
`ocr_patient_confirmed`. A document value never becomes a patient-reported symptom.

**Behaviour**
* Emergency/urgent flags are shown in the interview **as soon as an answer is saved** (`GET /sessions/{id}/red-flags` returns
  `risk_flags`); they do not wait for the interview to end, and the OPD confirmation step repeats the warning.
* Missing symptoms are not negatives; negated and historical mentions do not flag; unreadable OCR values are never interpreted;
  a high value is not judged by MediKiosk, only the report's own marker is shown.
* Duplicates are consolidated per (rule, source, document, trigger). Re-running after a patient correction **supersedes** flags
  that no longer apply (status `superseded`, audit `risk_flag_superseded`) and keeps review state on unchanged ones.
* Doctors acknowledge flags for their assigned cases (`PATCH /opd/doctor/cases/{id}/flags/{flag}/review`); creation,
  supersession and review are audited. Admin audit views do not show which rule fired.

**Added phrases (tests in `test_risk_flags_multilingual.py`):** Latin-script Hindi/Marathi such as `seene mein dard`,
`chhatit dukhtay`, `saans nahi aa rahi`, `pasina`, `ghaam`, `behosh`, `khoon ki ulti`, `tez sar dard`; Devanagari spelling
variants (`सीने मे दर्द`, `सांस लेने मे तकलीफ`); Latin-script negators (`nahi hai`, `nahin`, `nahi aahe`).
Every implemented language path has at least one positive and one negated test (13 positive cases, 7 negation/absence cases).

**Not claimed:** comprehensive multilingual coverage or clinical validation. Speech-to-text output that differs from the
listed spellings will be missed.

## Skipped answers

A skipped interview question is stored as the marker `__skipped__`. It is never evaluated by the red-flag engine and is shown
to the doctor as "Not answered (skipped by patient)", so a skipped question can neither raise nor suppress a flag and is not read as "no".
The chief complaint itself cannot be skipped.
