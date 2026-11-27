# Sunrise Clinic: Voice AI Appointment Assistant

A real-time voice receptionist that **checks doctor availability, books and cancels appointments**. Callers are identified only by the phone number they say out loud. A live dashboard shows the call, the doctors' slots and the appointments as the agent works.

> **Demo video:** _link coming soon_

## Features

- Voice pipeline built with **Pipecat**: browser mic → Silero VAD → ElevenLabs STT → Gemini → ElevenLabs TTS
- Four tools the LLM calls during the conversation: `check_doctor_availability`, `book_appointment`, `cancel_appointment` and `end_call`
- The phone number is read back and confirmed before every booking or cancellation, and the code refuses to act without that confirmation
- Dashboard with a phone-style call screen: ringing → connected → ended, live transcript, waveform, mute, timer
- Slots and appointments update live (Server-Sent Events) and highlight what just changed; phone numbers are never shown
- A rolling 2-week booking window, with clear answers for days off, fully booked days and dates too far ahead

## Tech stack

| Part | Choice |
|---|---|
| Voice framework | [Pipecat](https://github.com/pipecat-ai/pipecat) 1.17 (Python), SmallWebRTC transport |
| Speech-to-text / Text-to-speech | ElevenLabs (realtime STT, Flash v2.5 TTS) |
| **LLM** | **Google Gemini `gemini-3.5-flash-lite`**: free tier, fast, reliable tool calling. Can be changed with `GOOGLE_MODEL` |
| Backend | FastAPI + SQLite |
| Frontend | React 18 + Vite 6, Pipecat JS client |

## Prerequisites

- Python 3.11+ and Node.js 20+
- An [ElevenLabs API key](https://elevenlabs.io/app/settings/api-keys) (it needs Text-to-Speech and Speech-to-Text access)
- A [Google AI Studio API key](https://aistudio.google.com/apikey) (free)

## Setup

```bash
# Backend
cd backend
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # macOS/Linux: cp .env.example .env, then add your keys
python check_keys.py              # optional: checks that both keys work

# Frontend
cd ../frontend
npm install
```

## Run

Run these in two terminals:

```bash
# Terminal 1: API + voice agent on http://localhost:8000 (with the venv activated)
cd backend
python server.py

# Terminal 2: dashboard on http://localhost:5173
cd frontend
npm run dev
```

Open **http://localhost:5173**, click **Try call** and allow the microphone. Try: *"I'd like to see a cardiologist tomorrow."* Headphones work best. On laptop speakers, set `SPEAKER_MODE=true` in `.env` so the agent doesn't hear itself.

The database is created and filled with mock doctors on first run. To start over: `python -m clinic.cli reset`.

## Tests

```bash
cd backend
pytest        # 60 tests, no API keys needed
```

## How it works

See **[ARCHITECTURE.md](ARCHITECTURE.md)** for the system diagram, a code map, the call flow, the data model, invariants and design decisions.

## Credits

Hang-up sound: "Phone Hang Up" from the freesound_community collection on [Pixabay](https://pixabay.com/) (Pixabay Content License).
