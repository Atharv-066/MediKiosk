import logging
import os
import sqlite3
from pathlib import Path
from contextlib import contextmanager

logger = logging.getLogger("medikiosk.database")


# ---------------------------------------------------------
# MediKiosk SQLite Database
# ---------------------------------------------------------

BACKEND_DIR = Path(__file__).resolve().parents[1]

# Override with MEDIKIOSK_DB_PATH (absolute, or relative to the backend folder).
_configured_db = os.getenv("MEDIKIOSK_DB_PATH")
if _configured_db:
    _db_path = Path(_configured_db)
    DATABASE_PATH = _db_path if _db_path.is_absolute() else BACKEND_DIR / _db_path
else:
    DATABASE_PATH = BACKEND_DIR / "medikiosk.db"


def _connect(enforce_foreign_keys: bool = True) -> sqlite3.Connection:
    connection = sqlite3.connect(DATABASE_PATH, timeout=15)
    connection.row_factory = sqlite3.Row
    # SQLite ignores FOREIGN KEY clauses unless this is enabled on *every*
    # connection, so it is set here rather than once at start-up.
    connection.execute(
        f"PRAGMA foreign_keys = {'ON' if enforce_foreign_keys else 'OFF'}"
    )
    connection.execute("PRAGMA busy_timeout = 15000")
    return connection


@contextmanager
def get_db():
    """
    Open a SQLite database connection with foreign keys enforced.

    The connection is automatically committed on success
    and rolled back if an error occurs.
    """

    connection = _connect()

    try:
        yield connection
        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def find_foreign_key_violations() -> list[dict]:
    """Report rows whose foreign keys point at missing parents.

    Run this before relying on enforcement for an existing database. Existing
    orphaned rows are reported, never deleted automatically.
    """
    connection = _connect(enforce_foreign_keys=False)
    try:
        rows = connection.execute("PRAGMA foreign_key_check").fetchall()
        return [
            {"table": row[0], "rowid": row[1], "parent": row[2], "fk_index": row[3]}
            for row in rows
        ]
    finally:
        connection.close()


