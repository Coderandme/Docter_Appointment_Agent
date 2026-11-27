"""Speaker mode: keep the agent from hearing its own voice.

With laptop speakers (no headphones) the microphone picks up the agent's voice,
and speech-to-text would transcribe it as if the caller had spoken. This
processor sits right after the microphone input and replaces the caller's audio
with silence while the agent is speaking, plus a short tail afterwards (the
browser plays audio slightly behind the server, and rooms echo).

Silence (rather than dropping the audio) keeps the audio stream continuous for
the speech-to-text service.
"""

import time

from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    Frame,
    InputAudioRawFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor


class SpeakerEchoGate(FrameProcessor):
    def __init__(self, tail_secs: float = 0.6, **kwargs):
        super().__init__(**kwargs)
        self._tail_secs = tail_secs
        self._agent_speaking = False
        self._silent_until = 0.0

    def _gate_closed(self) -> bool:
        return self._agent_speaking or time.monotonic() < self._silent_until

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        # The output transport announces when the agent starts/stops talking (upstream).
        if isinstance(frame, BotStartedSpeakingFrame):
            self._agent_speaking = True
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self._agent_speaking = False
            self._silent_until = time.monotonic() + self._tail_secs

        if isinstance(frame, InputAudioRawFrame) and self._gate_closed():
            frame.audio = bytes(len(frame.audio))  # same length, all zeros = silence

        await self.push_frame(frame, direction)
