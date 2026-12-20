# Changes

## Profile / consultation separation release (this version)

Legend: **verified** = covered by an executed test; **unverified** = implemented but not exercised in the build sandbox (see `docs/TEST_REPORT.md`).

* **My Medical History (new, `MedicalProfileScreen`)** - reusable saved profile: family history for diabetes, hypertension, heart disease, cancer and named hereditary conditions (Yes / No / Unknown / Not provided, relatives, age at diagnosis, notes) and personal history (diet, sleep, activity, smoking, alcohol, tobacco with optional details). Edits update in place (no duplicates); partial updates leave everything else intact; saving never creates a consultation or sends anything to a doctor. Backend: `services/profile_service.py`, tables `patient_family_history` / `patient_personal_history`, `GET /patients/{id}/profile`, `PUT .../profile/family-history`, `PUT .../profile/personal-history`. *Backend verified; UI render-only.*
* **Instant OPD is a fresh consultation** - the Patient Portal now has two separate actions (My Medical History / Instant OPD). The interview asks only about the current problem and never family/lifestyle questions (tested). Engine upgrades: onset/duration/severity/previous-episode/aggravating-relieving questions added across the chest-pain, abdominal-pain and headache pathways; the general pathway now asks a short common sequence (description, onset, duration, severity, associated symptoms, previous episodes); questions can be **skipped** (stored as `__skipped__`, shown as "Not answered", ignored by red flags). A new consultation resets all interview state and prefills known identity details. *Verified (engine, separation, skips); UI render-only.*
* **Sharing** - `family_history` and `personal_history` are new shareable categories at submission (unticked by default) and new historical-access categories. The report labels every item `current_consultation` or `saved_profile`; unanswered profile questions reach the doctor as "Not provided", never "No". The report is a frozen snapshot. *Verified.*
* **Doctor Portal** - case view split into "A. Current consultation" and "B. Saved historical information", with the four states shown distinctly. *Backend verified; UI render-only.*
* **Compatibility** - schema changes are additive (`CREATE TABLE IF NOT EXISTS`); an older database is upgraded without data loss (tested by dropping the new tables and re-initialising). Existing models `FamilyHistory`/`PersonalHistory` were extended (new `entries`, `tobacco`), not duplicated. The existing history-category feature (`medical_history.category`) is unchanged.
* **Tests** - +31 backend tests and +7 frontend tests (198 backend and 26 frontend executed, all pass); one HTTP-level profile test added but not executed here.
* Fixed during testing: personal-history "Unknown / prefer not to say" was displayed as "Unknown".

---

# Four-portal release (previous version)

## Four-portal release details

Legend: **verified** = covered by an executed test or check; **unverified** = implemented but not exercised in the build sandbox (see `docs/TEST_REPORT.md`).

### Portals
* **Administrative Portal (new)** - `api/admin.py`, `services/admin_service.py`, `admin_registry.py`, `AdminLogin`, `AdminPortalScreen`. Separate `admin` role, PIN-protected demo sign-in, DB-derived statistics, patient/doctor account metadata (counts only), doctor registration, activate/deactivate (ends live sessions), account requests, filtered audit trail. No clinical reads. *Backend verified; UI render-only.*
* **Instant OPD (now distinct)** - `services/opd_service.py`, `api/opd.py`, `InstantOpdScreen`. Preview -> explicit confirmation -> atomic submission creating an `opd_visits` snapshot; patient chooses categories and confirmed documents to share. The old `submit-opd` route now also requires `confirmed: true`. *Verified (incl. rollback test).*
* **Doctor Portal (rebuilt around the snapshot)** - `DoctorWorkspaceScreen`; queue stats, provenance-labelled report, flag review, document verification of shared documents, access requests with reason + categories, assessment stored on the visit only. *Backend verified; UI render-only.*
* **Patient Portal** - five separate document statuses, view-original, extraction + follow-ups per document, history corrections that keep earlier values, consent centre (reason, categories, approve/decline/withdraw, history), consultations list, risk alerts, all document categories. History completion shows "Medical history recorded successfully" and offers *Return to Patient Portal* / *Start Instant OPD* without redirecting. *Backend verified; UI render-only.*
* Welcome screen now offers the four portals; removed the misleading "ABHA Number" wording from patient login.

### OCR
* `extraction_service.py` (structured fields with `extracted/uncertain/missing`), `followup_service.py` (targeted en/hi/mr questions, "I don't know", skip, dedupe against confirmed history, cross-document conflicts), `document_extractions` table. Raw OCR, extraction, patient answers/corrections, confirmation and doctor verification are stored separately. Real Tesseract tests added. *Verified.*