def initialize_database():
    """
    Create all MediKiosk database tables if they don't exist.
    """

    with get_db() as connection:

        cursor = connection.cursor()

        # -------------------------------------------------
        # Patients
        # -------------------------------------------------

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS patients (
                patient_id TEXT PRIMARY KEY,
                name TEXT,
                age INTEGER,
                sex TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        # -------------------------------------------------
        # Medical History
        # -------------------------------------------------

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS medical_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id TEXT NOT NULL,
                text TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                source TEXT NOT NULL,
                FOREIGN KEY (patient_id)
                    REFERENCES patients(patient_id)
            )
            """
        )

        # -------------------------------------------------
        # Surgery History
        # -------------------------------------------------

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS surgery_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id TEXT NOT NULL,
                text TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                source TEXT NOT NULL,
                FOREIGN KEY (patient_id)
                    REFERENCES patients(patient_id)
            )
            """
        )

        # -------------------------------------------------
        # Medications
        # -------------------------------------------------

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS medications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id TEXT NOT NULL,
                text TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                source TEXT NOT NULL,
                FOREIGN KEY (patient_id)
                    REFERENCES patients(patient_id)
            )
            """
        )

        # -------------------------------------------------
        # Allergies
        # -------------------------------------------------

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS allergies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id TEXT NOT NULL,
                text TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                source TEXT NOT NULL,
                FOREIGN KEY (patient_id)
                    REFERENCES patients(patient_id)
            )
            """
        )

        # -------------------------------------------------
        # Medical Documents
        # -------------------------------------------------

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS documents (
                document_id TEXT PRIMARY KEY,
                patient_id TEXT NOT NULL,
                file_name TEXT NOT NULL,
                stored_file TEXT NOT NULL,
                content_type TEXT,
                file_size INTEGER,
                document_type TEXT,
                uploaded_at TEXT NOT NULL,
                source TEXT,
                ocr_status TEXT,
                ocr_text TEXT,
                ocr_error TEXT,
                verified INTEGER NOT NULL DEFAULT 0,
                clinical_validation TEXT,
                doctor_review TEXT,
                ocr_updated_at TEXT,
                validation_updated_at TEXT,
                FOREIGN KEY (patient_id)
                    REFERENCES patients(patient_id)
            )
            """
        )

        # -------------------------------------------------
        # Patient Visits
        # -------------------------------------------------

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS visits (
                visit_id TEXT PRIMARY KEY,
                patient_id TEXT NOT NULL,
                date TEXT NOT NULL,
                chief_complaint TEXT,
                answers TEXT,
                red_flags TEXT,
                doctor_assessment TEXT,
                FOREIGN KEY (patient_id)
                    REFERENCES patients(patient_id)
            )
            """
        )

        # -------------------------------------------------
        # Backward-compatible document review fields
        # -------------------------------------------------
        document_columns = {
            row["name"]
            for row in cursor.execute("PRAGMA table_info(documents)").fetchall()
        }
        if "patient_review_text" not in document_columns:
            cursor.execute("ALTER TABLE documents ADD COLUMN patient_review_text TEXT")
        if "patient_confirmed" not in document_columns:
            cursor.execute("ALTER TABLE documents ADD COLUMN patient_confirmed INTEGER NOT NULL DEFAULT 0")
        if "patient_confirmed_at" not in document_columns:
            cursor.execute("ALTER TABLE documents ADD COLUMN patient_confirmed_at TEXT")

        # -------------------------------------------------
        # Completed history intakes, separate from OPD visits
        # -------------------------------------------------
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS history_intakes (
                intake_id TEXT PRIMARY KEY,
                patient_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                completed_at TEXT NOT NULL,
                patient_snapshot TEXT,
                chief_complaint TEXT,
                answers TEXT NOT NULL DEFAULT '{}',
                red_flags TEXT,
                status TEXT NOT NULL DEFAULT 'history_completed',
                selected_doctor_id TEXT,
                submitted_at TEXT,
                opd_status TEXT NOT NULL DEFAULT 'waiting',
                FOREIGN KEY (patient_id) REFERENCES patients(patient_id)
            )
            """
        )

        history_intake_columns = {
            row["name"]
            for row in cursor.execute("PRAGMA table_info(history_intakes)").fetchall()
        }
        if "opd_status" not in history_intake_columns:
            cursor.execute("ALTER TABLE history_intakes ADD COLUMN opd_status TEXT NOT NULL DEFAULT 'waiting'")

        # -------------------------------------------------
        # Patient-controlled historical access requests
        # -------------------------------------------------
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS history_access_requests (
                request_id TEXT PRIMARY KEY,
                patient_id TEXT NOT NULL,
                doctor_id TEXT NOT NULL,
                visit_id TEXT NOT NULL,
                scope TEXT NOT NULL DEFAULT 'patient_history_for_case',
                status TEXT NOT NULL DEFAULT 'pending',
                requested_at TEXT NOT NULL,
                decided_at TEXT,
                expires_at TEXT,
                FOREIGN KEY (patient_id) REFERENCES patients(patient_id)
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_events (
                event_id TEXT PRIMARY KEY,
                actor_role TEXT NOT NULL,
                actor_id TEXT NOT NULL,
                action TEXT NOT NULL,
                resource_type TEXT NOT NULL,
                resource_id TEXT,
                patient_id TEXT,
                occurred_at TEXT NOT NULL,
                details TEXT
            )
            """
        )

        # -------------------------------------------------
        # Doctors (authoritative list of OPD recipients)
        # -------------------------------------------------
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS doctors (
                doctor_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1
            )
            """
        )

        # -------------------------------------------------
        # Persistent patient sessions (replaces in-memory dict)
        # -------------------------------------------------
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                patient_id TEXT,
                doctor_id TEXT,
                status TEXT NOT NULL,
                data TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_sessions_doctor_status ON sessions (doctor_id, status)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_sessions_patient ON sessions (patient_id)"
        )

        # -------------------------------------------------
        # Persistent authentication sessions (token hashes only)
        # -------------------------------------------------
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS auth_sessions (
                token_hash TEXT PRIMARY KEY,
                role TEXT NOT NULL,
                subject TEXT NOT NULL,
                issued_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                revoked_at TEXT
            )
            """
        )

        # -------------------------------------------------
        # Four-portal extension (additive, safe to re-run)
        # -------------------------------------------------
        def _add_column(table: str, column: str, ddl: str) -> None:
            existing = {row["name"] for row in cursor.execute(f"PRAGMA table_info({table})").fetchall()}
            if column not in existing:
                cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

        # Account metadata. Deactivated accounts cannot sign in.
        _add_column("patients", "active", "INTEGER NOT NULL DEFAULT 1")
        _add_column("doctors", "created_at", "TEXT")
        _add_column("doctors", "specialty", "TEXT")

        # History entries are never silently overwritten: a correction marks the
        # old row superseded and inserts a new one (old value + timestamp kept).
        for table in ("medical_history", "surgery_history", "medications", "allergies"):
            _add_column(table, "superseded_at", "TEXT")
            _add_column(table, "superseded_by", "INTEGER")
            _add_column(table, "category", "TEXT")

        # Historical access: reason, requested categories, withdrawal.
        _add_column("history_access_requests", "reason", "TEXT")
        _add_column("history_access_requests", "categories", "TEXT")
        _add_column("history_access_requests", "withdrawn_at", "TEXT")

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS admins (
                admin_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            )
            """
        )

        # Structured OCR extraction is stored apart from the raw OCR text
        # (documents.ocr_text), the patient-corrected values and any doctor verification.
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS document_extractions (
                document_id TEXT PRIMARY KEY,
                patient_id TEXT NOT NULL,
                extraction TEXT NOT NULL,
                followups TEXT NOT NULL DEFAULT '[]',
                followup_answers TEXT NOT NULL DEFAULT '{}',
                patient_corrections TEXT NOT NULL DEFAULT '{}',
                extraction_method TEXT NOT NULL DEFAULT 'rules-v1',
                extracted_at TEXT NOT NULL,
                answers_updated_at TEXT,
                FOREIGN KEY (document_id) REFERENCES documents(document_id),
                FOREIGN KEY (patient_id) REFERENCES patients(patient_id)
            )
            """
        )

        # A distinct record for every submitted OPD consultation. The report is a
        # snapshot of exactly what the patient chose to share for this visit.
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS opd_visits (
                visit_id TEXT PRIMARY KEY,
                patient_id TEXT NOT NULL,
                doctor_id TEXT NOT NULL,
                submitted_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'waiting',
                report TEXT NOT NULL,
                shared_document_ids TEXT NOT NULL DEFAULT '[]',
                assessment TEXT,
                reviewed_at TEXT,
                FOREIGN KEY (patient_id) REFERENCES patients(patient_id),
                FOREIGN KEY (doctor_id) REFERENCES doctors(doctor_id)
            )
            """
        )
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_opd_visits_doctor ON opd_visits (doctor_id, status)")

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS risk_flags (
                flag_id TEXT PRIMARY KEY,
                patient_id TEXT NOT NULL,
                visit_id TEXT,
                document_id TEXT,
                rule_id TEXT NOT NULL,
                severity TEXT NOT NULL,
                title TEXT NOT NULL,
                trigger_text TEXT,
                source TEXT NOT NULL,
                explanation TEXT,
                recommended_action TEXT,
                language TEXT,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                superseded_at TEXT,
                reviewed_by TEXT,
                reviewed_at TEXT,
                review_note TEXT,
                FOREIGN KEY (patient_id) REFERENCES patients(patient_id)
            )
            """
        )
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_risk_flags_visit ON risk_flags (visit_id, status)")

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS admin_requests (
                request_id TEXT PRIMARY KEY,
                account_role TEXT NOT NULL,
                account_id TEXT NOT NULL,
                request_type TEXT NOT NULL,
                note TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL,
                handled_by TEXT,
                handled_at TEXT,
                handler_note TEXT
            )
            """
        )

        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_audit_events_action ON audit_events (action, occurred_at)"
        )

        # -------------------------------------------------
        # Longitudinal patient profile (separate from any OPD consultation).
        # A missing row means "Not provided"; a row means the patient answered.
        # -------------------------------------------------
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS patient_family_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id TEXT NOT NULL,
                condition_key TEXT NOT NULL,
                condition_name TEXT,
                status TEXT NOT NULL CHECK (status IN ('yes', 'no', 'unknown')),
                relatives TEXT NOT NULL DEFAULT '[]',
                notes TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (patient_id, condition_key),
                FOREIGN KEY (patient_id) REFERENCES patients(patient_id)
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS patient_personal_history (
                patient_id TEXT PRIMARY KEY,
                data TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (patient_id) REFERENCES patients(patient_id)
            )
            """
        )


        # Portable stored paths: always forward slashes.
        cursor.execute(
            "UPDATE documents SET stored_file = REPLACE(stored_file, '\\', '/') "
            "WHERE stored_file LIKE '%\\%'"
        )

        from app.services.doctor_registry import seed_doctors
        from app.services.admin_registry import seed_admins

        seed_doctors(connection)
        seed_admins(connection)

    violations = find_foreign_key_violations()
    if violations:
        logger.warning(
            "Database contains %d orphaned foreign-key reference(s). Foreign keys are "
            "enforced for new writes; run scripts/check_db_integrity.py to review them: %s",
            len(violations),
            violations[:10],
        )
