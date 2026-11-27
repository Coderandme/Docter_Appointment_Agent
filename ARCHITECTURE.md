# Architecture

This document describes how the Sunrise Clinic voice receptionist is built and why it is built this way. It explains the system's structure, its main flows, the rules it always keeps, and the decisions behind it. For setup and running instructions, see the [README](README.md).

## 1. Context

Patients call a clinic to check a doctor's availability, book an appointment or cancel one. This project replaces the front desk for those three tasks with a voice agent. The caller talks to it in the browser. A dashboard shows the call, the doctors' schedules and the appointments, and updates live as the agent works.

The only thing that identifies a caller is the phone number they say out loud. There is no login, no OTP and no caller ID.

## 2. Goals and non-goals

**Goals**

- A natural voice conversation that can check availability, book and cancel, all in one call.
- The phone number is always read back and confirmed before anything is booked or cancelled. This is enforced in code, not only asked for in the prompt.
- A dashboard that reflects every change within about a second, for every open browser.
- No personal data on the shared dashboard: a slot shows as taken, never who took it.
- The system runs locally with free tiers only: no paid infrastructure, no Daily or Twilio account.

**Non-goals**

- Real telephony (PSTN or SIP). The "phone" is a browser call over WebRTC.
- Authentication, staff roles or patient accounts.
- Multiple clinics, multiple time zones or large-scale concurrency.
- Rescheduling as its own operation. A caller reschedules by cancelling and booking again.
- A data-retention policy. Records are kept indefinitely. A real deployment would agree one with the clinic, e.g. anonymising phone numbers on appointments older than N months.

## 3. System overview

```mermaid
flowchart LR
    subgraph Browser["Browser (React dashboard)"]
        UI["Availability + Appointments"]
        Phone["Phone call screen<br/>transcript · waveform · controls"]
    end

    subgraph Server["Python server (server.py, one process)"]
        API["FastAPI<br/>/api/doctors · /api/appointments"]
        Feed["Live feed<br/>/api/events (SSE)"]
        Signal["/api/offer<br/>WebRTC signalling"]
        subgraph Bot["Pipecat pipeline (one per call)"]
            direction LR
            VAD["Silero VAD"] --> STT["ElevenLabs STT"] --> LLM["Gemini LLM"] --> TTS["ElevenLabs TTS"]
            LLM <--> Tools["Tools"]
        end
        Service["clinic.service<br/>business rules"]
        DB[("SQLite<br/>doctors · slots · appointments")]
    end

    Phone <-->|"audio + RTVI events (WebRTC)"| Bot
    Phone -->|"offer / ICE"| Signal
    Signal --> Bot
    UI -->|fetch| API
    API --> Service
    UI -->|EventSource| Feed
    Tools --> Service
    Service --> DB
    Feed -->|"reads every 1 s"| DB
```

One Python process holds everything on the server side. When a browser starts a call, `/api/offer` sets up a WebRTC connection and starts a new Pipecat pipeline for that call. During the call, the agent's tools change the database through `clinic.service`. A watcher compares the appointments table with what it saw a second ago and pushes each change to every open dashboard over Server-Sent Events.

## 4. Code map

