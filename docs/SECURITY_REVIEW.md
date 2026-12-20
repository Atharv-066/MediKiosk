# Security and error-handling review

Reviewed by reading the code; no penetration test was performed.

| Area | Finding / control |
|---|---|
| Authentication | Demo only: patient IDs are not verified; doctor IDs must exist in the `doctors` table but there is no password check. Tokens are random, stored hashed, expire, and can be revoked. **Not suitable for real patients.** |
| Previously open endpoints | `/translation/translate`, `/interview/next-question`, `/clinical/validate` now require a valid token (401 otherwise). |
| Authorisation | Patient endpoints require `subject == patient_id`; doctor case endpoints require the case to be assigned to that doctor; historical data requires an approved, unexpired, case-scoped approval. Audit events are readable only by the owning patient. |
| Doctor IDs | Validated against the active-doctor registry at login and at OPD submission. |
| Uploads | Real type detected from content (PDF/PNG/JPEG), decoded/validated, 10 MB limit enforced while streaming, pixel-count cap, server-generated file names. Files are stored unencrypted on local disk. |
| Error handling | Upload/OCR failures return generic messages; details only in the server log; a global handler returns `Internal server error.` for unexpected errors. |
| Database | Foreign keys enforced on every connection; parameterised SQL throughout; UTC timestamps parsed as aware datetimes. |
| Clinical validation | `/clinical/validate` returns the list of checks it ran (`checks_performed`) and says it checks data consistency only; it no longer echoes the submitted history. |
| Red flags | Presented as decision support (`disclaimer` field); see `RED_FLAG_RULES.md`. |
| Not addressed | Rate limiting, account lockout, encryption at rest, TLS termination, secrets management, antivirus scanning of uploads, data retention/deletion, CSRF (not needed while bearer headers are used), formal consent text, regulatory review. |

## Four-portal update

Reviewed by reading the code and by executed tests; no penetration test was performed.

| Area | Finding / control |
|---|---|
| Roles | `admin` is a third demo role with its own registry (`admins` table). Every admin route calls `require_role(identity, "admin")`; patient and doctor tokens receive 403 (tested for each route). |
| Demo credentials | Admin sign-in always needs a PIN (default `admin-demo`, override `MEDIKIOSK_ADMIN_DEMO_PIN`). Doctor/patient PINs are optional env settings. **These are demonstration credentials, not identity verification.** Change the default before any shared demo. |
| Failed logins | Wrong PIN, unknown/inactive account are refused and written to the audit log (`login_failed`, with a reason code, never the PIN). No lockout or rate limiting. |
| Deactivation | Inactive accounts cannot sign in; `get_current_identity` re-checks the account on every request and deactivation revokes live tokens. |
| Doctor isolation | Case routes return the same 403 for "not yours" and "does not exist". |
| Historical access | Backend-enforced: approved + unexpired + not withdrawn + same patient/doctor/visit; only approved categories are returned. |
| Atomic submission | OPD submission is one transaction (tested with an injected failure: nothing persists). Explicit `confirmed: true` is required. |
| Admin data minimisation | No admin function reads clinical records; audit details are whitelisted; tests search all admin responses for distinctive clinical strings. |
| Original file access | Owner-only endpoint; the resolved path must stay inside the upload directory; `Content-Disposition: inline` with `nosniff`; stored paths are never returned. |
| Input validation | Pydantic length limits on all new bodies; category and document IDs validated against the patient's own record. |
| Audit | New events: logins, uploads, OCR outcomes, follow-up answers, history completion, OPD submission, access requested/approved/declined/withdrawn, risk-flag created/superseded/reviewed, admin actions. Audit rows are append-only in code, but the SQLite file itself is not tamper-proof. |
| Not addressed | Real authentication/ABHA/ABDM, tokens in `localStorage`, rate limiting, lockout, encryption at rest, TLS, antivirus scanning, retention/deletion, CSRF hardening for a cookie migration, clinical/regulatory review, exceptional administrator access process. |

## Profile update (family and personal history)

| Area | Control |
|---|---|
| Ownership | `GET/PUT /patients/{id}/profile...` use `require_patient_owner`; another patient, a doctor and an admin all get 403 (tested). |
| Validation | Enforced in the service (not only in the form): allowed conditions, statuses, relatives, habit values, ages 0-120, 500-character limits; relatives only with "Yes"; habit details only for former/current. Invalid requests change nothing (tested). |
| Disclosure | The profile reaches a doctor only if the patient ticks the category at submission (snapshot) or approves a category-scoped access request; withdrawal/expiry apply as before. Admin responses contain no profile data (the admin privacy test still passes). |
| Audit | `profile_family_history_updated` / `profile_personal_history_updated` record the section only (no values); identical re-saves are not logged. |
| Atomicity | A failed consultation submission leaves the profile untouched (tested with an injected failure). |
