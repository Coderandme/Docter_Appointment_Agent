from datetime import date, timedelta

import pytest

from clinic import db, seed, service
from clinic.phone import normalize_phone, phone_for_speech

PHONE = "98765 43210"


@pytest.fixture(autouse=True)
def fresh_db(tmp_path):
    """Every test gets its own empty database, seeded from tomorrow (all slots in the future)."""
    db.configure(tmp_path / "test.db")
    seed.seed(start=date.today() + timedelta(days=1))


def first_free_slot(doctor="mehta") -> dict:
    return service.check_doctor_availability(doctor)["slots"][0]


# ---------------------------------------------------------------- phone

@pytest.mark.parametrize("raw", ["9876543210", "98765 43210", "+91 98765-43210", "098765 43210"])
def test_phone_formats_normalize_to_same_number(raw):
    assert normalize_phone(raw) == "9876543210"


@pytest.mark.parametrize("raw", ["", None, "12345", "98765432101234"])
def test_invalid_phone(raw):
    assert normalize_phone(raw) is None


def test_phone_for_speech():
    assert phone_for_speech("9876543210") == "9 8 7 6 5, 4 3 2 1 0"


# ---------------------------------------------------------------- doctors / availability

@pytest.mark.parametrize("query", ["mehta", "Dr. Mehta", "doctor rohan mehta", "dr-mehta", "cardiology", "Cardiologist"])
def test_find_doctor_by_name_id_or_specialty(query):
    assert [d["id"] for d in service.find_doctors(query)] == ["dr-mehta"]


def test_unknown_doctor_returns_roster():
    result = service.check_doctor_availability("Dr. Strange")
    assert result["ok"] is False
    assert "Dr. Rohan Mehta" in result["error"]


def test_availability_filtered_by_doctor_and_limited():
    result = service.check_doctor_availability("mehta")
    assert result["ok"] is True
    assert len(result["slots"]) == service.DEFAULT_SLOT_LIMIT
    assert result["total_available"] > service.DEFAULT_SLOT_LIMIT
    assert all(s["doctor_id"] == "dr-mehta" for s in result["slots"])
    assert "message" in result


def test_availability_filtered_by_date():
    day = first_free_slot()["start_time"][:10]
    result = service.check_doctor_availability(date=day, limit=None)
    assert result["slots"]
    assert all(s["start_time"].startswith(day) for s in result["slots"])


def test_bad_date_format():
    assert service.check_doctor_availability(date="next friday")["ok"] is False


def test_slots_have_end_time_matching_doctor_duration():
    for doctor_id, minutes in seed.SLOT_MINUTES.items():
        slots = service.check_doctor_availability(doctor_id, limit=None)["slots"]
        assert slots
        assert all(s["duration_minutes"] == minutes for s in slots)


def test_no_doctor_has_overlapping_slots():
    with db.connect() as conn:
        overlaps = conn.execute(
            """SELECT a.id, b.id FROM slots a JOIN slots b
               ON a.doctor_id = b.doctor_id AND a.id < b.id
               AND a.start_time < b.end_time AND b.start_time < a.end_time"""
        ).fetchall()
    assert overlaps == []


def test_slot_label_is_speakable():
    assert service.slot_label("2026-11-27T15:00") == "Friday 27 November at 3 PM"
    assert service.slot_label("2026-11-27T09:30") == "Friday 27 November at 9:30 AM"


# ---------------------------------------------------------------- booking window & reasons

def next_weekday(weekday: int) -> date:
    """The first date after today with this weekday (Monday=0 ... Sunday=6)."""
    d = date.today() + timedelta(days=1)
    while d.weekday() != weekday:
        d += timedelta(days=1)
    return d


def test_schedule_rolls_forward_and_keeps_bookings():
    slot = first_free_slot()
    service.book_appointment(slot["slot_id"], PHONE, confirmed=True)
    seed.ensure_schedule()                 # top up (adds today's slots unless it's Sunday)
    assert seed.ensure_schedule() == 0     # running again adds nothing
    assert service.list_appointments()[0]["status"] == "booked"
    last_day = service.booking_window()[1]
    days = {s["start_time"][:10] for d in service.doctor_schedule() for s in d["slots"]}
    assert max(days) <= last_day.isoformat()