```
backend/
  server.py            FastAPI app: REST endpoints, live feed (SSE), WebRTC signalling
  bot.py               The Pipecat pipeline for one call (also runnable alone with Pipecat's test UI)
  agent/
    tools.py           The LLM's tools: thin async wrappers around clinic.service, plus end_call
    prompt.py          The system prompt, rebuilt per call with today's date, the doctor list and the booking window
    pronunciation.py   Rewrites text just before speech: names, "2:00 PM" -> "2 PM", digits -> words
    echo_gate.py       Speaker mode: silences the mic while the agent speaks, so it can't hear itself
  clinic/              No AI code at all: plain Python + SQLite, fully unit-tested
    db.py              Schema and connection handling
    seed.py            Mock doctors, weekly schedules, rolling 2-week slot generation
    service.py         Availability, booking, cancelling: every rule lives here
    phone.py           Phone normalisation ("+91 98765-43210" -> "9876543210") and speech formatting
    events.py          Change detection for the live feed
    cli.py             Command-line access to the service, for manual testing
  tests/               pytest: service rules, API, live-feed diffing, pronunciation
  check_keys.py        Checks that the API keys in .env work (never prints them)

frontend/src/
  main.jsx             Creates the Pipecat client (SmallWebRTC transport -> /api/offer)
  App.jsx              Page layout; jumps to the day of a new booking
  useClinicData.js     Loads data, subscribes to the live feed, owns the highlight state
  components/
    Availability.jsx   Day tabs and doctor rows with slot chips
    Appointments.jsx   Appointments table (no personal data)
    Phone.jsx          Call lifecycle, transcript, agent state, booking card, controls
    Waveform.jsx       Live waveform from the real audio tracks (Web Audio API)
  tones.js             Ring tone (generated) and hang-up sound
```

The most important boundary in the code is between `clinic/` and everything else. `clinic/` knows nothing about voice, LLMs or HTTP. The voice agent, the REST API and the CLI are three different front doors to the same tested rules.

## 5. Key flows

### 5.1 A booking call

```mermaid
sequenceDiagram
    actor Caller
    participant Phone as Browser (Phone.jsx)
    participant Bot as Pipecat pipeline
    participant LLM as Gemini
    participant Svc as clinic.service
    participant DB as SQLite
    participant Dash as All dashboards

    Caller->>Phone: Try call
    Phone->>Bot: POST /api/offer (WebRTC)
    Bot-->>Phone: answer, audio connected, greeting
    Caller->>Bot: "A cardiologist tomorrow?"
    Bot->>LLM: transcript (STT)
    LLM->>Svc: check_doctor_availability("cardiologist", "2026-11-28")
    Svc->>DB: free slots in window
    Svc-->>LLM: slots (or the reason there are none, plus alternatives)
    LLM-->>Caller: offers up to three times (TTS)
    Caller->>Bot: picks a time, says phone number
    LLM-->>Caller: reads doctor, time and number back digit by digit
    Caller->>Bot: "Yes"
    LLM->>Svc: book_appointment(slot_id, phone, confirmed=true)
    Svc->>DB: INSERT (unique index blocks double booking)
    Svc-->>LLM: booked
    DB-->>Dash: watcher sees the new row, SSE "appointment_booked"
    Dash->>Dash: refetch, highlight slot and row, booking card in phone
    Caller->>Bot: "No, that's all"
    LLM->>Bot: end_call: goodbye, then end
    Phone->>Phone: hang up right after the goodbye
```

Cancelling works the same way. `cancel_appointment(confirmed=false)` first looks the appointment up without changing anything. The agent reads the number and the appointment back, and only after a clear yes does it call `confirmed=true`.

### 5.2 Live updates

`clinic/events.py` keeps a snapshot of the appointments table in memory. Once a second it reads the table again and compares the two. A new booked row becomes `appointment_booked`, and a row whose status changed to cancelled becomes `appointment_cancelled`. Each event goes to every connected browser. On an event, the browser refetches the data and highlights the row and slot named in the event.

Because the watcher looks at the database and not at the agent, a change from any source appears live: a voice call, the CLI or another process.

## 6. Data model

| Table | Columns | Notes |
|---|---|---|
| `doctors` | id, name, specialty | Five mock doctors |
| `slots` | id, doctor_id, start_time, end_time | Fixed, non-overlapping consultation slots. Length is set per doctor (30, 45 or 60 min). `UNIQUE(doctor_id, start_time)` |
| `appointments` | id, slot_id, phone, patient_name, status, created_at, cancelled_at | `status` is `booked` or `cancelled`. The phone is stored as 10 digits only |

Times are local, stored as `YYYY-MM-DDTHH:MM` strings, so comparing them as text also compares them in time order.

There is no `is_booked` flag on a slot. A slot is free when no `booked` appointment points at it. This keeps a single source of truth.

## 7. Interfaces

