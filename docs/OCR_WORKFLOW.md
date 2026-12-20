# OCR, structured extraction and follow-up workflow

The Tesseract/Poppler foundation (`ocr_service.py`, `file_validation.py`) is unchanged. Two layers were added on top.

## Pipeline

1. **Upload** (`POST /patients/{id}/documents`): extension, MIME type, size (10 MB, enforced while streaming), real
   content type (PDF/PNG/JPEG decoded) and pixel cap are validated. The original is kept under a server-generated name.
2. **OCR** (threadpool): PDFs are rasterised page by page (multi-page supported, `--- Page N ---` separators), images are
   preprocessed, Tesseract runs. Failures set `ocr_status = failed` with a generic message; the file is kept.
3. **Raw text** is stored unchanged in `documents.ocr_text`.
4. **Structured extraction** (`extraction_service.extract_structured`) fills `document_extractions.extraction`.
5. **Follow-up questions** (`followup_service.build_followups`) are derived from the gaps.
6. **Patient review**: the patient can view the original file, edit the text, answer/skip questions, correct individual
   fields, and confirm. 7. **Doctor verification** is a separate later step.

## What is extracted (only if literally present)

Patient name, age, sex; report date; facility; diagnosis / impression; conditions (`h/o`, `k/c/o`); symptoms; allergies
(including explicit "no known allergies"); surgeries; medications (name, strength, frequency, duration); lab results
(test, result, unit, reference range, the report's own H/L/High/Low/Critical marker, test date).

Each field is `{value, status, confidence, evidence}` with status `extracted | uncertain | missing`.
`confidence` is a coarse heuristic (label-anchored ≈ 0.8-0.9, pattern-only ≈ 0.5-0.7, uncertain ≈ 0.1-0.3), **not** a
calibrated probability.

* Missing → `value: null`. Nothing is guessed or defaulted.
* Placeholders (`??`, `[illegible]`, `###`) and digit/letter confusions in numbers (`4O mg`) → `uncertain`; such values are
  never interpreted and never raise clinical flags.
* A strength like `500 mg` is never read as a duration.
* Abnormal markers are copied only when printed in the report; MediKiosk does not decide that 7.1 % is high.
* Dates are kept as printed (no day/month guessing).

## Follow-up questions

Generated only for: unreadable/missing medicine **duration**, **strength** or **frequency**; a missing/unreadable **report date**
when the document has lab results; an unreadable **lab result**; a document **name that clearly differs** from the profile;
two documents giving **different strengths** for one medicine; an **allergy** printed in the document but absent from the
confirmed history.

Suppressed when the medicine is already in the confirmed history, when the question was answered or skipped, and
de-duplicated by stable IDs (`med0.duration`, `report_date`, ...). Questions exist in English, Hindi and Marathi and are
re-worded when the patient's language differs. Every question offers **"I don't know"** and **"Please confirm with my doctor"**
and can be skipped. Example (English):

> The duration of Metformin could not be clearly identified. Can you confirm how long you were instructed to take this medicine?

## Separation of states

| State | Stored in | Meaning |
|---|---|---|
| Uploaded | `documents` | file received |
| OCR processed | `documents.ocr_status` | text extracted (or failed) |
| Patient reviewed | `patient_review_text` | patient saved a reviewed text |
| Patient confirmed | `patient_confirmed(_at)` | patient says text matches the document |
| Doctor verified | `verified`, `doctor_review` | a doctor verified the patient-confirmed text; cleared if that text changes |

Patient answers and corrections live in their own columns with `answered_by: "patient"`, timestamps, and for corrections
the original OCR value. A re-extraction drops answers whose questions no longer exist. Patient answers never overwrite the
OCR extraction (tested), and never set doctor verification.

## Limitations

* Rule-based, English-oriented extraction tuned to common Indian prescription/lab layouts; unusual layouts, handwriting,
  tables split across columns and non-English text will be missed or marked uncertain.
* No AI extraction is used. (If added later it must return validated structured output and never overwrite patient data.)
* OCR itself is English-only (`eng` data).
* Clinical interpretation of values is intentionally absent.
