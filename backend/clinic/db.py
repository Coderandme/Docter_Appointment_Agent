"""SQLite connection + schema.

Three tables:
    doctors       - who can be booked
    slots         - every bookable time for a doctor
    appointments  - a booking of one slot by one phone number

A slot is "free" when it has no appointment with status 'booked'. We do NOT keep
an is_booked flag on the slot, so there is only one source of truth.
"""

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "clinic.db"
_db_path = Path(os.getenv("CLINIC_DB_PATH", DEFAULT_DB_PATH))

SCHEMA = """
CREATE TABLE IF NOT EXISTS doctors (
    id        TEXT PRIMARY KEY,          -- e.g. 'dr-mehta'
    name      TEXT NOT NULL,
    specialty TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS slots (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    doctor_id  TEXT NOT NULL REFERENCES doctors(id),
    start_time TEXT NOT NULL,            -- local time, 'YYYY-MM-DDTHH:MM'
    end_time   TEXT NOT NULL,            -- start_time + the doctor's consultation length
    UNIQUE (doctor_id, start_time),
    CHECK (end_time > start_time)
);

CREATE TABLE IF NOT EXISTS appointments (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    slot_id      INTEGER NOT NULL REFERENCES slots(id),
    phone        TEXT NOT NULL,          -- digits only, e.g. '9876543210'
    patient_name TEXT,
    status       TEXT NOT NULL DEFAULT 'booked'
                 CHECK (status IN ('booked', 'cancelled')),
    created_at   TEXT NOT NULL,
    cancelled_at TEXT
);

-- At most ONE active booking per slot, enforced by the database itself,
-- so two simultaneous bookings of the same slot can never both succeed.
CREATE UNIQUE INDEX IF NOT EXISTS one_active_booking_per_slot
    ON appointments(slot_id) WHERE status = 'booked';

CREATE INDEX IF NOT EXISTS idx_appointments_phone ON appointments(phone);
"""


def configure(path) -> None:
    """Point the data layer at a different database file (used by tests)."""
    global _db_path
    _db_path = Path(path)


@contextmanager
def connect():
    """Open a connection, commit on success, roll back on error, always close."""
    _db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(_db_path)
    conn.row_factory = sqlite3.Row  # rows behave like dicts: row["name"]
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
