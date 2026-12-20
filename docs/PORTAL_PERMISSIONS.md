# Portal permissions and boundaries

All checks are enforced **in the backend**. The React route guards are convenience only.
Roles come from the bearer token (`patient`, `doctor`, `admin`) and are checked with `require_role` / ownership helpers.

| Capability | Patient | Doctor | Admin |
|---|:--:|:--:|:--:|
| Read/edit own longitudinal history, upload/confirm own documents | own only | no | no |
| View original uploaded file | own only | no | no |
| Read/edit own saved family + personal history (`/profile`) | own only | no | no |
| Start Instant OPD, answer consultation questions, submit a consultation | own only | no | no |
| See assigned OPD snapshot (current consultation) | - | assigned cases only | no |
| Mark flags reviewed, write assessment, change case status | no | assigned cases only | no |
| Verify a document | no | only documents shared with that case, or approved `documents` access | no |
| Request historical records (reason + categories) | no | for an assigned case | no |
| Approve / decline / withdraw historical access | own only | no | no |
| Read historical categories (now incl. `family_history`, `personal_history`) | own record | only approved categories, until expiry/withdrawal | **never** |
| Dashboard counts, account metadata, audit events | no | no | yes |
| Register doctors, activate/deactivate accounts, handle requests | no | no | yes |
| File an account request | yes | yes | no |

## Boundaries worth knowing

* **Doctor isolation.** A case that belongs to another doctor, or does not exist, returns the same 403.
  Changing the patient ID in a URL cannot widen access: the history summary is keyed by the doctor's own approved request
  for that exact patient + visit.
* **Time-limited access.** Default 30 minutes (`MEDIKIOSK_ACCESS_WINDOW_MINUTES`). Expiry is checked on every read.
  Withdrawal sets status `withdrawn`; the next read is refused.
* **What a doctor receives at submission** is chosen by the patient: categories (default medications + allergies; family and personal history are available but unticked by default; unanswered profile questions arrive as "Not provided") and
  documents (only OCR-complete, patient-confirmed ones). Past medical history and surgeries are off by default.
* **Admin privacy boundary.** `admin_service` has no function that reads clinical records. Statistics are counts; account
  lists show IDs, status, creation time and counts; audit `details` pass a whitelist and risk-flag events show no rule
  name. Tests assert that distinctive clinical strings never appear in any admin response.
* **Exceptional clinical access by an administrator is not implemented.** It would need its own authorised, audited
  process; none exists in this prototype.
* **Deactivated accounts** cannot sign in and their live tokens stop working immediately.
* Demo sign-in is **not identity verification** (see `SECURITY_REVIEW.md`).
