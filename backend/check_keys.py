"""Quick health check for the API keys in backend/.env (never prints the keys).

    python check_keys.py
"""

import os
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env", override=True)


def check_elevenlabs() -> None:
    key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    if not key:
        print("ElevenLabs: ELEVENLABS_API_KEY is empty in backend/.env")
        return
    voice = os.getenv("ELEVENLABS_VOICE_ID", "").strip() or "EXAVITQu4vr4xnSDxMaL"
    r = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice}?model_id=eleven_flash_v2_5",
        headers={"xi-api-key": key},
        json={"text": "Hi."},
        timeout=30,
    )
    if r.ok:
        print(f"ElevenLabs TTS: OK ({len(r.content)} bytes of audio)")
    else:
        detail = r.json().get("detail", {}) if "json" in r.headers.get("content-type", "") else {}
        print(f"ElevenLabs TTS: FAILED {r.status_code} - {detail.get('message', r.text[:300])}")


def check_gemini() -> None:
    key = os.getenv("GOOGLE_API_KEY", "").strip()
    if not key:
        print("Gemini: GOOGLE_API_KEY is empty in backend/.env")
        return
    from google import genai
    from google.genai import types

    model = os.getenv("GOOGLE_MODEL", "").strip() or "gemini-3.5-flash-lite"
    client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=20000))
    try:
        reply = client.models.generate_content(model=model, contents="Say OK.")
        print(f"Gemini ({model}): OK - {reply.text.strip()}")
    except Exception as e:
        print(f"Gemini ({model}): FAILED - {str(e)[:300]}")


if __name__ == "__main__":
    check_elevenlabs()
    check_gemini()