def test_date_beyond_two_weeks_is_refused_with_reason():
    far = (date.today() + timedelta(days=service.BOOKING_WINDOW_DAYS + 5)).isoformat()
    result = service.check_doctor_availability("mehta", far)
    assert result["ok"] is False
    assert "two weeks" in result["error"]


def test_past_date_is_refused():
    result = service.check_doctor_availability(date=(date.today() - timedelta(days=1)).isoformat())
    assert result["ok"] is False
    assert "passed" in result["error"]


def test_sunday_is_closed_and_suggests_next_slots():
    result = service.check_doctor_availability("mehta", next_weekday(6).isoformat())
    assert result["ok"] is False
    assert "closed on Sundays" in result["error"]
    assert result["next_available"]


def test_doctor_day_off_explained_with_alternatives():
    wednesday = next_weekday(2)  # Dr. Khan doesn't work Wednesdays
    result = service.check_doctor_availability("khan", wednesday.isoformat())
    assert result["ok"] is True and result["slots"] == []
    assert "does not see patients on Wednesdays" in result["message"]
    assert result["next_available"]
    assert all(s["doctor_id"] == "dr-khan" and s["start_time"][:10] > wednesday.isoformat()
               for s in result["next_available"])


def test_fully_booked_day_explained_with_alternatives():
    day = first_free_slot()["start_time"][:10]
    for s in service.check_doctor_availability("mehta", day, limit=None)["slots"]:
        service.book_appointment(s["slot_id"], PHONE, confirmed=True)
    result = service.check_doctor_availability("mehta", day)
    assert result["slots"] == []
    assert "fully booked" in result["message"]
    assert result["next_available"][0]["start_time"][:10] > day


# ---------------------------------------------------------------- booking

def test_booking_requires_confirmation():
    slot = first_free_slot()
    result = service.book_appointment(slot["slot_id"], PHONE)
    assert result["ok"] is False
    assert result["needs_confirmation"] is True
    assert result["phone_to_confirm"] == "9 8 7 6 5, 4 3 2 1 0"
    assert service.list_appointments() == []  # nothing was written


def test_booking_succeeds_and_slot_is_no_longer_free():
    slot = first_free_slot()
    result = service.book_appointment(slot["slot_id"], PHONE, "Riya", confirmed=True)
    assert result["ok"] is True
    appt = result["appointment"]
    assert appt["phone"] == "9876543210"
    assert appt["status"] == "booked"
    assert appt["doctor_id"] == "dr-mehta"

    free_ids = [s["slot_id"] for s in service.check_doctor_availability("mehta", limit=None)["slots"]]
    assert slot["slot_id"] not in free_ids


def test_double_booking_is_rejected():
    slot = first_free_slot()
    assert service.book_appointment(slot["slot_id"], PHONE, confirmed=True)["ok"] is True
    second = service.book_appointment(slot["slot_id"], "9123456789", confirmed=True)
    assert second["ok"] is False
    assert "already booked" in second["error"]


def overlapping_slot_of_other_doctor(slot: dict) -> dict:
    """Another doctor's free slot whose time range overlaps `slot`."""
    for s in service.check_doctor_availability(date=slot["start_time"][:10], limit=None)["slots"]:
        if s["doctor_id"] != slot["doctor_id"] and s["start_time"] < slot["end_time"] and slot["start_time"] < s["end_time"]:
            return s
    raise AssertionError("seed data has no overlapping slot")


def test_same_caller_cannot_book_overlapping_appointments():
    mehta = first_free_slot("mehta")  # e.g. 10:00-10:45
    assert service.book_appointment(mehta["slot_id"], PHONE, confirmed=True)["ok"] is True

    other = overlapping_slot_of_other_doctor(mehta)
    result = service.book_appointment(other["slot_id"], PHONE, confirmed=True)
    assert result["ok"] is False
    assert "overlaps" in result["error"]
    assert result["conflicting_appointment"]["doctor_id"] == "dr-mehta"


