"""Clinic business logic: availability, booking, cancelling.

Every public function returns a plain dict:
    {"ok": True, ...data}             on success
    {"ok": False, "error": "..."}     on failure

The voice agent hands these dicts straight back to the LLM as tool results, and
the API returns them as JSON. That's why error messages are written as short
instructions the LLM can act on ("Ask the caller to repeat it.").
"""

import sqlite3
from datetime import date, datetime, timedelta

from . import db
from .phone import normalize_phone, phone_display, phone_for_speech
from .seed import BOOKING_WINDOW_DAYS, CLOSED_DAYS, works_on

DEFAULT_SLOT_LIMIT = 8  # keep spoken lists short


# ---------------------------------------------------------------- helpers

def _now() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M")


def _timestamp() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _error(message: str, **extra) -> dict:
    return {"ok": False, "error": message, **extra}


def slot_label(start_time: str) -> str:
    """'2026-11-27T15:00' -> 'Friday 27 November at 3 PM'; '...T09:30' -> '... at 9:30 AM'.
    Written the way it should be said ("3 PM", not "3:00 PM")."""
    dt = datetime.fromisoformat(start_time)
    hour = dt.hour % 12 or 12
    clock = f"{hour}" if dt.minute == 0 else f"{hour}:{dt:%M}"
    return f"{dt:%A} {dt.day} {dt:%B} at {clock} {dt:%p}"


def _slot_dict(row) -> dict:
    start = datetime.fromisoformat(row["start_time"])
    end = datetime.fromisoformat(row["end_time"])
    return {
        "slot_id": row["slot_id"],
        "doctor_id": row["doctor_id"],
        "doctor_name": row["doctor_name"],
        "specialty": row["specialty"],
        "start_time": row["start_time"],
        "end_time": row["end_time"],
        "duration_minutes": int((end - start).total_seconds() // 60),
        "label": slot_label(row["start_time"]),
    }


_SLOT_SELECT = """
    SELECT s.id AS slot_id, s.start_time, s.end_time,
           d.id AS doctor_id, d.name AS doctor_name, d.specialty
    FROM slots s JOIN doctors d ON d.id = s.doctor_id
"""

_APPOINTMENT_SELECT = """
    SELECT a.id AS appointment_id, a.status, a.phone, a.patient_name,
           a.created_at, a.cancelled_at,
           s.id AS slot_id, s.start_time, s.end_time,
           d.id AS doctor_id, d.name AS doctor_name, d.specialty
    FROM appointments a
    JOIN slots s   ON s.id = a.slot_id
    JOIN doctors d ON d.id = s.doctor_id
"""


def _appointment_dict(row) -> dict:
    return {
        "appointment_id": row["appointment_id"],
        "status": row["status"],
        **_slot_dict(row),
        "phone": row["phone"],
        "phone_display": phone_display(row["phone"]),
        "patient_name": row["patient_name"],
        "created_at": row["created_at"],
        "cancelled_at": row["cancelled_at"],
    }


# ---------------------------------------------------------------- doctors

def list_doctors() -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id, name, specialty FROM doctors ORDER BY name"
        ).fetchall()
    return [dict(r) for r in rows]


def find_doctors(query: str) -> list[dict]:
    """Match a spoken doctor reference against our doctors.

    Accepts an id ('dr-mehta'), a name ('Dr. Mehta', 'Rohan Mehta') or a
    specialty ('cardiologist', 'cardiology'). Lay terms such as 'skin doctor'
    are mapped to a specialty by the LLM, using the doctor list in its prompt.
    """
    query = (query or "").strip().lower()
    words = [w for w in query.replace(".", " ").split() if w not in {"dr", "doctor"}]
    if not words:
        return []

    matches = []
    for d in list_doctors():
        name_words = d["name"].lower().replace(".", " ").split()
        specialty_words = d["specialty"].lower().split()
        by_id = query == d["id"]
        by_name = all(w in name_words for w in words)
        # compare 5-letter stems so 'cardiology' matches 'Cardiologist'
        by_specialty = any(
            len(w) >= 4 and w[:5] == s[:5] for w in words for s in specialty_words
        )
        if by_id or by_name or by_specialty:
            matches.append(d)
    return matches


