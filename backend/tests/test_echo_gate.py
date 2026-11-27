import asyncio

from pipecat.frames.frames import BotStartedSpeakingFrame, BotStoppedSpeakingFrame, InputAudioRawFrame
from pipecat.tests.utils import run_test

from agent.echo_gate import SpeakerEchoGate

LOUD = b"\x10\x27" * 160  # some non-silent 16-bit samples


def audio() -> InputAudioRawFrame:
    return InputAudioRawFrame(audio=LOUD, sample_rate=16000, num_channels=1)


def run(frames, tail_secs=0.0):
    down, _ = asyncio.run(run_test(SpeakerEchoGate(tail_secs=tail_secs), frames_to_send=frames))
    return [f for f in down if isinstance(f, InputAudioRawFrame)]


def test_mic_passes_through_when_agent_is_quiet():
    [frame] = run([audio()])
    assert frame.audio == LOUD


def test_mic_is_silenced_while_agent_speaks_then_reopens():
    before, during, after = run(
        [audio(), BotStartedSpeakingFrame(), audio(), BotStoppedSpeakingFrame(), audio()]
    )
    assert before.audio == LOUD
    assert during.audio == bytes(len(LOUD))  # silence, same length
    assert after.audio == LOUD


def test_mic_stays_silent_for_the_echo_tail():
    _, tail = run([BotStartedSpeakingFrame(), audio(), BotStoppedSpeakingFrame(), audio()], tail_secs=5)
    assert tail.audio == bytes(len(LOUD))
