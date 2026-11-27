"""Live feed of appointment changes for the dashboard.

Once a second, the server reads the appointments table and compares it with the
previous snapshot. Every new booking or cancellation becomes an event that is
pushed to every connected browser (via Server-Sent Events, see server.py).

Watching the database (instead of hooking into the tools) means any change
shows up live: a booking by the voice agent, by the CLI, or by another process.
The appointments table is small, so reading it once a second is cheap.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from loguru import logger

from . import service

Snapshot = dict[int, dict]  # appointment_id -> appointment


def diff(old: Snapshot, new: Snapshot) -> list[dict]:
    """Turn two snapshots of the appointments table into events.

    Events go to every open dashboard, so they carry the public view of the
    appointment only (no phone number or name).
    """
    events = []
    for appointment_id, appt in new.items():
        before = old.get(appointment_id)
        if before is None and appt["status"] == "booked":
            event_type = "appointment_booked"
        elif appt["status"] == "cancelled" and (before is None or before["status"] != "cancelled"):
            event_type = "appointment_cancelled"
        else:
            continue
        events.append({"type": event_type, "appointment": service.to_public(appt)})
    return events


class AppointmentFeed:
    def __init__(self, interval_secs: float = 1.0):
        self._interval = interval_secs
        self._subscribers: set[asyncio.Queue] = set()
        self._snapshot: Snapshot = {}
        self._task: asyncio.Task | None = None

    @staticmethod
    def _read() -> Snapshot:
        return {a["appointment_id"]: a for a in service.list_appointments()}

    async def start(self) -> None:
        self._snapshot = await asyncio.to_thread(self._read)
        self._task = asyncio.create_task(self._watch())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    async def _watch(self) -> None:
        while True:
            await asyncio.sleep(self._interval)
            try:
                current = await asyncio.to_thread(self._read)
            except Exception:
                logger.exception("Could not read appointments")
                continue
            for event in diff(self._snapshot, current):
                logger.info(f"Event: {event['type']} #{event['appointment']['appointment_id']}")
                self.publish(event)
            self._snapshot = current

    def publish(self, event: dict) -> None:
        for queue in self._subscribers:
            queue.put_nowait(event)

    @asynccontextmanager
    async def subscribe(self) -> AsyncIterator[asyncio.Queue]:
        """One queue per connected browser; removed when the browser disconnects."""
        queue: asyncio.Queue = asyncio.Queue()
        self._subscribers.add(queue)
        try:
            yield queue
        finally:
            self._subscribers.discard(queue)