def test_overlap_rule_only_applies_to_the_same_caller():
    mehta = first_free_slot("mehta")
    service.book_appointment(mehta["slot_id"], PHONE, confirmed=True)
    other = overlapping_slot_of_other_doctor(mehta)
    assert service.book_appointment(other["slot_id"], "9123456789", confirmed=True)["ok"] is True


def test_same_caller_can_book_back_to_back_slots():
    first, second = service.check_doctor_availability("mehta")["slots"][:2]  # 10:00-10:45, 11:00-11:45
    assert service.book_appointment(first["slot_id"], PHONE, confirmed=True)["ok"] is True
    assert service.book_appointment(second["slot_id"], PHONE, confirmed=True)["ok"] is True


def test_cancelled_appointment_does_not_block_overlapping_booking():
    mehta = first_free_slot("mehta")
    service.book_appointment(mehta["slot_id"], PHONE, confirmed=True)
    service.cancel_appointment(PHONE, confirmed=True)
    other = overlapping_slot_of_other_doctor(mehta)
    assert service.book_appointment(other["slot_id"], PHONE, confirmed=True)["ok"] is True


def test_booking_rejects_invalid_phone():
    result = service.book_appointment(first_free_slot()["slot_id"], "12345", confirmed=True)
    assert result["ok"] is False
    assert "10 digits" in result["error"]


def test_booking_rejects_unknown_slot():
    assert service.book_appointment(999999, PHONE, confirmed=True)["ok"] is False


def test_booking_rejects_past_slot():
    with db.connect() as conn:
        past_id = conn.execute(
            "INSERT INTO slots (doctor_id, start_time, end_time) "
            "VALUES ('dr-mehta', '2020-01-01T10:00', '2020-01-01T10:45')"
        ).lastrowid
    result = service.book_appointment(past_id, PHONE, confirmed=True)
    assert result["ok"] is False
    assert "past" in result["error"]


# ---------------------------------------------------------------- cancelling

def test_cancel_requires_confirmation():
    slot = first_free_slot()
    service.book_appointment(slot["slot_id"], PHONE, confirmed=True)
    result = service.cancel_appointment(PHONE)
    assert result["ok"] is False
    assert result["needs_confirmation"] is True
    assert result["appointment"]["slot_id"] == slot["slot_id"]
    assert service.list_appointments()[0]["status"] == "booked"


def test_cancel_with_different_phone_format_frees_the_slot():
    slot = first_free_slot()
    service.book_appointment(slot["slot_id"], "+91 98765-43210", confirmed=True)

    result = service.cancel_appointment("9876543210", confirmed=True)
    assert result["ok"] is True
    assert result["appointment"]["status"] == "cancelled"
    assert result["appointment"]["cancelled_at"]

    # the slot can be booked again
    assert service.book_appointment(slot["slot_id"], "9123456789", confirmed=True)["ok"] is True


def test_cancel_with_no_appointment():
    result = service.cancel_appointment(PHONE, confirmed=True)
    assert result["ok"] is False
    assert "No upcoming appointment" in result["error"]


def test_cancel_with_several_appointments_needs_id():
    slots = service.check_doctor_availability("mehta")["slots"][:2]
    for s in slots:
        service.book_appointment(s["slot_id"], PHONE, confirmed=True)

    result = service.cancel_appointment(PHONE, confirmed=True)
    assert result["ok"] is False
    assert len(result["appointments"]) == 2

    target = result["appointments"][1]["appointment_id"]
    result = service.cancel_appointment(PHONE, confirmed=True, appointment_id=target)
    assert result["ok"] is True
    assert result["appointment"]["appointment_id"] == target


def test_cannot_cancel_someone_elses_appointment():
    service.book_appointment(first_free_slot()["slot_id"], PHONE, confirmed=True)
    other = service.book_appointment(first_free_slot("sharma")["slot_id"], "9123456789", confirmed=True)
    result = service.cancel_appointment(
        PHONE, confirmed=True, appointment_id=other["appointment"]["appointment_id"]
    )
    assert result["ok"] is False
