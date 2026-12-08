"""Phone calls: a VoiceLink number -> this WebSocket -> Gemini Live and back.

Message shapes follow VoiceLink's own `voicelink` package (0.1.1): JSON events `start`,
`media` and `stop` come in; `media` and `clear` go out. Audio is base64 A-law at 8 kHz.
VoiceLink does not say whether it reads `stream_sid` or `streamSid`, so both are sent.
"""
import asyncio
import base64
import binascii
import json
import logging
import os
from secrets import compare_digest
from time import monotonic

from fastapi import WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from google import genai
from google.genai import types
from websockets.exceptions import WebSocketException

from . import usage
from .call import RECORDED, _opening, _remind_once, _say, live_config
from .g711 import FromPhone, ToPhone
from .kaka import Memory
from .lookup import run_tool
from .trace import Trace, plain_reason
from .numbers import (claim_correction, collect, correction, note_days, spoken_numbers, unsupported,
                      wrong_claims, wrong_distances)

CHECK_SECONDS = 2.0
PHONE_NOTE = """
This call is on an ordinary telephone. There is no screen, no card and no button, so never mention
them. The farmer cannot read anything: say each price clearly with its mandi, one or two at a time."""
log = logging.getLogger(__name__)


async def serve_phone(socket: WebSocket, key: str):
    secret = os.getenv("PHONE_KEY", "").strip()
    if not secret or not compare_digest(key.encode(), secret.encode()):
        log.warning("Phone: refused a connection (%s)", "PHONE_KEY is not set" if not secret else "wrong key")
        await socket.close(code=1008)
        return
    await socket.accept()
    log.warning("Phone: VoiceLink connected")
    try:
        stream, caller = await asyncio.wait_for(_wait_for_start(socket), timeout=10)
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        user, label = usage.phone_user(caller)
        if stream and api_key:
            await _call(socket, api_key, stream, user, label)
    except WebSocketDisconnect:
        log.warning("Phone: connection closed by VoiceLink")
        return  # The caller hung up, or VoiceLink was only checking the address.
    except TimeoutError:
        log.warning("Phone: ended by time limit, or no start message arrived")
    except (ValueError, KeyError, OSError, WebSocketException, genai.errors.APIError):
        log.exception("Phone call failed")
    try:
        await socket.close()
    except RuntimeError:
        pass  # Already closed.


async def _checks(user):
    return await asyncio.gather(asyncio.to_thread(usage.refusal, user), asyncio.to_thread(usage.name_of, user),
                                asyncio.to_thread(usage.village_of, user), asyncio.to_thread(usage.limits))


async def _call(socket, api_key, stream, user, label):
    """Contact Gemini while the database is checked, so the caller hears Kaka sooner."""
    trace = Trace("phone")
    trace.step("connecting to Gemini")
    checks = asyncio.create_task(_checks(user))
    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
    config = live_config(Memory())
    config["system_instruction"] += PHONE_NOTE
    async with client.aio as sdk:
        async with sdk.live.connect(model="gemini-4-live", config=config) as session:
            trace.step("Gemini connected")
            try:
                refused, name, village, rules = await asyncio.wait_for(asyncio.shield(checks), CHECK_SECONDS)
            except TimeoutError:
                # A slow database must not leave the farmer listening to silence.
                trace.step("database too slow, carrying on", waited=CHECK_SECONDS)
                refused, name, village, rules = None, None, None, usage.DEFAULTS
            if refused:
                trace.end("refused by limits or block")
                return
            trace.step("ready")
            record = usage.CallLog(user, label, "phone")
            saving = asyncio.create_task(asyncio.to_thread(record.save))
            try:
                async with asyncio.timeout(rules["max_call_minutes"] * 60):
                    await _talk(socket, session, stream, record, name, village, trace)
            except TimeoutError:
                trace.reason = "reached the time limit"
                raise
            except WebSocketDisconnect:
                raise
            except Exception as error:
                trace.reason = plain_reason(error)
                raise
            finally:
                record.record["ended_because"] = trace.end()
                record.record["voice_after"] = trace.marks.get("kaka first voice")
                await asyncio.shield(saving)
                await asyncio.shield(asyncio.to_thread(record.finish))


async def _message(socket):
    """The next JSON event from VoiceLink. Anything unreadable becomes an empty event."""
    try:
        message = json.loads(await socket.receive_text())
    except (ValueError, KeyError):
        return {}
    return message if isinstance(message, dict) else {}


