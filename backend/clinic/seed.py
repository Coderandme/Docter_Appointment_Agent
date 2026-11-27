"""Mock doctors and their weekly schedule.

Slots are generated relative to today, so there are always upcoming slots to
book no matter when you run the project.
"""

from datetime import date, datetime, timedelta

from . import db

DOCTORS = [
    ("dr-sharma", "Dr. Ananya Sharma", "General Physician"),
    ("dr-mehta", "Dr. Rohan Mehta", "Cardiologist"),
    ("dr-iyer", "Dr. Kavya Iyer", "Dermatologist"),
    ("dr-khan", "Dr. Imran Khan", "Orthopedic Surgeon"),
    ("dr-rao", "Dr. Priya Rao", "Pediatrician"),
]

# Daily consultation times for each doctor.
SCHEDULE = {
    "dr-sharma": ["09:00", "09:30", "10:00", "10:30", "11:00", "16:00", "16:30"],
    "dr-mehta": ["10:00", "11:00", "12:00", "15:00", "16:00"],
    "dr-iyer": ["11:00", "11:30", "12:00", "17:00", "17:30"],
    "dr-khan": ["09:30", "10:30", "14:00", "15:00"],
    "dr-rao": ["09:00", "10:00", "11:00", "12:00", "17:00"],
}

# Consultation length in minutes. A slot runs from its start time for this long,
# so consecutive slots must be at least this far apart (checked by a test).
SLOT_MINUTES = {
    "dr-sharma": 30,
    "dr-mehta": 45,
    "dr-iyer": 30,
    "dr-khan": 60,
    "dr-rao": 30,
}

# Weekdays a doctor doesn't work (Monday=0 ... Sunday=6). Clinic is closed on Sunday.
DAYS_OFF = {
    "dr-khan": {2},  # Wednesday
    "dr-iyer": {5},  # Saturday
}

SUNDAY = 6
CLOSED_DAYS = {SUNDAY}

# Callers can book from today up to this many days ahead (a rolling window).
BOOKING_WINDOW_DAYS = 14


def works_on(doctor_id: str, day: date) -> bool:
    return day.weekday() not in CLOSED_DAYS | DAYS_OFF.get(doctor_id, set())


def seed(reset: bool = False, start: date | None = None) -> bool:
    """Create tables, add the doctors (first run only) and top up the schedule.

    reset=True wipes everything first. Returns True if the doctors were (re)created.
    """
    db.init_db()
    created = False
    with db.connect() as conn:
        if reset:
            for table in ("appointments", "slots", "doctors", "sqlite_sequence"):
                conn.execute(f"DELETE FROM {table}")
        if conn.execute("SELECT COUNT(*) FROM doctors").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO doctors (id, name, specialty) VALUES (?, ?, ?)", DOCTORS
            )
            created = True
    ensure_schedule(start)
    return created


def ensure_schedule(start: date | None = None, days: int = BOOKING_WINDOW_DAYS) -> int:
    """Make sure slots exist for every working day from `start` (default today)
    through `days` days ahead. Runs on every server start and call, so the
    calendar keeps rolling forward. Slots that already exist (and their
    bookings) are left untouched thanks to UNIQUE(doctor_id, start_time).
    Returns how many new slots were added.
    """
    start = start or date.today()
    slots = [
        (doctor_id, *_slot_times(day, time, SLOT_MINUTES[doctor_id]))
        for offset in range(days + 1)
        for day in [start + timedelta(days=offset)]
        for doctor_id, times in SCHEDULE.items()
        if works_on(doctor_id, day)
        for time in times
    ]
    with db.connect() as conn:
        before = conn.total_changes
        conn.executemany(
            "INSERT OR IGNORE INTO slots (doctor_id, start_time, end_time) VALUES (?, ?, ?)", slots
        )
        return conn.total_changes - before


def _slot_times(day: date, time: str, minutes: int) -> tuple[str, str]:
    """('2026-11-27', '10:00', 45) -> ('2026-11-27T10:00', '2026-11-27T10:45')"""
    start = datetime.fromisoformat(f"{day.isoformat()}T{time}")
    end = start + timedelta(minutes=minutes)
    return start.strftime("%Y-%m-%dT%H:%M"), end.strftime("%Y-%m-%dT%H:%M")