### Risk flags
* `risk_flag_service.py`: four severities, source, trigger, explanation, action, timestamp, review state; OCR-derived flags kept distinct from patient-reported; consolidation; reassessment on correction; persistence and audit; doctor acknowledgement. Engine extended with Latin-script Hindi/Marathi and spelling variants and structured `triggers` (all 33 original engine tests still pass). Live emergency banner during the interview. *Verified (UI call unverified).*

### Access control and data
* Historical access: categories, reason, configurable window (`MEDIKIOSK_ACCESS_WINDOW_MINUTES`), withdrawal, category-filtered summary. *Verified.*
* Additive schema (`admins`, `document_extractions`, `opd_visits`, `risk_flags`, `admin_requests`; new columns); corrections supersede instead of overwrite. Login success/failure, uploads, OCR, history completion, consent and admin actions are audited. Deactivated accounts cannot sign in. *Verified.*

### Removed
* Orphaned screens/components replaced by the new workspaces (`DoctorQueueScreen`, `DoctorCaseReviewScreen`, `DoctorScreen`, `OpdReviewScreen`, `HistoryAccessRequestsSection`, `CaseInformationPanel`, `DoctorAssessmentPanel`, `DocumentVerificationSection`, `HistoricalAccessPanel`, `RedFlagPanel`) and their dead handlers in `App.jsx`.

### Tests
* +83 backend tests (167 executed in total, all pass), +16 frontend tests (19 pass). HTTP-level tests written but not executed here.

### Known gaps
See README *Known limitations* and `docs/TEST_REPORT.md`.

---

# Earlier change log (previous version)

## Previous version (mapped to the 80-step work path)

Legend: **✅ done and verified here** (executed tests / lint / script run) · **🟡 done, not executed here**
(API tests or a Vite build were not runnable in the build sandbox; run them locally) · **⬜ not done**

## Phase 1 – Critical backend workflow bugs
1. ✅ Session status transitions rewritten as a guarded state machine (`session_service.py`).
2. ✅ `complete_session`, `grant_consent`, `update_session` (and `update_patient`) can no longer revert completed/submitted cases (API → 409).
3. ✅ Submitted cases live in the persistent `sessions` table (re-hydrated from `history_intakes` if a row is missing) and stay in the assigned doctor's queue.
4. ✅ Doctor IDs validated against the `doctors` registry at login and at OPD submission (`doctor_registry.py`; `GET /api/v1/doctors`).
5. 🟡 `/translation/translate`, `/interview/next-question`, `/clinical/validate` now require a token.
6. ✅ Doctor verification requires OCR `completed` **and** patient confirmation (409 otherwise).
7. 🟡 `/clinical/validate` performs six named consistency checks and lists them in `checks_performed`; no longer echoes input.
8. ✅/🟡 Regression tests: items 1-4 and 6 executed at service level; HTTP-level tests for all seven are in `tests/test_api_phase1_regressions.py` (not executed here).

## Phase 2 – Red-flag engine
9-14. ✅ Rewritten with clause-level negation (English), Hindi and Marathi phrases/negation, mixed-symptom handling, current-vs-historical detection; 33 automated tests executed and passing.
15. 🟡 Rules reviewed for safety bias and limitations documented (`docs/RED_FLAG_RULES.md`). **No clinician has reviewed the rules or the Hindi/Marathi phrase lists.**

## Phase 3 – Upload and OCR hardening
16. ✅ Real type detected from content and decoded (PDF/PNG/JPEG); extensions and client MIME types ignored (unit-tested).
17. 🟡 10 MB limit kept and enforced while streaming the upload in 64 KB chunks.
18. 🟡 OCR runs via `run_in_threadpool`.
19-20. 🟡 Generic client errors; details only in the server log; `ocr_error` stored as `OCR_FAILED`; paths never returned.
21-22. ✅ Raw OCR text kept separate; doctor verification is bound to the patient-confirmed text (SHA-256) and cleared if that text changes.
23. ✅/🟡 Validation of PDF/PNG/JPG/JPEG, malformed and oversize pixel counts unit-tested; HTTP upload tests (oversized file, OCR failure) written, not executed. Real Tesseract OCR smoke tests on the sample PNG and PDF ran successfully.

