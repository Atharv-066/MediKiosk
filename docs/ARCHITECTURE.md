# Architecture

MediKiosk keeps its original architecture: **React 19 + Vite** frontend, **FastAPI + SQLite** backend. Nothing was
rebuilt from scratch; the four portals are layered onto the existing services.

```
frontend/src
  App.jsx                    shell: language, sign-in, interview state, screen switching
  pages/                     PatientLogin, DoctorLogin, AdminLogin
  screens/
    WelcomeScreen            four portal entry points
    PatientPortalScreen      Portal 1  (record, documents, consent centre, visits, alerts)
    InterviewScreen          adaptive CURRENT-problem questions for Instant OPD (+ skip, live emergency banner)
    MedicalProfileScreen     My Medical History: saved family + personal history (never a consultation)
    InstantOpdScreen         Portal 2  (5-step consultation workspace)
    DoctorWorkspaceScreen    Portal 3  (queue, case, flags, access request, assessment)
    AdminPortalScreen        Portal 4  (overview, accounts, requests, audit)
  components/                DocumentInsights (status + extraction + follow-ups), PortalExtras, OpdReportView, EmergencyBanner
  api/client.js              token storage, apiFetch, api() JSON helper with safe errors
  i18n.js                    English / Hindi / Marathi strings for portal chrome

backend/app
  main.py                    app, CORS, global error handler, router registration
  api/                       auth, patient_record, session, history_access, opd, admin, interview, doctors, ...
  services/                  all business logic (routes stay thin)
  database.py                SQLite schema + additive migrations (re-runnable)
```

## Services (one implementation per feature)

| Service | Responsibility |
|---|---|
| `demo_auth_service` | Demo tokens for `patient`, `doctor`, `admin`; optional PINs; active-account check on every request; login audit |
| `admin_registry`, `doctor_registry` | Registered, activatable administrators and doctors |
| `ocr_service`, `file_validation` | Tesseract/Poppler OCR (unchanged) and upload validation |
| `extraction_service` | Rule-based structured extraction from raw OCR text, with `extracted / uncertain / missing` status |
| `followup_service` | Targeted follow-up questions (en/hi/mr), answers, field corrections, persistence |
| `red_flag_engine` | Original phrase/negation engine, now with Latin-script variants and structured triggers |
| `risk_flag_service` | Severity, provenance, explanation, persistence, reassessment, doctor review |
| `interview_engine`, `session_service`, `history_intake_service` | Adaptive interview and the guarded session state machine (unchanged logic) |
| `opd_service` | OPD report builder and the **single-transaction** submission |
| `history_access_service` | Categorised, reasoned, time-limited, withdrawable access |
| `profile_service` | Saved family history (yes/no/unknown, relatives) and personal history; upserts, partial updates, explicit `not_provided`, audit |
| `patient_record_service` | Longitudinal record; corrections supersede (never overwrite); five document states |
| `admin_service` | Counts, account metadata, requests, whitelisted audit view - no clinical reads |

## Data model (additive; existing tables untouched)

New: `admins`, `document_extractions`, `opd_visits`, `risk_flags`, `admin_requests`, `patient_family_history`, `patient_personal_history`.
New columns: `patients.active`, `doctors.created_at/specialty`, `superseded_at/superseded_by/category` on the four history
tables, `reason/categories/withdrawn_at` on `history_access_requests`. All are added with `ALTER TABLE ... ADD COLUMN`
guarded by `PRAGMA table_info`, so an existing database is upgraded in place with no data loss.

Separation of concerns in storage:

| Concept | Where |
|---|---|
| Original file | `uploads/medical_documents/` (path never returned to clients) |
| Raw OCR text | `documents.ocr_text` |
| Structured OCR extraction | `document_extractions.extraction` |
| Patient answers / corrections | `document_extractions.followup_answers`, `.patient_corrections` |
| Patient review text / confirmation | `documents.patient_review_text`, `patient_confirmed(_at)` |
| Doctor verification | `documents.verified`, `doctor_review` |
| Longitudinal history | `medical_history`, `surgery_history`, `medications`, `allergies` (+ superseded rows) |
| Completed intake (not yet shared) | `history_intakes` |
| A consultation | `opd_visits` (snapshot of exactly what was shared) + `visits` (legacy assessment record) |
| Doctor assessment | `opd_visits.assessment` - never merged into patient history |
| Risk flags | `risk_flags` (active / superseded, reviewer, timestamps) |
| Audit | `audit_events` |

## Key flows

* **History completion** `POST /sessions/{id}/complete` saves the intake and returns `submitted_to_doctor: false` with
  `next_steps`. No doctor queue row is created.
* **Instant OPD** `POST /opd/{id}/preview` (read-only) then `POST /opd/{id}/submit` (needs `confirmed: true`).
  Submission claims the intake, inserts `opd_visits`, syncs flags, moves the session to `waiting` and writes the audit row
  inside one transaction (a failure rolls everything back; covered by a test).
* **Doctor case** `GET /opd/doctor/cases/{id}` returns only the stored snapshot. Historical data is a different endpoint
  that needs an approved, unexpired, un-withdrawn, case-scoped request, and returns only approved categories.

## Longitudinal profile versus consultation (kept apart end to end)

| | My Medical History (profile) | Instant OPD (consultation) |
|---|---|---|
| Question | background: family + lifestyle (+ existing conditions, surgeries, medicines, allergies, documents) | the problem the patient has **now** |
| UI | `MedicalProfileScreen` | consent -> details -> `InterviewScreen` -> `InstantOpdScreen` |
| Engine | none (forms) | `interview_engine` pathways: chest pain, fever, abdominal pain, headache, general. Never asks family/lifestyle questions (tested) |
| Tables | `patient_family_history`, `patient_personal_history`, existing history tables | `sessions`, `history_intakes`, `opd_visits`, `visits`, `risk_flags` |
| ID | patient ID | unique consultation/visit ID per intake |
| Sent to a doctor | only if the patient ticks a category at submission, or approves an access request | the confirmed report snapshot only |
| Changed by the other? | no | no (tested: profile identical after one or two consultations; new complaint never becomes permanent history) |

Profile storage: one row per (patient, condition) in `patient_family_history` with `status IN ('yes','no','unknown')`
(`UNIQUE(patient_id, condition_key)` prevents duplicates; relatives are a JSON list on the row). One row per patient in
`patient_personal_history` holds a JSON object of the habits answered. **A missing row/key is "Not provided"** and is
returned explicitly as `not_provided`; it is never converted to `no`. Hereditary conditions are stored as separate rows keyed
`hereditary:<name>`.

Report sections carry an `origin`: `current_consultation` or `saved_profile`. The report is a frozen snapshot, so later
profile edits do not rewrite what a doctor already received. Skipped interview questions are stored as the marker
`__skipped__`, shown as "Not answered (skipped by patient)" and excluded from red-flag evaluation.
