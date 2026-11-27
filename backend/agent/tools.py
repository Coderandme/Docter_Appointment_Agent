"""Tools the LLM can call during a call.

Pipecat turns each function into a tool definition automatically:
    - the function name   -> tool name
    - the type hints      -> parameter types
    - the docstring       -> tool + parameter descriptions the LLM reads

Each tool is a thin wrapper: it calls the business logic in clinic.service and
hands the resulting dict back to the LLM through params.result_callback. The
LLM then turns that dict into a spoken reply.
"""

import asyncio

from loguru import logger
from pipecat.frames.frames import EndWorkerFrame, FunctionCallResultProperties, TTSSpeakFrame
from pipecat.services.llm_service import FunctionCallParams

from clinic import service


async def _run(params: FunctionCallParams, fn, *args) -> None:
    # SQLite calls are blocking, so run them in a thread to keep audio flowing.
    result = await asyncio.to_thread(fn, *args)
    logger.info(f"Tool {params.function_name}{args} -> ok={result.get('ok')}")
    await params.result_callback(result)


async def check_doctor_availability(
    params: FunctionCallParams,
    doctor: str | None = None,
    date: str | None = None,
):
    """Find free appointment slots. Always call this before offering any time to the caller.

    Args:
        doctor: The doctor's name or specialty, e.g. "Dr. Mehta" or "cardiologist".
            Leave empty to search all doctors.
        date: The day to search, in YYYY-MM-DD format. Work out relative days like
            "tomorrow" or "Friday" from today's date. Leave empty for the earliest free slots.
    """
    await _run(params, service.check_doctor_availability, doctor, date)


async def book_appointment(
    params: FunctionCallParams,
    slot_id: int,
    phone_number: str,
    confirmed: bool,
    patient_name: str | None = None,
):
    """Book a free slot for the caller.

    Args:
        slot_id: The slot_id of the chosen slot, from check_doctor_availability.
        phone_number: The caller's 10-digit phone number, digits only, exactly as they said it.
        confirmed: True only if you have already read the phone number and the slot back
            to the caller and they clearly said yes.
        patient_name: The caller's name, if they gave it.
    """
    await _run(params, service.book_appointment, slot_id, phone_number, patient_name, confirmed)


async def cancel_appointment(
    params: FunctionCallParams,
    phone_number: str,
    confirmed: bool,
    appointment_id: int | None = None,
):
    """Find or cancel the caller's upcoming appointment, using their phone number.

    Call it first with confirmed=false to look the appointment up (nothing is cancelled).
    Then read the number and appointment back, and call again with confirmed=true after a clear yes.

    Args:
        phone_number: The caller's 10-digit phone number, digits only.
        confirmed: True only after the caller clearly said yes to cancelling this appointment.
        appointment_id: Which appointment to cancel, only needed if the number has several.
    """
    await _run(params, service.cancel_appointment, phone_number, confirmed, appointment_id)


GOODBYE = "Thank you for calling Sunrise Clinic. Take care, goodbye!"


async def end_call(params: FunctionCallParams):
    """Say goodbye and hang up. Call this ONLY when you have asked whether the caller needs
    anything else and they clearly said no (for example "no, that's all" or "nothing else,
    thanks"). This speaks the goodbye for you, so do not say goodbye yourself first.
    """
    logger.info("Tool end_call -> saying goodbye and hanging up")
    # run_llm=False: the LLM must not reply to this result; the goodbye below is the last word.
    await params.result_callback({"ok": True}, properties=FunctionCallResultProperties(run_llm=False))
    await params.llm.push_frame(TTSSpeakFrame(GOODBYE))
    # Ends the call gracefully: everything queued before it (the goodbye) is played first.
    await params.llm.push_frame(EndWorkerFrame(reason="caller finished"))


TOOLS = [check_doctor_availability, book_appointment, cancel_appointment, end_call]
