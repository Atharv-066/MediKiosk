"""Report orphaned foreign-key references in an existing MediKiosk database.

Run this BEFORE relying on foreign-key enforcement for a database that was
created earlier (SQLite did not enforce the declared foreign keys before).
Nothing is modified or deleted; the script only reports.

    python scripts/check_db_integrity.py [path/to/medikiosk.db]
"""

import sqlite3
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]


def main() -> int:
    db_path = Path(sys.argv[1]) if len(sys.argv) > 1 else BACKEND_DIR / "medikiosk.db"
    if not db_path.exists():
        print(f"No database at {db_path}; nothing to check.")
        return 0
    connection = sqlite3.connect(db_path)
    try:
        violations = connection.execute("PRAGMA foreign_key_check").fetchall()
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        connection.close()
    print(f"integrity_check: {integrity}")
    if not violations:
        print("No orphaned foreign-key references found. Safe to enforce foreign keys.")
        return 0
    print(f"{len(violations)} orphaned reference(s) found:")
    for table, rowid, parent, _index in violations:
        print(f"  - table '{table}' rowid {rowid} references missing row in '{parent}'")
    print("Review and repair these rows (for example by creating the missing patient) "
          "before enabling enforcement on this database.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
