"""Voice receptionist bot (Pipecat).

Pipeline, for every call:

    browser mic -> Silero VAD -> ElevenLabs STT -> Gemini LLM (+ tools) -> ElevenLabs TTS -> browser speaker

Run it:
    python bot.py
then open http://localhost:7860/client and click Connect.

Based on the official `pipecat init` scaffold (Pipecat 1.17).
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from loguru import logger
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import LLMRunFrame, TTSSpeakFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frameworks.rtvi import RTVIFunctionCallReportLevel, RTVIObserverParams
from pipecat.runner.types import RunnerArguments
from pipecat.runner.utils import create_transport
from pipecat.services.elevenlabs.stt import ElevenLabsRealtimeSTTService
from pipecat.services.elevenlabs.tts import ElevenLabsTTSService
from pipecat.services.google.llm import GoogleLLMService
from pipecat.transcriptions.language import Language
from pipecat.transports.base_transport import BaseTransport, TransportParams
from pipecat.workers.runner import WorkerRunner

from agent.echo_gate import SpeakerEchoGate
from agent.pronunciation import fix_pronunciation
from agent.prompt import GREETING_INSTRUCTION, build_system_prompt
from agent.tools import TOOLS
from clinic import seed, service

load_dotenv(Path(__file__).parent / ".env", override=True)

# Debug log on disk: one file per day in backend/logs/, kept for 7 days.
logger.add(
    Path(__file__).parent / "logs" / "bot_{time:YYYY-MM-DD}.log",
    level="DEBUG",
    rotation="00:00",
    retention=7,
    encoding="utf-8",
)

# Flash-Lite: fast (good for voice) and less often overloaded than full Flash.
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_VOICE_ID = "EXAVITQu4vr4xnSDxMaL"  # ElevenLabs "Sarah"
LLM_ERROR_REPLY = "Sorry, I missed that. Could you say it again?"
SPEAKER_MODE = os.getenv("SPEAKER_MODE", "").strip().lower() in ("1", "true", "yes")


def require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is missing. Add it to backend/.env (see .env.example).")
    return value


async def run_bot(transport: BaseTransport, runner_args: RunnerArguments) -> None:
    logger.info("Starting bot")
    seed.seed()  # create the database on first run, and roll the 2-week schedule forward

    # Speech-to-text. Doctor names are passed as key terms to improve recognition.
    stt = ElevenLabsRealtimeSTTService(
        api_key=require_env("ELEVENLABS_API_KEY"),
        settings=ElevenLabsRealtimeSTTService.Settings(
            language=Language.EN,
            keyterms=[d["name"].replace("Dr. ", "") for d in service.list_doctors()],
        ),
    )

    # Text-to-speech. fix_pronunciation rewrites names, times and digits just before
    # synthesis (see agent/pronunciation.py); the transcript keeps the original text.
    tts = ElevenLabsTTSService(
        api_key=require_env("ELEVENLABS_API_KEY"),
        settings=ElevenLabsTTSService.Settings(
            voice=os.getenv("ELEVENLABS_VOICE_ID") or DEFAULT_VOICE_ID,
        ),
        text_transforms=[("*", fix_pronunciation)],
    )

    # LLM: decides what to say and when to call a tool.
    llm = GoogleLLMService(
        api_key=require_env("GOOGLE_API_KEY"),
        settings=GoogleLLMService.Settings(
            model=os.getenv("GOOGLE_MODEL") or DEFAULT_GEMINI_MODEL,
            system_instruction=build_system_prompt(),
        ),
    )

    # Conversation context and the tools the LLM may call (registered automatically).
    context = LLMContext(tools=TOOLS)
    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
        context,
        # Silero VAD detects when the caller starts/stops talking. Turn-taking uses
        # Pipecat's tuned defaults: VAD + transcription start a turn, the smart-turn
        # model decides when the caller has finished.
        user_params=LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer()),
    )

    # SPEAKER_MODE (laptop speakers, no headphones): the mic can hear the agent's own voice.
    # The echo gate silences the caller's audio while the agent speaks, so it's never
    # transcribed or treated as an interruption. Trade-off: no barge-in.
    echo_gate = [SpeakerEchoGate()] if SPEAKER_MODE else []

    pipeline = Pipeline(
        [
            transport.input(),     # audio from the browser
            *echo_gate,            # (speaker mode only) silence the mic while the agent talks
            stt,                   # speech -> text
            user_aggregator,       # add the caller's words to the context
            llm,                   # Gemini: reply text, or a tool call
            tts,                   # text -> speech
            transport.output(),    # audio back to the browser
            assistant_aggregator,  # add what the bot actually said to the context
        ]
    )

    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(enable_metrics=True, enable_usage_metrics=True),
        # Tool-call events reach the browser without details (names, arguments and
        # results stay server-side), except end_call's name: it lets the client hang up
        # as soon as the goodbye has played instead of waiting for server teardown.
        rtvi_observer_params=RTVIObserverParams(
            function_call_report_level={
                "*": RTVIFunctionCallReportLevel.NONE,
                "end_call": RTVIFunctionCallReportLevel.NAME,
            }
        ),
    )
    runner = WorkerRunner(handle_sigint=runner_args.handle_sigint)
    await runner.add_workers(worker)

    @worker.rtvi.event_handler("on_client_ready")
    async def on_client_ready(rtvi):
        # The browser is connected and listening: have the bot speak first.
        context.add_message({"role": "developer", "content": GREETING_INSTRUCTION})
        await worker.queue_frames([LLMRunFrame()])

    @worker.event_handler("on_pipeline_error")
    async def on_pipeline_error(worker, frame):
        # If Gemini fails mid-reply (e.g. 503 "high demand"), don't leave the
        # caller in silence: apologise and invite them to repeat.
        if frame.processor is llm:
            logger.warning(f"LLM error, asking caller to repeat: {frame.error}")
            await worker.queue_frames([TTSSpeakFrame(LLM_ERROR_REPLY)])

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        logger.info("Client connected")

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info("Client disconnected")
        await runner.cancel()

    await runner.run()


async def bot(runner_args: RunnerArguments):
    """Entry point the Pipecat runner calls for every new call."""
    transport_params = {
        "webrtc": lambda: TransportParams(audio_in_enabled=True, audio_out_enabled=True),
    }
    transport = await create_transport(runner_args, transport_params)
    await run_bot(transport, runner_args)


if __name__ == "__main__":
    from pipecat.runner.run import main

    main()