async def _wait_for_start(socket):
    while True:
        message = await _message(socket)
        log.warning("Phone: received %r with fields %s before start", message.get("event"), sorted(message))
        if message.get("event") == "stop":
            return None, None
        if message.get("event") != "start":
            continue
        start = message.get("start") or {}
        stream = message.get("stream_sid") or start.get("stream_sid") or start.get("streamSid")
        media = start.get("media_format") or {}
        encoding = str(media.get("encoding", "audio/alaw")).lower().removeprefix("audio/")
        if encoding not in ("alaw", "pcma") or str(media.get("sample_rate", 8000)) != "8000":
            log.error("Unsupported phone audio: %r", media)
            return None, None
        # My own tests use the stream id TEST1; a real call has VoiceLink's id.
        log.warning("Phone: call started, audio %r, stream id %s", media, str(stream)[:6] if stream else "MISSING")
        return (str(stream) if stream else None), start.get("from")


async def _talk(socket, session, stream, record, name, village, trace):
    # What is known arrives after the instructions were set, so it is given with the greeting.
    memory = Memory(name=name, place=village)
    await _say(session, _opening(memory, False, RECORDED))
    tasks = [asyncio.create_task(_from_caller(socket, session)),
             asyncio.create_task(_to_caller(socket, session, memory, stream, record, trace))]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def _from_caller(socket, session):
    converter, waiting, heard = FromPhone(), bytearray(), False
    while True:
        message = await _message(socket)
        if message.get("event") == "stop":
            return
        media = message.get("media")
        if message.get("event") != "media" or not isinstance(media, dict):
            continue
        if media.get("track") not in (None, "inbound"):
            continue  # Our own voice echoed back.
        try:
            waiting += base64.b64decode(media.get("payload") or "", validate=True)
        except (binascii.Error, TypeError):
            continue
        if waiting and not heard:
            heard = True
            log.warning("Phone: receiving the caller's audio")
        if len(waiting) >= 320:  # Pass on 40 ms at a time.
            await session.send_realtime_input(
                audio=types.Blob(data=converter.convert(bytes(waiting)), mime_type="audio/pcm;rate=16000"))
            waiting.clear()


async def _send(socket, stream, event, **fields):
    await socket.send_text(json.dumps({"event": event, "stream_sid": stream, "streamSid": stream, **fields}))


async def _to_caller(socket, session, memory, stream, record, trace):
    converter, waiting, sent = ToPhone(), bytearray(), False

    async def play(everything=False):
        # Whole 20 ms frames; the remainder waits unless the sentence is over.
        size = len(waiting) if everything else len(waiting) - len(waiting) % 160
        if size:
            payload = base64.b64encode(bytes(waiting[:size])).decode("ascii")
            del waiting[:size]
            await _send(socket, stream, "media", media={"payload": payload})
            nonlocal sent
            if not sent:
                sent = True
                log.warning("Phone: sending Kaka's voice")

    said, heard, allowed, corrected, days, state = "", "", set(), False, {}, {}
    while True:
        received = False
        async for message in session.receive():
            received = True
            if message.data:
                trace.first("kaka first voice")
                waiting.extend(converter.convert(message.data))
                await play()
            content = message.server_content
            if content and content.interrupted:
                waiting.clear()
                await _send(socket, stream, "clear")
            if content and content.input_transcription:
                trace.first("farmer first words")
                heard += content.input_transcription.text or ""
                record.words.add("farmer", content.input_transcription.text)
            if content and content.output_transcription:
                said += content.output_transcription.text or ""
                record.words.add("kaka", content.output_transcription.text)
            if content and content.turn_complete:
                await play(everything=True)
                # A caller has no screen, so a wrong figure must be corrected aloud.
                allowed.update(spoken_numbers(heard))
                road = (memory.distances or {}).values()
                wrong = unsupported(said, allowed) + wrong_distances(said, road) if said else []
                claims = wrong_claims(said, days, memory.distances is not None) if said else []
                record.turn(said, wrong or claims)
                if memory.place is None:
                    await _remind_once(session, said, state)
                if wrong or claims:
                    log.warning("Phone: Kaka said things not in the data: %s %s", wrong, claims)
                    if not corrected:
                        await _say(session, correction(wrong) if wrong else claim_correction(claims))
                corrected = bool(wrong or claims) and not corrected
                said = heard = ""
                # Save now: the server may be stopped before the call's final save.
                record.save_soon()
            if message.tool_call:
                responses = []
                for call in message.tool_call.function_calls or []:
                    result = jsonable_encoder(await asyncio.to_thread(run_tool, memory, call.name, call.args))
                    record.lookup(memory, result)
                    collect(result, allowed)
                    note_days(result, days)
                    collect(call.args or {}, allowed)
                    responses.append(types.FunctionResponse(id=call.id, name=call.name, response=result))
                await session.send_tool_response(function_responses=responses)
        if not received:
            raise OSError("Gemini closed the call")
