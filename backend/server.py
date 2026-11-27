"""API server for the dashboard.

    python server.py      ->  http://localhost:8000   (API docs: /docs)

Endpoints:
    GET   /api/doctors        doctors with their slots from today to the end of the booking window
    GET   /api/appointments   all appointments, newest first, without personal details
    GET   /api/events         live feed (Server-Sent Events): appointment_booked / appointment_cancelled
    POST  /api/offer          browser starts a voice call (WebRTC); runs the bot from bot.py
    PATCH /api/offer          WebRTC network details (ICE candidates) for that call
"""

import asyncio
import json
from contextlib import asynccontextmanager

import uvicorn
from fastapi import BackgroundTasks, FastAPI, Request
from fastapi.responses import StreamingResponse
from pipecat.runner.types import SmallWebRTCRunnerArguments
from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
from pipecat.transports.smallwebrtc.request_handler import (
    SmallWebRTCPatchRequest,
    SmallWebRTCRequest,
    SmallWebRTCRequestHandler,
)

from bot import bot as run_voice_bot
from clinic import seed, service
from clinic.events import AppointmentFeed

feed = AppointmentFeed()
webrtc = SmallWebRTCRequestHandler()


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed.seed()          # create the database on first run, roll the 2-week schedule forward
    await feed.start()   # start watching for appointment changes
    yield
    await feed.stop()
    await webrtc.close()


app = FastAPI(title="Sunrise Clinic API", lifespan=lifespan)


# ---------------------------------------------------------------- data

@app.get("/api/doctors")
async def get_doctors():
    return {"doctors": await asyncio.to_thread(service.doctor_schedule)}


@app.get("/api/appointments")
async def get_appointments():
    appointments = await asyncio.to_thread(service.list_appointments)
    # Never send callers' phone numbers or names to the dashboard.
    return {"appointments": [service.to_public(a) for a in appointments]}


# ---------------------------------------------------------------- live feed

@app.get("/api/events")
async def events(request: Request):
    """Server-Sent Events: the browser keeps this request open and receives
    one message per booking/cancellation. A comment line every 15 s keeps the
    connection alive."""

    async def stream():
        async with feed.subscribe() as queue:
            yield ": connected\n\n"
            while not await request.is_disconnected():
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15)
                except TimeoutError:
                    yield ": ping\n\n"
                    continue
                yield f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------------------------------------------------------------- voice call (WebRTC)

@app.post("/api/offer")
async def offer(request: SmallWebRTCRequest, background_tasks: BackgroundTasks):
    """The browser sends its WebRTC offer; we answer and start a bot for this call."""

    async def on_new_connection(connection: SmallWebRTCConnection):
        runner_args = SmallWebRTCRunnerArguments(
            webrtc_connection=connection, body=request.request_data or {}
        )
        background_tasks.add_task(run_voice_bot, runner_args)

    return await webrtc.handle_web_request(request, on_new_connection)


@app.patch("/api/offer")
async def ice_candidates(request: SmallWebRTCPatchRequest):
    await webrtc.handle_patch_request(request)
    return {"status": "ok"}


if __name__ == "__main__":
    uvicorn.run(app, host="localhost", port=8000)