**LLM tools** (`agent/tools.py`). Pipecat builds each tool's schema from the function name, type hints and docstring. Every tool returns `{"ok": true, ...}` or `{"ok": false, "error": "<instruction for the LLM>"}`.

| Tool | Arguments | Notes |
|---|---|---|
| `check_doctor_availability` | doctor?, date? | `doctor` is a name, an id or a specialty, matched loosely. When nothing is free, the result says why and lists `next_available` slots |
| `book_appointment` | slot_id, phone_number, confirmed, patient_name? | Refuses unless `confirmed=true` |
| `cancel_appointment` | phone_number, confirmed, appointment_id? | `confirmed=false` only looks the appointment up |
| `end_call` | none | Speaks a fixed goodbye and ends the call |

**HTTP API** (`server.py`)

| Endpoint | Returns |
|---|---|
| `GET /api/doctors` | Each doctor with every slot in the booking window, each slot marked `available` |
| `GET /api/appointments` | All appointments, newest first, **without** phone or name |
| `GET /api/events` | SSE stream of `appointment_booked` and `appointment_cancelled`, also without personal data |
| `POST` / `PATCH /api/offer` | WebRTC offer/answer and ICE candidates for a call |

## 8. Invariants

These rules always hold. Tests check them.

1. **A slot has at most one active booking.** This is enforced by the database with a partial unique index (`UNIQUE(slot_id) WHERE status='booked'`), so two simultaneous bookings cannot both succeed.
2. **Nothing is booked or cancelled without `confirmed=true`.** The agent cannot skip reading the number back, even if the prompt is ignored.
3. **A caller can only cancel appointments booked under their own number, and can't hold two appointments that overlap in time**, even with different doctors. Since a phone number is the only identity, a family sharing one number can't book overlapping times. That is the trade-off for safer scheduling.
4. **No doctor has overlapping slots.**
5. **Phone numbers are stored in exactly one format,** 10 digits, so the same caller always matches however the number was spoken.
6. **The dashboard never receives a phone number or a name,** not from the REST API and not from the live feed.
7. **Bookings are only possible inside the window:** from today up to 14 days ahead. Cancelled appointments are kept, not deleted (soft delete), so the history is preserved.

## 9. Design decisions

Each decision is written as context, then the decision, then its consequences, including the downsides.

**D1. Business rules live in plain Python, not in the prompt or the LLM.**
*Context:* LLMs are probabilistic and prompts can be ignored. *Decision:* All rules (validation, confirmation, the booking window, matching a caller to their appointments) live in `clinic/service.py`, and the tools are thin wrappers around it. *Consequences:* The rules are deterministic and unit-tested without any API keys. The error messages are written as instructions the LLM can act on. The prompt only has to handle tone and conversation flow.

**D2. Read-back confirmation is enforced in code with a `confirmed` flag.**
*Context:* The assignment requires the number to be read back before booking or cancelling. *Decision:* Book and cancel refuse to act unless `confirmed=true`. An unconfirmed call returns the number formatted for speech. *Consequences:* A prompt failure cannot cause an unconfirmed booking. It costs at most one extra tool round trip.

**D3. SQLite.**
*Alternatives:* in-memory data, or a JSON file. *Decision:* SQLite, which needs no setup and persists between runs. A partial unique index rules out double booking. *Consequences:* There is a single writer, which is fine at clinic scale. A larger deployment would move to Postgres with the same schema.

**D4. SmallWebRTC transport, one Python process.**
*Alternatives:* Daily (hosted WebRTC), or Twilio WebSockets for real phone calls. *Decision:* Pipecat's SmallWebRTC, with the browser talking directly to our server. *Consequences:* No third-party accounts, and setup is local only. Reaching the server from outside a local network would need a TURN server.

**D5. The live feed watches the database and pushes over Server-Sent Events.**
*Alternatives:* each browser polls the API, WebSockets, or hooks inside the tools. *Decision:* One server-side watcher, one read per second, pushed over SSE (one-way, plain HTTP). *Consequences:* Changes from any source appear live, and each event names exactly which row to highlight. Browsers reload the data only when something has changed. Polling once a second would not scale to a large table, where a change log or database notifications would replace it.

