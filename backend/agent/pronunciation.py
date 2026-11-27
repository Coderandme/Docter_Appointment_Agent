"""Make the agent's text sound right when spoken.

This runs on each sentence just before it goes to ElevenLabs (a Pipecat text
transform). The LLM context, the transcript and the database all keep the
original text; only what is SPOKEN changes.

Fixes:
  - names the voice mispronounces      "Mehta"           -> "Mayta"     (not "Meta")
  - times on the hour                  "2:00 PM"         -> "2 PM"      (not "two o'clock P M")
  - phone numbers / digit sequences    "9 8 0 1 0"       -> "nine eight zero one zero"  (not "oh")
"""

import re

# Real spelling -> spelling that makes the voice say it correctly.
SPOKEN_AS = {
    "Mehta": "Mayta",
}

DIGIT_WORDS = dict(zip("0123456789", "zero one two three four five six seven eight nine".split()))

_NAMES = re.compile(r"\b(" + "|".join(map(re.escape, SPOKEN_AS)) + r")\b")
_ON_THE_HOUR = re.compile(r"\b(\d{1,2}):00\s*([AaPp])\.?\s*[Mm]\b\.?")
# 3+ single digits separated by spaces/commas ("9 8 0 1 0, 5 3"), or 5+ digits in a row ("98010").
_DIGIT_RUN = re.compile(r"\b\d(?:,? \d){2,}\b|\b\d{5,}\b")


def _spell_digits(match: re.Match) -> str:
    words = " ".join(DIGIT_WORDS.get(ch, ch) for ch in re.findall(r"\d|,", match.group(0)))
    return words.replace(" ,", ",")


def speakable(text: str) -> str:
    text = _NAMES.sub(lambda m: SPOKEN_AS[m.group(1)], text)
    text = _ON_THE_HOUR.sub(lambda m: f"{m.group(1)} {m.group(2).upper()}M", text)
    return _DIGIT_RUN.sub(_spell_digits, text)


async def fix_pronunciation(text: str, text_type: str) -> str:
    """Pipecat text transform: runs on each chunk of text just before it is spoken."""
    return speakable(text)
