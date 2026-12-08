"""One continuous voice call: browser mic -> Gemini Live -> browser speaker."""
import asyncio
import json
import logging
import os
import re
from time import monotonic
from urllib.parse import urlsplit

from fastapi import WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from google import genai
from google.genai import types
from websockets.exceptions import WebSocketException

from . import market, store, usage
from .kaka import VOICE_CONFIG, VOICE_STYLE
from .lookup import LOOKUP_TOOL, NAME_TOOL, run_tool
from .numbers import (claim_correction, collect, correction, note_days, spoken_numbers, unsupported,
                      wrong_claims, wrong_distances)
from .prompts import GREETING, call_instruction
from .sessions import SESSION_SECONDS, find_conversation
from .trace import Trace, plain_reason

log = logging.getLogger(__name__)
CHECK_SECONDS = 2.0
BUSY = "अभी बहुत लोग काका से बात कर रहे हैं। एक मिनट बाद फिर दबाएँ।"
# Kaka speaks in Devanagari, so Latin text in his captions is the model's working notes.
NOTES = re.compile(r"[A-Za-z_`][A-Za-z0-9_`'\"():,./\- ]*")


async def serve_call(socket: WebSocket):
    origin = socket.headers.get("origin")
    if origin and urlsplit(origin).netloc != socket.headers.get("host"):
        await socket.close(code=1008)
        return
    await socket.accept()
    # "; wv)" marks Android's WebView, which is our app.
    trace = Trace("app" if "; wv)" in socket.headers.get("user-agent", "") else "web")
    trace.step("connected")
    try:
        start = json.loads(await asyncio.wait_for(socket.receive_text(), timeout=5))
        token = start["session"]
        conversation = await asyncio.to_thread(find_conversation, token)
        rate = int(start["sample_rate"])
        key = os.getenv("GEMINI_API_KEY", "").strip()
        if not key or conversation is None or conversation.lock.locked() or not 8000 <= rate <= 96000:
            trace.end("no Gemini key" if not key else "session expired" if conversation is None
                      else "this session is already on a call" if conversation.lock.locked() else "bad audio rate")
            await _fail(socket, expired=conversation is None)
            return
        user, label = usage.device_user(start.get("device"))
        checks = asyncio.gather(asyncio.to_thread(usage.refusal, user), asyncio.to_thread(usage.name_of, user),
                                asyncio.to_thread(usage.village_of, user), asyncio.to_thread(usage.limits))
        try:
            reason, known, village, rules = await asyncio.wait_for(asyncio.shield(checks), CHECK_SECONDS)
            trace.step("database checks done")
        except TimeoutError:
            # A slow database must not keep the farmer waiting.
            reason, known, village, rules = None, None, None, usage.DEFAULTS
            trace.step("database too slow, carrying on", waited=CHECK_SECONDS)
        if reason:
            trace.end("refused by limits or block")
            await socket.send_json({"type": "error", "expired": True, "message": reason})
            await socket.close()
            return
        # A returning farmer is greeted by name.
        conversation.memory.name = conversation.memory.name or known
        if village and not conversation.memory.place:
            conversation.memory.set_place(village)
        record = usage.CallLog(user, label, trace.channel)
        trace.step("call record", record=record.id[:6])
        saving = asyncio.create_task(asyncio.to_thread(record.save))
        await socket.send_json({"type": "call", "id": record.id})
        longest = rules["max_call_minutes"] * 60
        failed = False
        async with conversation.lock:
            try:
                async with asyncio.timeout(longest):
                    await _run(socket, key, token, conversation.memory, rate, record, trace)
            except WebSocketDisconnect:
                raise
            except TimeoutError:
                trace.reason = "reached the time limit"
                raise
            except Exception as error:
                failed = True
                trace.reason = plain_reason(error)
                raise
            finally:
                record.record["ended_because"] = trace.end()
                record.record["voice_after"] = trace.marks.get("kaka first voice")
                conversation.expires = monotonic() + SESSION_SECONDS
                await asyncio.shield(saving)
                await asyncio.shield(asyncio.to_thread(record.finish, failed))
    except WebSocketDisconnect:
        if trace.reason is None:
            trace.end()
        return
    except (ValueError, KeyError, TypeError, TimeoutError, OSError, WebSocketException,
            genai.errors.APIError) as error:
        log.exception("Call %s failed", trace.id)
        if trace.reason is None:
            trace.end(plain_reason(error))
        busy = "quota" in str(error).lower()
        await _fail(socket, message=BUSY if busy else None)


async def _fail(socket, expired=False, message=None):
    try:
        await socket.send_json({"type": "error", "expired": expired,
                                "message": message or "काका से संपर्क टूट गया। माइक दबाकर फिर शुरू करें।"})
        await socket.close()
    except (RuntimeError, WebSocketDisconnect):
        pass  # The browser has already gone.


# The app and website have a screen. Telephone calls never get this.
SCREEN_NOTE = """
The farmer's screen shows a table of mandi names and prices after each mandi_lookup. If they ask you
to write it down, show it, or make a table or list, call mandi_lookup again for that crop so the table
appears, and say briefly in their dialect that it is written on the screen below. Never say you cannot
write or show it."""