# ---------------------------------------------------------------- availability

def booking_window() -> tuple[date, date]:
    """Callers can book from today up to BOOKING_WINDOW_DAYS ahead (inclusive)."""
    today = date.today()
    return today, today + timedelta(days=BOOKING_WINDOW_DAYS)


def _day_name(day: date) -> str:
    return f"{day:%A} {day.day} {day:%B}"


def _free_slots(doctor_ids: list[str], on: date | None = None,
                after: date | None = None, limit: int | None = None) -> list[dict]:
    """Free, upcoming slots inside the booking window.
    on=day: only that day. after=day: only days after it."""
    window_end = (booking_window()[1] + timedelta(days=1)).isoformat()
    sql = _SLOT_SELECT + """
        WHERE s.start_time > ? AND s.start_time < ?
          AND NOT EXISTS (SELECT 1 FROM appointments a
                          WHERE a.slot_id = s.id AND a.status = 'booked')
    """
    params: list = [_now(), window_end]
    if doctor_ids:
        sql += f" AND d.id IN ({','.join('?' * len(doctor_ids))})"
        params += doctor_ids
    if on:
        sql += " AND substr(s.start_time, 1, 10) = ?"
        params.append(on.isoformat())
    if after:
        sql += " AND s.start_time >= ?"
        params.append((after + timedelta(days=1)).isoformat())
    sql += " ORDER BY s.start_time, d.name"
    if limit:
        sql += f" LIMIT {int(limit)}"
    with db.connect() as conn:
        return [_slot_dict(r) for r in conn.execute(sql, params).fetchall()]


def check_doctor_availability(
    doctor: str | None = None,
    date: str | None = None,
    limit: int | None = DEFAULT_SLOT_LIMIT,
) -> dict:
    """Free upcoming slots, optionally filtered by doctor and/or date (YYYY-MM-DD).

    When nothing is free, the result says why (day off, fully booked, closed,
    outside the booking window) and suggests the next available slots, so the
    agent can give the caller a useful answer.
    """
    doctors = []
    if doctor:
        doctors = find_doctors(doctor)
        if not doctors:
            roster = ", ".join(f"{d['name']} ({d['specialty']})" for d in list_doctors())
            return _error(f"No doctor matches '{doctor}'. Our doctors are: {roster}.")
    doctor_ids = [d["id"] for d in doctors]
    who = " or ".join(d["name"] for d in doctors)

    day = None
    if date:
        try:
            day = datetime.strptime(date.strip(), "%Y-%m-%d").date()
        except ValueError:
            return _error(f"Date '{date}' is not in YYYY-MM-DD format.")
        first, last = booking_window()
        if day < first:
            return _error(f"{_day_name(day)} has already passed. Ask the caller for an upcoming day.")
        if day > last:
            return _error(
                f"{_day_name(day)} is too far ahead: we only take bookings up to two weeks ahead, "
                f"until {_day_name(last)}. Tell the caller this, then offer a day before then "
                "or suggest they call back closer to the date."
            )
        if day.weekday() in CLOSED_DAYS:
            return _error(
                "The clinic is closed on Sundays. Tell the caller and offer the next available slots.",
                next_available=_free_slots(doctor_ids, after=day, limit=3),
            )

    slots = _free_slots(doctor_ids, on=day)
    result = {
        "ok": True,
        "doctors": doctors,
        "date": day.isoformat() if day else None,
        "total_available": len(slots),
        "slots": slots if limit is None else slots[:limit],
    }

    if not slots:
        if day and doctors and not any(works_on(d["id"], day) for d in doctors):
            reason = f"{who} does not see patients on {day:%A}s."
        elif day and day == booking_window()[0]:
            reason = f"{who} has no free slots left today." if doctors else "No doctor has free slots left today."
        elif day:
            reason = f"{who} is fully booked on {_day_name(day)}." if doctors else f"Every doctor is fully booked on {_day_name(day)}."
        else:
            reason = f"{who} has no free slots in the next two weeks." if doctors else "No doctor has free slots in the next two weeks."
        result["message"] = reason + " Tell the caller, then offer the next available slots if there are any."
        result["next_available"] = _free_slots(doctor_ids, after=day, limit=3) if day else []
    elif limit is not None and len(slots) > limit:
        result["message"] = (
            f"Showing the earliest {limit} of {len(slots)} free slots. "
            "Ask the caller for a preferred day or time to narrow it down."
        )
    return result