**D6. Privacy by default on the shared dashboard.**
*Decision:* `to_public()` strips the phone number and name from everything sent to the dashboard. Tool-call details are not reported to the browser, except the name of `end_call` (see D9). *Consequences:* Anyone can view the dashboard without exposing patients. Staff features would need authentication first.

**D7. A rolling 2-week booking window, with explained refusals.**
*Context:* The schedule has to keep moving forward with the calendar. A schedule generated once would shrink every day. *Decision:* `ensure_schedule()` tops up slots for the next 14 days whenever the server starts or a call begins. It uses `INSERT OR IGNORE`, so existing bookings are never touched. Availability results explain why nothing is free (closed day, doctor's day off, fully booked, too far ahead, already past) and suggest the next free slots. *Consequences:* The agent gives specific, useful answers instead of a generic "no slots".

**D8. Conversation quality is handled in the pipeline, not left to the LLM.**
- Silero VAD with **Pipecat's default turn-taking**: VAD and transcription start a turn, and the smart-turn model ends it. Turns start from the audio itself, not from transcripts, so a caller's words are never dropped. The trade-off is that a long "umm" can occasionally interrupt the agent.
- **Pronunciation transforms** run just before TTS: "Mehta" becomes "Mayta", "2:00 PM" becomes "2 PM", and digits become words ("zero", not "oh"). The transcript keeps the original text.
- **ElevenLabs realtime STT**, with the doctors' names as key terms.
- **Speaker mode** (`SPEAKER_MODE=true`) is for calls without headphones. It replaces the microphone audio with silence while the agent speaks, plus a 0.6 s tail for the echo. The agent's own voice is then never transcribed or taken as an interruption. The trade-off is that the caller can't interrupt the agent mid-sentence.
- If Gemini fails, the agent says "Sorry, I missed that" instead of going silent.

**D9. The agent ends the call itself, and the browser hangs up without waiting for the server.**
*Decision:* An `end_call` tool speaks a fixed goodbye, then sends `EndWorkerFrame`. The browser is told the name of this one function only. It hangs up about a second after the goodbye has been spoken (to allow for the browser's audio buffer), instead of waiting about 4 seconds for the server to close its connections. *Consequences:* The call ends promptly, and the server-side shutdown still acts as a fallback.

**D10. Gemini 3.5 Flash-Lite as the default LLM.**
*Context:* A voice agent needs fast replies, and the larger Gemini Flash models are often overloaded (HTTP 503) on the free tier. *Decision:* Flash-Lite, which is faster and was more available, and handled the tool calling correctly in testing. It can be changed through `GOOGLE_MODEL`.

## 10. Testing

`backend/tests` has 60 pytest tests. They cover:

- the service rules: matching, the booking window and its refusal reasons, double booking, overlapping bookings by the same caller, confirmation, cancelling by phone number, phone formats
- the REST API, including a check that no personal data leaves the server
- the live-feed change detection
- the pronunciation rewriting and the speaker-mode echo gate

The tests need no API keys or network. Voice behaviour was tested by hand with real calls. The bot writes a full log to `backend/logs/` for debugging.

## 11. Limitations and next steps

- **Security:** there is no authentication on the dashboard or the API. Add staff login before showing any personal data.
- **Scale:** the live feed rereads the whole appointments table every second. Replace this with a change log or database notifications (e.g. Postgres `LISTEN/NOTIFY`).
- **Telephony:** add a Twilio or Daily SIP transport so patients can call a real phone number. Pipecat supports this with a different transport and the same pipeline.
- **Identity:** a spoken phone number is weak identification, as the assignment specifies. A real deployment would add an OTP or caller-ID check before cancelling.
- **Time zones:** times are stored as clinic-local and assume a single time zone.
- **Evals:** add Pipecat's scripted and simulated conversation evals, so prompt changes can be tested without a live call.