def live_config(memory):
    return {
        "response_modalities": ["AUDIO"],
        "speech_config": VOICE_CONFIG,
        "system_instruction": call_instruction(memory.facts()) + "\nHow you sound: " + VOICE_STYLE,
        "tools": [{"function_declarations": [LOOKUP_TOOL, NAME_TOOL]}],
        "input_audio_transcription": {"language_codes": ["hi-IN"]},
        "output_audio_transcription": {},
        "realtime_input_config": {"automatic_activity_detection": {
            "start_of_speech_sensitivity": "START_SENSITIVITY_LOW", "prefix_padding_ms": 300,
            "silence_duration_ms": 600}},
    }


async def _run(socket, key, token, memory, rate, record, trace):
    """Keep the browser connected, renewing the Gemini session whenever it ends."""
    client = genai.Client(api_key=key, http_options={"api_version": "v1beta"})
    state = {"handle": None, "failures": 0, "token": token, "record": record, "trace": trace}
    connected = False
    async with client.aio as sdk:
        while True:
            config = {**live_config(memory),
                      "system_instruction": live_config(memory)["system_instruction"] + SCREEN_NOTE,
                      # Lets a call run past Gemini's time and length limits.
                      "session_resumption": {"handle": state["handle"]},
                      "context_window_compression": {"sliding_window": {}}}
            try:
                trace.step("connecting to Gemini")
                async with sdk.live.connect(model="gemini-4-live", config=config) as session:
                    trace.step("Gemini connected")
                    if state["handle"] is None:
                        await _say(session, _opening(memory, connected))
                    connected = True
                    await _relay(socket, session, memory, rate, state)
            except (OSError, WebSocketException, genai.errors.APIError) as error:
                trace.step("Gemini problem", reason=f"'{plain_reason(error)}'", attempt=state["failures"] + 1)
                state["failures"] += 1
                if not connected or state["failures"] > 3:
                    raise
                log.warning("Gemini session dropped; reconnecting", exc_info=True)
                if state["failures"] > 1:
                    state["handle"] = None  # The saved session may be what is failing.
                await asyncio.sleep(state["failures"])


# For telephone callers only: the app and website show this in writing.
RECORDED = " फिर एक छोटी लाइन में जरूर बताइए: 'ई बातचीत लिखि के रखी जात है।'"


def _opening(memory, reconnected, notice=""):
    """What to say first, including what is already known so that it is not asked again."""
    known = "".join(f" {label}: {value}।" for label, value in (("नाम", memory.name), ("गाँव", memory.place)) if value)
    known = f" किसान के बारे मा पहिले से पता है:{known} ई दोबारा मत पूछिए।" if known else ""
    if memory.place:
        known += (f" ई जगह ऊ पहिले बताए रहे। पहिली बार इस जगह से दूरी या मंडी बताते समय साफ कहिए "
                  f"'पिछली बार आप {memory.place} बताए रहे', ताकि गलत होय तौ ऊ सुधार दें।")
    if reconnected or memory.crop:
        return f"(कॉल कट के फिर जुड़ी है। पुरानी बातें याद रखिए। बस छोटे में कहिए कि फिर जुड़ गए, आगे बताओ।{known})"
    if memory.name:
        return (f"(कॉल अभी शुरू हुई है। {memory.name} पहले भी बात कर चुके हैं। छोटे में नाम लेकर राम-राम कहिए "
                f"और पूछिए कि आज कउन फसल देखैं।{notice}{known})")
    return f"(कॉल अभी शुरू हुई है। ठीक यही बोलिए: {GREETING}{notice}{known})"


async def _relay(socket, session, memory, rate, state):
    """Pass sound both ways until the browser leaves or Gemini asks for a new session."""
    tasks = [asyncio.create_task(_from_browser(socket, session, memory, rate, state)),
             asyncio.create_task(_from_kaka(socket, session, memory, state))]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def _say(session, text):
    await session.send_client_content(
        turns=types.Content(role="user", parts=[types.Part(text=text)]), turn_complete=True)


ASKED_PLACE = re.compile("(कहाँ से|कहवाँ से|कउने गाँव|कवन गाँव|कौन गाँव|मोहल्ला या शहर)|"
                         "(जगह|गाँव)[^।?!]{0,20}(बता|बताय|बताइ|बोलत)")
DO_NOT_ASK_AGAIN = ("(नोट, इस पर कुछ मत बोलिए: आप किसान की जगह एक बार पूछ चुके हैं। अब खुद से दोबारा मत पूछिए। "
                    "वो बताएँ तो ठीक है, नहीं तो बिना जगह के जवाब दीजिए।)")


async def _remind_once(session, said, state):
    """Instructions alone did not stop repeat questions, so remind him once he has asked."""
    if not state.get("asked_place") and ASKED_PLACE.search(said):
        state["asked_place"] = True
        await session.send_client_content(
            turns=types.Content(role="user", parts=[types.Part(text=DO_NOT_ASK_AGAIN)]), turn_complete=False)


