# MediKiosk

MediKiosk helps patients build a structured, reusable medical history **before** an OPD consultation: by voice or text
(English, Hindi, Marathi), with uploaded prescriptions and reports read by OCR, targeted follow-up questions where the
documents are unclear, rule-based warning flags, and **patient-controlled sharing** with a doctor.

It has **four separate portals** (React/Vite frontend, FastAPI + SQLite backend):

| Portal | Who | What it does |
|---|---|---|
| **Patient Portal** | patient | two clearly separate actions: **My Medical History** (saved health profile) and **Instant OPD** (a new consultation). Also records (corrections keep earlier values), documents with five separate statuses + OCR review + follow-up questions, consent centre (approve/decline/withdraw), consultations, risk alerts |
| **My Medical History** | patient | reusable, longitudinal profile: family history (Yes / No / Unknown / Not provided, relatives, age at diagnosis) and personal history (diet, sleep, activity, smoking, alcohol, tobacco), plus the existing conditions, surgeries, medicines, allergies and documents. Saving it never creates a consultation and sends nothing to a doctor |
| **Instant OPD** | patient, by explicit choice | a fresh consultation about **today's problem** (adaptive questions, skippable): questions -> report preview -> doctor and what to share -> explicit confirmation -> submitted as a separate OPD visit. Saved-profile sections are shared only if the patient ticks them |
| **Doctor Portal** | doctor | own queue, current-consultation report with provenance labels, risk flags (acknowledge), document verification, historical-access requests with reason + categories, doctor-authored assessment |
| **Administrative Portal** | administrator | database-derived statistics, account activation/doctor registration, account requests, audit monitoring. **No patient clinical content** |

> **This is a demonstration, not a production clinical system.** Sign-in is demonstration authentication (IDs, optional
> PINs) and is **not identity verification**. There is **no ABHA/ABDM integration**. Risk flags are decision support, not
> diagnoses, and the rules have **not been clinically validated**. Use synthetic data only.
> See `docs/` and *Known limitations* below.

## Documentation

`docs/ARCHITECTURE.md` · `docs/PORTAL_PERMISSIONS.md` · `docs/OCR_WORKFLOW.md` · `docs/RED_FLAG_RULES.md` ·
`docs/SECURITY_REVIEW.md` · `docs/TEST_REPORT.md` · `CHANGES.md` · `docs/SESSION_PERSISTENCE.md` · `docs/AUTH_COOKIE_MIGRATION.md`

## Requirements

* Python 3.10+, Node.js 20+ and npm
* Tesseract OCR (English data) and Poppler (for PDFs). Without them uploads are kept with status `failed`.
  Windows: Tesseract from the UB-Mannheim installer, Poppler from a release zip; note both paths for `backend/.env`.

## Windows setup (PowerShell, VS Code terminal)

Open the project folder in VS Code (`code .`), then use **two terminals**.

**Terminal 1 - backend**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
# If activation is blocked:  Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
pip install -r requirements.txt
pip install -r requirements-dev.txt
Copy-Item .env.example .env
# Edit .env: set TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe and POPPLER_PATH=C:\poppler\Library\bin
python scripts/seed_demo_data.py          # optional: synthetic demo data (add --force to recreate)
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

API docs: http://127.0.0.1:8000/docs

**Terminal 2 - frontend**

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Open http://localhost:5173.

### Demo sign-ins

| Portal | Identifier | Credential |
|---|---|---|
| Patient / Instant OPD | `DEMO-PAT-001`, `DEMO-PAT-002` (after seeding) or any new ID | none (unless `MEDIKIOSK_PATIENT_DEMO_PIN` is set) |
| Doctor | `DOC-001`, `DOC-002` | any text in the password box (unless `MEDIKIOSK_DOCTOR_DEMO_PIN` is set) |
| Administrator | `ADM-001` | PIN `admin-demo` (change with `MEDIKIOSK_ADMIN_DEMO_PIN`) |

### Configuration (`backend/.env`)