def doctor_schedule() -> list[dict]:
    """Every doctor with ALL their slots from the start of today to the end of the
    booking window (for the dashboard). Each slot is marked:
        booked     - someone has it
        past       - its time has already gone (today only)
        available  - free and still upcoming (= not booked and not past)
    Keeping today's past slots lets the dashboard tell "day is over" apart from
    "not working today".
    """
    sql = """
        SELECT s.id AS slot_id, s.start_time, s.end_time,
               d.id AS doctor_id, d.name AS doctor_name, d.specialty,
               EXISTS (SELECT 1 FROM appointments a
                       WHERE a.slot_id = s.id AND a.status = 'booked') AS booked
        FROM slots s JOIN doctors d ON d.id = s.doctor_id
        WHERE s.start_time >= ? AND s.start_time < ?
        ORDER BY s.start_time
    """
    first_day, last_day = booking_window()
    window_end = (last_day + timedelta(days=1)).isoformat()
    now = _now()
    with db.connect() as conn:
        rows = conn.execute(sql, (first_day.isoformat(), window_end)).fetchall()

    doctors = {d["id"]: {**d, "available_count": 0, "slots": []} for d in list_doctors()}
    for row in rows:
        doctor = doctors[row["doctor_id"]]
        booked, past = bool(row["booked"]), row["start_time"] <= now
        available = not booked and not past
        doctor["slots"].append({**_slot_dict(row), "booked": booked, "past": past, "available": available})
        doctor["available_count"] += available
    return list(doctors.values())


# ---------------------------------------------------------------- appointments

PRIVATE_FIELDS = ("phone", "phone_display", "patient_name")


def to_public(appointment: dict) -> dict:
    """An appointment without the caller's personal details.

    The dashboard only needs to know a slot is taken, not who took it.
    The phone number stays in the database (and is used by the voice agent).
    """
    return {k: v for k, v in appointment.items() if k not in PRIVATE_FIELDS}


def get_appointment(appointment_id: int) -> dict | None:
    with db.connect() as conn:
        row = conn.execute(
            _APPOINTMENT_SELECT + " WHERE a.id = ?", (appointment_id,)
        ).fetchone()
    return _appointment_dict(row) if row else None


def list_appointments() -> list[dict]:
    """All appointments, newest first (for the dashboard)."""
    with db.connect() as conn:
        rows = conn.execute(
            _APPOINTMENT_SELECT + " ORDER BY a.created_at DESC, a.id DESC"
        ).fetchall()
    return [_appointment_dict(r) for r in rows]


