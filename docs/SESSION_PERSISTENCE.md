# Session and authentication persistence

## What survives a backend restart (SQLite)

| State | Table | Notes |
|---|---|---|
| Interview sessions in **every** status (`created` ... `reviewed`) | `sessions` | JSON document + indexed `patient_id`, `doctor_id`, `status`. A patient can resume an unfinished interview. |
| Completed histories and OPD submission | `history_intakes`, `visits` | Submission claims the intake atomically; a second submit returns 409 and never creates a second visit. |
| Doctor queue | derived from `sessions` (re-hydrated from `history_intakes` if a row is missing) | A submitted case cannot drop out of the assigned doctor's queue. |
| Authentication sessions | `auth_sessions` | Only a SHA-256 **hash** of the token is stored. Default lifetime 8 h (`MEDIKIOSK_TOKEN_TTL_HOURS`); logout sets `revoked_at`; expired rows are purged on login. |
| Historical-access approvals and audit trail | `history_access_requests`, `audit_events` | |

Nothing security-relevant is kept only in memory.

## Status rules (enforced in `session_service.py`, not only in the API)

`created -> consented -> interview_started -> interview_in_progress -> history_completed -> waiting -> in_review -> reviewed`.
Completed/submitted sessions cannot be edited or reverted (API returns **409**); `reviewed` is terminal.