| Variable | Purpose |
|---|---|
| `TESSERACT_CMD`, `POPPLER_PATH` | OCR tool locations (blank = use `PATH`) |
| `OPENAI_API_KEY`, `OPENAI_TRANSLATION_MODEL` | Optional translation; without a key the original text is returned. Not used for extraction or risk flags. Never exposed to the frontend |
| `MEDIKIOSK_DB_PATH` | SQLite file |
| `MEDIKIOSK_DOCTORS` / `MEDIKIOSK_ADMINS` | Registered doctors / administrators, `ID:Name;ID:Name` |
| `MEDIKIOSK_ADMIN_DEMO_PIN`, `MEDIKIOSK_DOCTOR_DEMO_PIN`, `MEDIKIOSK_PATIENT_DEMO_PIN` | Demonstration PINs |
| `MEDIKIOSK_ACCESS_WINDOW_MINUTES` | Lifetime of approved historical access (default 30) |
| `MEDIKIOSK_TOKEN_TTL_HOURS`, `MEDIKIOSK_CORS_ORIGINS`, `MEDIKIOSK_LOG_LEVEL` | Session lifetime, CORS, logging |

An existing database is upgraded in place (additive columns/tables); nothing is deleted.

## Suggested demo (about 5 minutes)

1. **My Medical History** -> sign in as `DEMO-PAT-001` (has a saved profile) and open *My Medical History*: family history shows Yes (mother, diabetes), No (hypertension), Unknown (heart disease) and **Not provided** (cancer) as four different states. Edit one answer and save: it updates in place.
2. Sign in as `DEMO-PAT-002` (no saved profile). Open the seeded prescription in the Patient Portal: the medicine **duration is unreadable**, so only that question is asked. Confirm the text: statuses show *Patient confirmed* but not *Doctor verified*.
3. Choose **Instant OPD** (a new consultation, separate from the profile). Describe the problem, e.g. "chest pain and sweating" (or `सीने में दर्द और पसीना`): the emergency banner appears immediately. Use *Skip this question* on one question. Finish: you are told the answers are saved and **nothing has been sent**.
4. *Review report and choose doctor*: pick `DOC-001`; family/personal history are **unticked by default** (DEMO-PAT-002 has none, so they would show "Not provided", never "No"). Preview the 12-section report (labels: *Current consultation* vs *Saved profile*), tick the confirmation and submit.
5. **Doctor Portal** (`DOC-001`) -> the case shows section A (current consultation) only. Request *Family history* with a reason.
6. Back in the Patient Portal consent centre: approve; the doctor now sees only family history in section B; **Withdraw** and access ends at once.
7. **Administrative Portal** (`ADM-001`) -> statistics, accounts, audit trail - no clinical content.

## Tests

```powershell
cd backend
python -m unittest discover -s tests      # 198 service/handler tests (stdlib)
python -m pytest -q                       # also runs the HTTP-level tests (needs the real dependencies)
cd ..\frontend
npm run lint; npm test; npm run build
```

See `docs/TEST_REPORT.md` for exactly what was and was **not** run when this version was built (no HTTP stack, no Vite
build, no browser run were available).

## Known limitations

* Demonstration authentication only; tokens in `localStorage`; no rate limiting or lockout; unencrypted local storage; no antivirus scan or retention policy.
* Risk-flag rules and Hindi/Marathi wording are unreviewed by clinicians/linguists; matching is phrase-based.
* Extraction is rule-based and English-oriented; OCR is English-only and struggles with handwriting and poor scans.
* Answers for a completed consultation are fixed; to change them the patient redoes the consultation questions. Saved-profile entries and document fields can be corrected in place.
* In the My Medical History form, hereditary conditions entered earlier are listed in the review tab but are not editable in the form yet (add a new entry with the same name to update it). Family-history details are stored per condition as a list of relatives, not as separately queryable rows.
* The consultation interview text is English; Hindi/Marathi question text only appears if the optional translation key is configured. Portal labels and the new profile screen labels are English only except the strings in `frontend/src/i18n.js`.
* Administrator access to clinical data does not exist (by design); an audited exceptional-access process is not implemented.
* The frontend was verified by server-rendering and static checks only; `npm run build`, ESLint and browser flows were not run in the build environment.
* `App.jsx` remains large (interview and record handlers were not moved into hooks).
* No ABHA/ABDM or FHIR integration.