async def _from_browser(socket, session, memory, rate, state):
    while True:
        message = await socket.receive()
        if message["type"] == "websocket.disconnect":
            raise WebSocketDisconnect(message["code"])
        data = message.get("bytes")
        if data:
            state["trace"].first("microphone audio arriving")
            if len(data) % 2 or len(data) > 32768:
                raise ValueError("Invalid audio")
            await session.send_realtime_input(audio=types.Blob(data=data, mime_type=f"audio/pcm;rate={rate}"))
        else:
            longitude, latitude = (float(value) for value in json.loads(message["text"])["location"])
            memory.set_place("साझा की गई लोकेशन", (longitude, latitude))
            # Tell the farmer at once whether the location was understood.
            await socket.send_json(await asyncio.to_thread(_located, memory))
            state["record"].record["village"] = "साझा की गई लोकेशन"
            await asyncio.to_thread(state["record"].save)
            await asyncio.to_thread(store.save, state["token"], memory)
            await _say(session, "(किसान ने अपनी लोकेशन साझा कर दी है। अब आगे बढ़िए।)")


def _located(memory):
    """What to show after a location is shared: the nearest mandi, or that the area is not covered."""
    longitude, latitude = memory.origin
    if not (79.9 <= longitude <= 81.8 and 26 <= latitude <= 28.1):
        return {"type": "location", "covered": False}
    try:
        memory.distances = market.road_distances(memory.origin)
    except market.FeedUnavailable:
        return {"type": "location", "covered": True}
    if not memory.distances:
        return {"type": "location", "covered": True}
    nearest = min(memory.distances, key=memory.distances.get)
    return {"type": "location", "covered": True, "mandi": market.MARKETS[nearest].hindi,
            "km": round(memory.distances[nearest])}


async def _from_kaka(socket, session, memory, state):
    leaving = speaking = False
    allowed, said, heard, corrected, days = set(), "", "", False, {}
    while True:
        # receive() ends after each of Kaka's turns, so ask again for the next one.
        received = False
        async for message in session.receive():
            received = True
            update = message.session_resumption_update
            if update and update.resumable and update.new_handle:
                state["handle"] = update.new_handle
            if message.go_away:
                leaving = True  # Gemini will close soon; change over between sentences.
            if message.data:
                state["trace"].first("kaka first voice")
                speaking = True
                await socket.send_bytes(message.data)
            content = message.server_content
            if content:
                if content.interrupted:
                    await socket.send_json({"type": "interrupted"})
                for speaker, part in (("farmer", content.input_transcription),
                                      ("kaka", content.output_transcription)):
                    text = part.text if part else None
                    if text and speaker == "kaka" and NOTES.search(text):
                        log.warning("Removed non-Devanagari text from Kaka's reply: %r", text)
                        text = NOTES.sub(lambda match: match[0] if "MANAS" in match[0] else "", text)
                    if text:
                        state["record"].words.add(speaker, text)
                        if speaker == "kaka":
                            said += text
                        else:
                            state["trace"].first("farmer first words")
                            heard += text
                        await socket.send_json({"type": "text", "speaker": speaker, "text": text})
                if content.turn_complete:
                    speaking, state["failures"] = False, 0
                    # Check every amount Kaka said against the data and the farmer's own figures.
                    allowed.update(spoken_numbers(heard))
                    road = (memory.distances or {}).values()
                    wrong = unsupported(said, allowed) + wrong_distances(said, road) if said else []
                    if wrong:
                        log.warning("Kaka said amounts not in the data: %s", wrong)
                        await socket.send_json({"type": "mismatch", "numbers": wrong})
                    claims = wrong_claims(said, days, memory.distances is not None) if said else []
                    state["record"].turn(said, wrong or claims)
                    if memory.place is None:
                        await _remind_once(session, said, state)
                    # Correct once; never loop on the correction itself.
                    if claims:
                        log.warning("Kaka made unsupported claims: %s", claims)
                    if (wrong or claims) and not corrected:
                        await _say(session, correction(wrong) if wrong else claim_correction(claims))
                    corrected = bool(wrong or claims) and not corrected
                    state["record"].save_soon()
                    said, heard = "", ""
                    await socket.send_json({"type": "turn_complete"})
            if message.tool_call:
                responses = []
                for call in message.tool_call.function_calls or []:
                    started = monotonic()
                    result = jsonable_encoder(await asyncio.to_thread(run_tool, memory, call.name, call.args))
                    state["trace"].step("tool", tool=call.name,status=result.get("status"),
                                        took=f"{monotonic() - started:.1f}s")
                    state["record"].lookup(memory, result)
                    collect(result, allowed)
                    note_days(result, days)
                    collect(call.args or {}, allowed)
                    if "rows" in result:
                        await socket.send_json({"type": "comparison", "result": result})
                    responses.append(types.FunctionResponse(id=call.id, name=call.name, response=result))
                await session.send_tool_response(function_responses=responses)
                await asyncio.to_thread(store.save, state["token"], memory)
            if leaving and not speaking and not message.tool_call:
                return
        if not received:
            raise OSError("Gemini closed the call")
