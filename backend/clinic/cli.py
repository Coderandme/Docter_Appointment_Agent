"""Command-line tool to try the data layer by hand.

Prints exactly the dicts the LLM will receive as tool results.

    python -m clinic.cli reset
    python -m clinic.cli doctors
    python -m clinic.cli availability --doctor mehta --date 2026-11-27
    python -m clinic.cli book 12 "98765 43210" --name Riya --confirmed
    python -m clinic.cli cancel "98765 43210" --confirmed
    python -m clinic.cli appointments
"""

import argparse
import json

from . import seed, service


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m clinic.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("reset", help="wipe everything and re-seed doctors + slots")
    sub.add_parser("doctors", help="list doctors")
    sub.add_parser("appointments", help="list all appointments")

    p = sub.add_parser("availability", help="free slots")
    p.add_argument("--doctor", help="name, id or specialty, e.g. 'mehta' or 'cardiology'")
    p.add_argument("--date", help="YYYY-MM-DD")
    p.add_argument("--all", action="store_true", help="don't limit to 8 results")

    p = sub.add_parser("book", help="book a slot")
    p.add_argument("slot_id", type=int)
    p.add_argument("phone")
    p.add_argument("--name")
    p.add_argument("--confirmed", action="store_true")

    p = sub.add_parser("cancel", help="cancel by phone number")
    p.add_argument("phone")
    p.add_argument("--id", type=int, dest="appointment_id")
    p.add_argument("--confirmed", action="store_true")

    args = parser.parse_args()
    seed.seed()  # creates the DB and seeds it on first run

    if args.command == "reset":
        seed.seed(reset=True)
        result = {"ok": True, "message": "Database reset and re-seeded."}
    elif args.command == "doctors":
        result = service.list_doctors()
    elif args.command == "appointments":
        result = service.list_appointments()
    elif args.command == "availability":
        result = service.check_doctor_availability(
            args.doctor, args.date, limit=None if args.all else service.DEFAULT_SLOT_LIMIT
        )
    elif args.command == "book":
        result = service.book_appointment(args.slot_id, args.phone, args.name, args.confirmed)
    else:  # cancel
        result = service.cancel_appointment(args.phone, args.confirmed, args.appointment_id)

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
