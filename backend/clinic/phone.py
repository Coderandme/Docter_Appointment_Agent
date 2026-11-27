"""Phone number helpers.

The caller is identified ONLY by the phone number they say out loud, so the same
number must always match no matter how it was spoken or transcribed:
    "98765 43210", "+91 98765-43210", "098765 43210"  ->  "9876543210"
"""

import re


def normalize_phone(raw: str | None) -> str | None:
    """Return the 10-digit number, or None if it isn't a valid 10-digit number."""
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) == 12 and digits.startswith("91"):  # +91 country code
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):  # leading trunk 0
        digits = digits[1:]
    return digits if len(digits) == 10 else None


def phone_display(digits: str) -> str:
    """'9876543210' -> '98765 43210' (for the CLI and logs; never sent to the dashboard)."""
    return f"{digits[:5]} {digits[5:]}"


def phone_for_speech(digits: str) -> str:
    """'9876543210' -> '9 8 7 6 5, 4 3 2 1 0'.

    Spaced digits make the TTS read each digit separately instead of
    "nine billion eight hundred...", and the comma adds a natural pause.
    """
    return f"{' '.join(digits[:5])}, {' '.join(digits[5:])}"