## Phase 4 – Database integrity and historical access
24. ✅ `PRAGMA foreign_keys=ON` on every connection (tested).
25. ✅ Orphan check at start-up (logged) plus `scripts/check_db_integrity.py`; nothing is deleted automatically.
26-27. ✅ Timestamps parsed as aware UTC datetimes (`utils/timeutil.py`); no string comparison.
28. ✅ Valid, expired and exact-boundary approvals tested (an approval expiring at *now* is expired).
29. 🟡 Patient ownership / doctor-case checks retained and covered by API tests (not executed).
30. ✅ Declined, pending, expired, garbage-expiry approvals never grant access.
31. 🟡 `GET /patients/{id}/audit-events` (owner only) added; API authorisation tests written, not executed.

## Phase 5 – Persistence
32. ✅ `docs/SESSION_PERSISTENCE.md`. 33. ✅ Sessions in SQLite. 34. ✅ Auth sessions in SQLite (hashed tokens, expiry, revocation).
35. ✅ Plan in `docs/AUTH_COOKIE_MIGRATION.md`. 36. ⬜ Not applicable: cookie auth was **not** adopted, so no CSRF/cookie code was added.
37-38. ✅ Recovery, expiry, logout, restart and no-duplicate-visit tested at service level; HTTP restart test written, not executed.

## Phase 6 – Frontend
39. ✅ All 20 `console.log` calls removed. 40. ✅ `encodeURIComponent` on the red-flags URL (and the other session-ID URLs).
41. ✅ Title is "MediKiosk".
42-43. 🟡 `App.jsx` 3,613 → ~1,880 lines: 10 screen components, 13 section components, `api/client.js`, `constants.js`, `utils/`. Handlers/state remain in `App.jsx` (not moved into hooks).
44. 🟡 Extraction was mechanical (AST-based); ESLint `no-undef` confirms every prop is wired. Not exercised in a browser.
45. 🟡 Tests cover the API client and utilities only. 46. ✅ ESLint run after each stage (clean; also fixed 2 pre-existing errors + 1 warning). ⬜ `npm run build` not run.

## Phase 7 – Portability and maintainability
47. ✅ OCR scripts use `pathlib` (run successfully). 48. ✅ Stored paths are forward-slash relative; legacy backslash rows are normalised at start-up.
49. ✅ BOM removed. 50. 🟡 Versions pinned to those in the original `.venv`. 51. ⬜ Clean install not tested (no network).
52. ✅ `list_audit_events` now used (owner-only endpoint). 53. ✅ Removed: three `App.jsx` backups, `frontend/ttt.txt`, `backend/app/routes/translation.py`, `backend/package-lock.json`, `medikiosk_old/` (nothing referenced them).
54. ✅ `frontend/package-lock.json` kept (dependencies unchanged; only an `npm test` script was added). 55. ✅ `.gitignore` files; excluded from the ZIP.

## Phase 8 – End-to-end regression testing
56-66. 🟡 Written as `tests/test_api_access_and_e2e.py` and related files; the service-level equivalents were executed. Not executed over HTTP here.
67. ✅ Compile check, service tests, ESLint, frontend tests ran; ⬜ API tests, build not run. 68. n/a.

## Phase 9 – Final validation and packaging
69. ⬜ Only the service-level critical tests were run. 70. ✅ `docs/SECURITY_REVIEW.md`. 71. ✅ validation response lists exactly the checks run.
72. ✅ `disclaimer` in every red-flag response and shown in the doctor UI. 73. ✅ `scripts/seed_demo_data.py` builds a synthetic-only DB (ran OK); the DB itself is generated on demand, per item 74.
74. ✅ `medikiosk.db`, `uploads/`, `.env`, `.venv`, `node_modules` excluded. 75. ✅ `.env.example` documents OCR/app settings.
76. ✅ ZIP scanned for databases, uploads, `.env`, keys, caches. 77. ⬜ Install/start from the clean package not run. 78. ⬜ No live demonstration.
79. ✅ README updated with setup, configuration, limitations and the actual test results. 80. ✅ Clean ZIP produced.

## Behaviour changes to be aware of
- Doctor login now fails for IDs not in the registry (default `DOC-001`, `DOC-002`).
- `/api/v1/clinical/validate` no longer returns the submitted `data`.
- Completed/submitted sessions return **409** for edits.
- Uploads whose content is not a real PDF/PNG/JPEG are rejected even with a valid extension.
- Existing databases keep working: new tables are added on start-up; foreign keys are enforced for new writes.
