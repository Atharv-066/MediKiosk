> **Historical document.** This describes the original hackathon iteration. Several statements below
> (for example "the interview session store remains in memory" and the verification list) are **superseded**:
> see `README.md`, `CHANGES.md` and `docs/` for the current behaviour.

# Hackathon Implementation Notes

## Implemented

### Patient-facing OCR
- Added a document upload/review section to the Patient Portal.
- Connected the UI to the existing FastAPI document upload endpoint.
- Supports the existing PDF, PNG, JPG and JPEG extensions and 10 MB server limit.
- Shows OCR status and clinical validation warnings.
- Allows the patient to review/edit extracted text before confirmation.
- Stores patient-reviewed text separately from raw OCR output and records a confirmation timestamp.
- Prevents an empty reviewed text from being marked confirmed.
- Removed hardcoded Windows-only Tesseract/Poppler paths; configuration now supports `TESSERACT_CMD` and `POPPLER_PATH` environment variables.
- Kept raw OCR text unchanged and distinguishes OCR extraction, patient confirmation and doctor verification.

### History completion and explicit OPD submission
- Completing the adaptive history now sets the session to `history_completed`; it is not automatically added to the doctor queue.
- Completed history is persisted in a dedicated `history_intakes` table, separate from `visits`.
- The success screen tells the patient that history was recorded and offers an explicit choice to return to the Patient Portal or continue to Instant OPD.
- The patient selects a demo doctor and explicitly submits the current report.
- Submission is claimed atomically in the database to prevent duplicate OPD submissions from creating/replacing visit records.
- The doctor queue is filtered to the authenticated demo doctor and can reconstruct submitted cases from persisted history-intake data after the in-memory session store is lost.

### Portal privacy and historical access
- Added role-specific, short-lived server-issued demo bearer tokens for patient and doctor portals.
- Patient record, document, review and history-intake endpoints verify that the patient role token subject matches the requested patient ID.
- The Doctor Portal no longer fetches the full patient record when opening an OPD case.
- Doctor queue responses contain current OPD case fields, not the full longitudinal record.
- Doctors can request historical access for a case assigned to their demo account.
- Patients can approve or decline requests from the Patient Portal.
- Historical data is returned only when patient, doctor, case, approval and expiry checks pass. Approval expires after 30 minutes.
- Historical access events and key consent actions are recorded in an audit table.
- Internal upload filesystem paths and raw OCR exception details are omitted from patient-record API responses.

### Startup reliability and documentation
- Translation is optional at startup; without a configured provider it returns the original text rather than stopping the API or falsely claiming translation occurred.
- Added backend/frontend `.env.example` files, development test requirements, setup instructions and this implementation report.
- Added integration tests for ownership, OCR review/confirmation, explicit OPD submission, doctor-specific queue filtering, consent approval/decline and expiry.

## Important prototype limitation

The demo login accepts the identifier entered by the user and does not independently verify patient identity or doctor credentials. Role and record-ownership checks are enforced after demo login, but a person who knows another patient's identifier can still claim that identifier in this prototype. Do not use real patient data or deploy for real clinical use. Production identity verification, authentication, secure storage, deployment hardening and regulatory review remain out of scope.

The existing adaptive interview session store remains in memory while completed intake records and submitted queue assignment metadata are persisted. The queue can be reconstructed from persisted submissions, but this is not a substitute for a full production session/workflow persistence design.

## Verification performed in the implementation environment

- `python -m pytest -q tests/test_hackathon_workflows.py` — **4 passed**.
- `python -m compileall -q app tests` — passed.
- FastAPI application import — passed; 39 routes registered.
- Uvicorn startup/shutdown smoke test — passed.
- React JSX syntax transpilation for `App.jsx`, `PatientLogin.jsx`, and `DoctorLogin.jsx` — passed.
- CSS parsing for `App.css` and `index.css` — passed.
- Actual Tesseract image OCR smoke test — passed on a generated sample image.
- Actual PDF-to-image OCR smoke test using Poppler — passed on a generated sample PDF.

A full Vite production build and ESLint run could not be performed in this environment because `frontend/node_modules` was not present and package-registry access was unavailable. Install frontend dependencies locally and run `npm run build` and `npm run lint` before the hackathon demo.

## Data excluded from the deliverable

The supplied ZIP included an existing local SQLite database containing patient-record rows and a runtime upload directory containing document files. Those runtime records/files are intentionally excluded from the modified ZIP to avoid redistributing possible clinical information. The application creates a fresh database at startup. The original ZIP should be retained separately if its local demo data is needed.
