# Test report

Everything below was produced in the build sandbox. **Read the "not run" section: the sandbox had no network, no FastAPI,
no pydantic, no pytest and no Vite binary, so the real HTTP stack and the production build were not exercised.**

## How the executable tests were run

Backend (stdlib `unittest`, real SQLite, real Tesseract/Poppler):

```
cd backend
python -m unittest discover -s tests
```

Because FastAPI/pydantic could not be installed, route handlers were imported against a **sandbox-only stand-in** for
`fastapi`/`pydantic` (not part of the ZIP) that lets handler functions be called directly with an injected identity - the
same object FastAPI's dependency would pass. The real authorization code, services and database ran; routing, request-body
validation and serialization did **not**. With the real packages installed, the same tests run unchanged.

Frontend: `cd frontend && npm test` (`node --import tsx --test tests/*.test.js`), React server rendering, no browser.

## Results

| Suite | Tests | Result |
|---|---:|---|
| `test_red_flag_engine.py` (existing) | 33 | passed |
| `test_risk_flags_multilingual.py` (new: en/hi/mr rules, negation, severity, OCR provenance, persistence, reassessment, review) | 16 | passed |
| `test_extraction_and_followups.py` (new: extraction, uncertainty, targeted questions, dedupe, conflicts, en/hi/mr text, answers kept apart from OCR) | 25 | passed |
| `test_portals_opd_access_admin.py` (new: history-completion-no-submit, explicit confirmation, atomic OPD, doctor isolation, snapshot privacy, assessment ownership, 5 document states, categorised access, expiry, withdrawal, ID tampering, admin role checks, admin privacy, account activation, requests, audit, FK integrity, history versioning) | 38 | passed |
| `test_profile_and_consultation.py` (new: family/personal history states, editing, validation, ownership, engine separation, skips, separate consultations, sharing, doctor display with consent, incomplete profile, rollback, old-database upgrade) | 31 | passed |
| `test_ocr_pipeline_real.py` (new: real Tesseract on PNG, 2-page PDF, blank image, corrupt file -> extraction -> follow-ups) | 4 | passed |
| `test_session_service.py`, `test_history_access_service.py`, `test_database_and_auth.py`, `test_files_and_documents.py` (existing) | 17 + 11 + 12 + 11 | passed |
| **Backend total executed** | **198** | **198 passed, 0 failed** |
| Frontend (`tests/*.test.js`) | 26 | **26 passed** |
| `python -m compileall app tests scripts` | - | passed |
| Static check of `frontend/src` (TypeScript compiler: syntax, undefined names, unused locals) | - | clean |
| `scripts/seed_demo_data.py` | - | ran on a temporary DB |
| JSX syntax / undefined-name / unused-variable check of all `frontend/src` (TypeScript compiler) | - | no syntax errors, no undefined names, no unused locals |

The pre-existing HTTP-level files (`test_api_access_and_e2e.py`, `test_api_phase1_regressions.py`, `test_api_uploads.py`,
`test_hackathon_workflows.py`) were updated for the new mandatory `confirmed: true` on OPD submission.

## Profile versus consultation: acceptance scenarios

| # | Scenario | Evidence (all executed unless noted) |
|---|---|---|
| 1 | Family history: diabetes / Yes / Mother persists after leaving and returning | `test_1_family_history_persists_with_relative` (uses the profile endpoint handler) |
| 2 | No vs Unknown vs skipped stay three different states | `test_2_no_unknown_and_not_provided_are_three_different_states` (also checks no row exists for the skipped question) |
| 3 | Personal history persists (vegetarian, disturbed sleep, low activity, former smoking + details) | `test_3_personal_history_persists` |
| 4 | Editing updates in place; other answers intact; repeats make no duplicates | `test_4_editing_updates_in_place...`, `test_identical_resave...` |
| 5 | Instant OPD creates a separate consultation; profile not overwritten | `test_5_and_6_consultations_are_separate_and_profile_is_untouched` |
| 6 | Two consultations (fever, headache) remain separate; profile unchanged | same test |
| 7 | Doctor sees current complaint/answers; history hidden until approved; then only approved categories; current vs historical labelled | `test_7_doctor_needs_patient_approval...`, `test_current_data_is_marked_current...` (labels in the UI: render-tested only) |
| 8 | Incomplete profile does not block OPD; missing never becomes "No" | `test_8_incomplete_profile_does_not_block...` |
| 9 | Regression: login, ownership, history/surgery/medication/allergy, OCR upload/review/confirm/verify, consent, access expiry, doctor queues, red flags, audit, duplicate-submission protection | all pre-existing suites still pass (167 tests) plus `test_duplicate_submission_still_blocked`. Voice input and the language switch were **not** run (no browser); the files were not changed apart from the interview wiring |

## Critical scenarios (previous release)

| # | Scenario | Evidence |
|---|---|---|
| 1 | Patient history: complete -> success message -> stays in Patient Portal, nothing queued | `test_history_completion_never_submits_to_a_doctor`, `test_complete_handler_reports_patient_choice`, frontend completion test |
| 2 | OCR: upload -> text -> structured fields -> uncertain fields -> follow-ups -> review/confirm; OCR and patient data stored separately | `test_ocr_pipeline_real`, `FollowupPersistenceTests`, `test_verifying_shared_document_keeps_five_statuses_separate` |
| 3 | Instant OPD: explicit start, doctor, review, confirm; only the current consultation reaches that doctor | `OpdFlowTests`, frontend OPD test |
| 4 | Doctor privacy: snapshot visible, longitudinal record not | `test_doctor_sees_snapshot_not_longitudinal_history` |
| 5 | Historical access: approve -> only approved categories; expiry; withdrawal; tampering -> 403 | `HistoricalAccessTests` |
| 6 | Admin privacy: metadata and counts only | `test_admin_views_contain_no_clinical_content` |
| 7 | Risk flags in English, Hindi, Marathi with source and explanation, shown during the interview | `RuleTests`, frontend banner test (the live call in `App.jsx` was not run) |

## Not run / not verified

* **HTTP stack:** `tests/test_api_portals.py` (new, 6 tests incl. the profile endpoints) and the four pre-existing HTTP-level files need FastAPI, httpx and
  pytest. They were written/updated but **not executed**. Run `python -m pytest -q` locally first.
* **`npm run build`, `npm run lint`:** Vite and ESLint were not available. Run them locally.
* **Browser/E2E:** no browser test was run; the UI was only server-rendered. Click-through flows (answering a follow-up,
  confirming OPD submission, admin account toggles) have **not** been exercised in a browser; they call endpoints whose
  handlers are tested, but the React wiring is unverified at runtime.
* **Clean `pip install -r requirements.txt` / live server start-up / voice input:** not performed.
* Hindi/Marathi wording, risk-rule severities and the extraction heuristics are untested against real documents or by clinicians.
