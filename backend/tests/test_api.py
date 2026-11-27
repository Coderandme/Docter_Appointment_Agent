from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

import server
from clinic import db, seed, service
from clinic.events import diff

PHONE = "9876543210"


@pytest.fixture(autouse=True)
def fresh_db(tmp_path):
    db.configure(tmp_path / "test.db")
    seed.seed(start=date.today() + timedelta(days=1))


@pytest.fixture
def client():
    return TestClient(server.app)


def book_first_mehta_slot() -> dict:
    slot = service.check_doctor_availability("mehta")["slots"][0]
    return service.book_appointment(slot["slot_id"], PHONE, confirmed=True)["appointment"]


# ---------------------------------------------------------------- REST endpoints

def test_doctors_endpoint_lists_every_doctor_with_slots(client):
    doctors = client.get("/api/doctors").json()["doctors"]
    assert {d["id"] for d in doctors} == {d[0] for d in seed.DOCTORS}
    for d in doctors:
        assert d["slots"]
        assert d["available_count"] == len(d["slots"])  # nothing booked yet


def test_todays_past_slots_are_listed_but_not_available(client):
    with db.connect() as conn:  # a slot earlier today
        conn.execute(
            "INSERT INTO slots (doctor_id, start_time, end_time) VALUES ('dr-mehta', ?, ?)",
            (f"{date.today().isoformat()}T00:00", f"{date.today().isoformat()}T00:45"),
        )
    mehta = next(d for d in client.get("/api/doctors").json()["doctors"] if d["id"] == "dr-mehta")
    early = next(s for s in mehta["slots"] if s["start_time"].endswith("T00:00"))
    assert early["past"] is True and early["available"] is False and early["booked"] is False


def test_booked_slot_shows_as_unavailable(client):
    appt = book_first_mehta_slot()
    mehta = next(d for d in client.get("/api/doctors").json()["doctors"] if d["id"] == "dr-mehta")
    slot = next(s for s in mehta["slots"] if s["slot_id"] == appt["slot_id"])
    assert slot["available"] is False
    assert mehta["available_count"] == len(mehta["slots"]) - 1


def test_appointments_endpoint(client):
    assert client.get("/api/appointments").json() == {"appointments": []}
    appt = book_first_mehta_slot()
    appointments = client.get("/api/appointments").json()["appointments"]
    assert [a["appointment_id"] for a in appointments] == [appt["appointment_id"]]


def test_dashboard_never_receives_phone_numbers(client):
    service.book_appointment(
        service.check_doctor_availability("mehta")["slots"][0]["slot_id"],
        PHONE, patient_name="Riya", confirmed=True,
    )
    response = client.get("/api/appointments").text + client.get("/api/doctors").text
    assert PHONE not in response
    assert "98765 43210" not in response
    assert "Riya" not in response


# ---------------------------------------------------------------- live feed (diff logic)

def test_diff_detects_new_booking():
    appt = book_first_mehta_slot()
    events = diff({}, {appt["appointment_id"]: appt})
    assert [e["type"] for e in events] == ["appointment_booked"]


def test_diff_detects_cancellation():
    appt = book_first_mehta_slot()
    before = {appt["appointment_id"]: appt}
    service.cancel_appointment(PHONE, confirmed=True)
    after = {a["appointment_id"]: a for a in service.list_appointments()}
    events = diff(before, after)
    assert [e["type"] for e in events] == ["appointment_cancelled"]
    assert events[0]["appointment"]["status"] == "cancelled"


def test_events_never_contain_phone_numbers():
    appt = book_first_mehta_slot()
    event = diff({}, {appt["appointment_id"]: appt})[0]
    assert "phone" not in event["appointment"]
    assert PHONE not in str(event)


def test_diff_no_changes_no_events():
    appt = book_first_mehta_slot()
    snapshot = {appt["appointment_id"]: appt}
    assert diff(snapshot, snapshot) == []