def book_appointment(
    slot_id: int,
    phone: str,
    patient_name: str | None = None,
    confirmed: bool = False,
) -> dict:
    """Book a slot for the caller's phone number.

    `confirmed` must be True: the agent has to read the number back and get a
    yes before booking. This rule is enforced here in code, not only in the prompt.
    """
    digits = normalize_phone(phone)
    if digits is None:
        return _error("That phone number is not valid: it must have 10 digits. Ask the caller to repeat it.")
    try:
        slot_id = int(slot_id)
    except (TypeError, ValueError):
        return _error(f"'{slot_id}' is not a valid slot id. Check availability again.")
    patient_name = (patient_name or "").strip() or None

    with db.connect() as conn:
        slot = conn.execute(_SLOT_SELECT + " WHERE s.id = ?", (slot_id,)).fetchone()
        if slot is None:
            return _error(f"Slot {slot_id} does not exist. Check availability again.")
        if slot["start_time"] <= _now():
            return _error("That slot is in the past. Offer the caller an upcoming slot.")
        taken = conn.execute(
            "SELECT 1 FROM appointments WHERE slot_id = ? AND status = 'booked'", (slot_id,)
        ).fetchone()
        if taken:
            return _error("That slot is already booked. Offer the caller another slot.")

        # One caller can't be in two places at once: refuse any booking that overlaps
        # another of their upcoming appointments (with any doctor). Two time ranges
        # overlap when each one starts before the other ends.
        clash = conn.execute(
            _APPOINTMENT_SELECT
            + " WHERE a.phone = ? AND a.status = 'booked' AND s.start_time < ? AND ? < s.end_time",
            (digits, slot["end_time"], slot["start_time"]),
        ).fetchone()
        if clash:
            other = _appointment_dict(clash)
            return _error(
                f"This caller already has an appointment with {other['doctor_name']} on "
                f"{other['label']} that overlaps this time. Tell the caller, then offer a different "
                "time, or offer to cancel the other appointment first.",
                conflicting_appointment=other,
            )

        if not confirmed:
            return _error(
                "Not booked yet. Read the phone number back to the caller, get a clear yes, "
                "then call again with confirmed=true.",
                needs_confirmation=True,
                phone_to_confirm=phone_for_speech(digits),
                slot=_slot_dict(slot),
            )

        try:
            cur = conn.execute(
                "INSERT INTO appointments (slot_id, phone, patient_name, created_at) "
                "VALUES (?, ?, ?, ?)",
                (slot_id, digits, patient_name, _timestamp()),
            )
        except sqlite3.IntegrityError:  # someone booked it a moment ago
            return _error("That slot was just booked by someone else. Offer the caller another slot.")
        appointment_id = cur.lastrowid

    return {"ok": True, "appointment": get_appointment(appointment_id)}


def cancel_appointment(
    phone: str,
    confirmed: bool = False,
    appointment_id: int | None = None,
) -> dict:
    """Cancel the caller's upcoming appointment, found by phone number.

    If the number has several upcoming appointments, `appointment_id` picks one.
    Like booking, `confirmed` must be True before anything is changed.
    """
    digits = normalize_phone(phone)
    if digits is None:
        return _error("That phone number is not valid: it must have 10 digits. Ask the caller to repeat it.")

    with db.connect() as conn:
        rows = conn.execute(
            _APPOINTMENT_SELECT
            + " WHERE a.phone = ? AND a.status = 'booked' AND s.start_time > ?"
            + " ORDER BY s.start_time",
            (digits, _now()),
        ).fetchall()
        upcoming = [_appointment_dict(r) for r in rows]

        if not upcoming:
            return _error(
                f"No upcoming appointment found for {phone_for_speech(digits)}. "
                "Ask the caller to check the number."
            )

        if appointment_id is not None:
            target = next(
                (a for a in upcoming if str(a["appointment_id"]) == str(appointment_id)), None
            )
            if target is None:
                return _error(
                    "That appointment does not belong to this phone number.",
                    appointments=upcoming,
                )
        elif len(upcoming) == 1:
            target = upcoming[0]
        else:
            return _error(
                "This number has several upcoming appointments. Ask the caller which one "
                "to cancel, then call again with its appointment_id.",
                appointments=upcoming,
            )

        if not confirmed:
            return _error(
                "Not cancelled yet. Read the phone number and appointment back to the caller, "
                "get a clear yes, then call again with confirmed=true.",
                needs_confirmation=True,
                phone_to_confirm=phone_for_speech(digits),
                appointment=target,
            )

        conn.execute(
            "UPDATE appointments SET status = 'cancelled', cancelled_at = ? WHERE id = ?",
            (_timestamp(), target["appointment_id"]),
        )

    return {"ok": True, "appointment": get_appointment(target["appointment_id"])}
