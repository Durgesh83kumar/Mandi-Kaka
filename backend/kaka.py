import asyncio
import base64
import binascii
import io
import os
import re
import wave
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from google import genai
from google.genai import types
from httpx import AsyncClient, HTTPError
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from websockets.exceptions import WebSocketException

from . import market
from .catalog import CROP_NAMES
from .decision import evaluate
from .prompts import ADVICE_TOOL, GREETING, instruction
from .replies import say


class VoiceUnavailable(Exception):
    pass


# Algenib is a gravelly male voice. Others to try: Orus, Charon.
VOICE_NAME = "Algenib"
VOICE_CONFIG = {"language_code": "hi-IN",
                "voice_config": {"prebuilt_voice_config": {"voice_name": VOICE_NAME}}}
VOICE_STYLE = ("A village elder from Awadh, a man of about sixty. Deep, chesty, relaxed and warm voice. "
               "Talk as if sitting with a neighbour on a charpoy, never like a newsreader or announcer. "
               "Use the rural rhythm and vowel sounds of the dialect, unhurried, with short natural pauses. "
               "Say amounts and mandi names clearly.")


class TurnInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    text: str | None = Field(default=None, min_length=1, max_length=600)
    audio: str | None = Field(default=None, min_length=1, max_length=1_100_000)
    location: tuple[float, float] | None = None

    @model_validator(mode="after")
    def check_input(self):
        if bool(self.text) == bool(self.audio):
            raise ValueError("Provide exactly one text or audio message")
        if self.location is not None:
            longitude, latitude = self.location
            if not (-180 <= longitude <= 180 and -90 <= latitude <= 90):
                raise ValueError("Invalid longitude or latitude")
        return self


class FreightQuote(BaseModel):
    market_id: int
    total_inr: Decimal = Field(ge=0, le=1_000_000, decimal_places=2)


class AdviceInput(BaseModel):
    intent: Literal["prices", "compare", "wait", "continue", "conversation", "redirect", "unsupported_crop", "clarify_sale"]
    crop: Literal["Potato", "Wheat", "Tomato", "Paddy (Common)", "Onion"] | None = None
    quantity_quintals: Decimal | None = Field(default=None, gt=0, le=10_000, decimal_places=3)
    place: str | None = Field(default=None, min_length=2, max_length=100)
    language: Literal["awadhi", "bhojpuri", "hindi"] | None = None
    freight_quotes: list[FreightQuote] = Field(default_factory=list, max_length=10)


@dataclass
class Memory:
    language: str = "awadhi"
    name: str | None = None
    awaiting_quantity: bool = False
    intent: str | None = None
    crop: str | None = None
    quantity: Decimal | None = None
    place: str | None = None
    origin: tuple[float, float] | None = None
    distances: dict[int, float] | None = None
    freight: dict[int, Decimal] = field(default_factory=dict)
    recent: list[dict] = field(default_factory=list)

    def set_place(self, place, origin=None):
        if self.place != place or self.origin != origin:
            self.place, self.origin = place, origin
            self.distances = None
            self.freight.clear()

    def facts(self):
        return {"farmer_name": self.name, "language": self.language, "active_intent": self.intent, "crop": self.crop, "place": self.place,
                "quantity_quintals": str(self.quantity) if self.quantity is not None else None,
                "freight_quotes": {str(key): str(amount) for key, amount in self.freight.items()}}


def advice(memory, raw):
    try:
        update = AdviceInput.model_validate(raw)
    except ValidationError:
        return {"status": "invalid_details", "forecast_available": False}

    if update.language:
        memory.language = update.language
    if update.crop:
        memory.crop = update.crop
    if update.quantity_quintals is not None:
        memory.quantity = update.quantity_quintals
    if update.place and (not memory.place or update.place.casefold() != memory.place.casefold()):
        memory.set_place(update.place)
    for quote in update.freight_quotes:
        if quote.market_id in market.MARKETS:
            memory.freight[quote.market_id] = quote.total_inr

    if update.intent in ("conversation", "redirect", "clarify_sale"):
        return {"status": update.intent, "language": memory.language}
    if update.intent == "unsupported_crop":
        memory.crop = None
        return {"status": "unsupported_crop", "forecast_available": False}
    if update.intent == "continue" or (update.intent == "prices" and memory.intent in ("wait", "compare")
                                        and (update.quantity_quintals is not None or update.freight_quotes)):
        intent = memory.intent or "compare"
    else:
        intent = update.intent
    memory.intent = intent
    if not memory.crop:
        return {"status": "needs_crop", "forecast_available": False}
    if intent != "prices" and memory.quantity is None:
        return {"status": "needs_quantity", "crop": CROP_NAMES[memory.crop], "forecast_available": False}
    if not memory.place:
        return {"status": "needs_location", "forecast_available": False}
    try:
        if memory.origin is None:
            memory.origin = market.resolve_place(memory.place)
        if memory.origin is None:
            return {"status": "needs_clearer_location", "forecast_available": False}
        longitude, latitude = memory.origin
        if not (79.9 <= longitude <= 81.8 and 26 <= latitude <= 28.1):
            return {"status": "outside_lucknow_pilot", "forecast_available": False}
        if memory.distances is None:
            memory.distances = market.road_distances(memory.origin)
    except market.FeedUnavailable:
        return {"status": "routing_unavailable", "forecast_available": False}
    if not memory.distances:
        return {"status": "routing_unavailable", "forecast_available": False}
    return evaluate(memory.crop, memory.quantity, memory.distances, memory.freight, intent)


def decode_recording(encoded):
    try:
        with wave.open(io.BytesIO(base64.b64decode(encoded, validate=True)), "rb") as sound:
            sample_rate = sound.getframerate()
            frames = sound.getnframes()
            if (sound.getnchannels() != 1 or sound.getsampwidth() != 2 or sample_rate != 16000
                    or not 0 < frames <= sample_rate * 21):
                raise ValueError("Use up to 21 seconds of mono 16 kHz PCM WAV")
            pcm = sound.readframes(frames)
            if len(pcm) != frames * 2:
                raise ValueError("Incomplete recording")
            return pcm
    except (binascii.Error, EOFError, wave.Error) as error:
        raise ValueError("Invalid WAV recording") from error


async def speak(key, text, language):
    dialect = {"hindi": "Hindi", "awadhi": "gentle Awadhi", "bhojpuri": "gentle Bhojpuri"}[language]
    payload = {
        "store": False,
        "input": [{"type": "user_input", "content": [{"type": "text", "text": text,
                   "annotations": [{"type": "speech_metadata",
                                    "style": f"{VOICE_STYLE} Speak in {dialect}."}]}]}],
        "response_format": {"type": "audio", "mime_type": "audio/wav"},
        "generation_config": {"speech_config": [{"voice": VOICE_NAME}]},
    }
    try:
        async with AsyncClient(timeout=16) as client:
            for model in ("gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts"):
                response = await client.post("https://generativelanguage.googleapis.com/v1beta/interactions",
                                             headers={"x-goog-api-key": key}, json={**payload, "model": model})
                if response.status_code != 429:
                    break
            response.raise_for_status()
        return next(part["data"] for step in response.json()["steps"] if step["type"] == "model_output"
                    for part in step["content"] if part["type"] == "audio")
    except (HTTPError, KeyError, ValueError, TypeError, StopIteration):
        return None


async def read_aloud(line, on_audio=None):
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise VoiceUnavailable
    config = {"response_modalities": ["AUDIO"], "speech_config": VOICE_CONFIG,
              "system_instruction": "Read only the supplied line verbatim in its dialect, including every number. "
                                    + VOICE_STYLE}
    pcm = bytearray()
    try:
        client = genai.Client(api_key=key, http_options={"api_version": "v1beta"})
        async with asyncio.timeout(75), client.aio as sdk:
            async with sdk.live.connect(model="gemini-4-live", config=config) as session:
                text = await line if isinstance(line, asyncio.Future) else line
                await _send_text(session, text)
                async for message in session.receive():
                    if message.data:
                        if on_audio:
                            await on_audio(message.data)
                        else:
                            pcm.extend(message.data)
    except (TimeoutError, OSError, WebSocketException, genai.errors.APIError) as error:
        raise VoiceUnavailable from error
    if on_audio:
        return {}
    if not pcm:
        raise VoiceUnavailable

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)
    return {"audio": base64.b64encode(buffer.getvalue()).decode("ascii")}


async def greet(on_audio=None):
    return await read_aloud(GREETING, on_audio)


async def _send_text(session, text):
    await session.send_client_content(
        turns=types.Content(role="user", parts=[types.Part(text=text)]), turn_complete=True,
    )


async def _send_audio(session, frames, sample_rate):
    await session.send_realtime_input(activity_start=types.ActivityStart())
    async for packet in frames:
        await session.send_realtime_input(audio=types.Blob(data=packet, mime_type=f"audio/pcm;rate={sample_rate}"))
    await session.send_realtime_input(activity_end=types.ActivityEnd())


async def _pcm_frames(pcm):
    for start in range(0, len(pcm), 3200):
        yield pcm[start:start + 3200]


async def _read_turn(session):
    confirmed = []
    interim_text = ""
    arguments = {}
    async for message in session.receive():
        content = message.server_content
        if content:
            final = content.input_transcription
            interim = content.interim_input_transcription
            if final and final.text:
                confirmed.append(final.text.strip())
                interim_text = ""
            if interim and interim.text:
                interim_text = interim.text.strip()
        if message.tool_call:
            call = next((item for item in message.tool_call.function_calls or []
                         if item.name == "mandi_advice"), None)
            if call is not None:
                arguments = call.args or {}
                break
    return arguments, " ".join(confirmed) or interim_text


async def transcribe(frames, sample_rate, on_transcript):
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise VoiceUnavailable
    config = {
        "response_modalities": ["TEXT"],
        "input_audio_transcription": {"language_codes": ["hi-IN"], "mode": "VERBATIM"},
        "realtime_input_config": {"automatic_activity_detection": {"disabled": True}},
    }
    ending = asyncio.Event()

    async def send(session):
        await session.send_realtime_input(activity_start=types.ActivityStart())
        async for packet in frames:
            await session.send_realtime_input(audio=types.Blob(data=packet, mime_type=f"audio/pcm;rate={sample_rate}"))
        ending.set()
        await session.send_realtime_input(activity_end=types.ActivityEnd())

    async def receive(session):
        confirmed = []
        preview = ""
        async for message in session.receive():
            content = message.server_content
            if not content:
                continue
            final = content.input_transcription
            interim = content.interim_input_transcription
            if final and final.text and final.text.strip():
                confirmed.append(final.text.strip())
                preview = ""
            elif interim and interim.text:
                preview = interim.text.strip()

            text = " ".join(filter(None, [*confirmed, preview]))[:600]
            complete = content.generation_complete or content.turn_complete or (final and final.text)
            if ending.is_set() and complete:
                if text:
                    await on_transcript(text, False)
                return text
            if text and (final or interim):
                await on_transcript(text, True)
        return " ".join(filter(None, [*confirmed, preview]))[:600]

    try:
        client = genai.Client(api_key=key, http_options={"api_version": "v1beta"})
        async with asyncio.timeout(35), client.aio as sdk:
            async with sdk.live.connect(model="gemini-3.5-transcribe-live", config=config) as session:
                writing = asyncio.create_task(send(session))
                reading = asyncio.create_task(receive(session))
                try:
                    _, heard = await asyncio.gather(writing, reading)
                finally:
                    for task in (writing, reading):
                        if not task.done():
                            task.cancel()
                    await asyncio.gather(writing, reading, return_exceptions=True)
    except (TimeoutError, OSError, WebSocketException, genai.errors.APIError) as error:
        raise VoiceUnavailable from error
    return heard


async def interpret(key, turn, memory, pcm):
    if memory.awaiting_quantity and turn.text:
        quantity = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:क्विंटल)?[।?!]?", turn.text)
        if quantity:
            return {"intent": "continue", "quantity_quintals": quantity[1]}, turn.text
    # These complete questions contain all the intent information. Longer or
    # ambiguous utterances still go through the conversational model.
    if turn.text:
        question = turn.text.strip(" ?।!").casefold()
        for crop, name in CROP_NAMES.items():
            if question in (f"{name} बेचूं या रुकूं", f"{name} बेचूँ या रुकूँ"):
                return {"intent": "wait", "crop": crop}, turn.text
            if question in (f"{name} का भाव", f"{name} का भाव क्या है"):
                return {"intent": "prices", "crop": crop}, turn.text
    config = {
        "response_modalities": ["AUDIO"], "input_audio_transcription": {"language_codes": ["hi-IN"]},
        "system_instruction": instruction(memory.facts(), memory.recent), "speech_config": VOICE_CONFIG,
        "realtime_input_config": {"automatic_activity_detection": {"disabled": True}},
        "tools": [{"function_declarations": [ADVICE_TOOL]}],
    }
    try:
        client = genai.Client(api_key=key, http_options={"api_version": "v1beta"})
        async with asyncio.timeout(50), client.aio as sdk:
            async with sdk.live.connect(model="gemini-4-live", config=config) as session:
                if pcm is not None:
                    await _send_audio(session, _pcm_frames(pcm), 16000)
                else:
                    await _send_text(session, turn.text)
                return await _read_turn(session)
    except (TimeoutError, OSError, WebSocketException, genai.errors.APIError) as error:
        raise VoiceUnavailable from error


async def talk(turn, memory, pcm=None, *, on_reply=None, stream_voice=False):
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise VoiceUnavailable
    if turn.location is not None:
        memory.set_place("साझा की गई लोकेशन", turn.location)
    args, heard = await interpret(key, turn, memory, pcm)
    intent = args.get("intent")
    result = (await asyncio.to_thread(advice, memory, args)
              if intent is not None else {"status": "invalid_details"})
    spoken = say(result, memory.language, memory.intent if intent in ("continue", "prices") else intent)
    memory.awaiting_quantity = result["status"] == "needs_quantity"
    heard = turn.text or heard
    memory.recent.append({"farmer": heard[:600], "kaka": spoken[:1000]})
    memory.recent = memory.recent[-4:]
    reply = {"farmer": heard, "reply": spoken, "language": memory.language,
             "comparison": result if "rows" in result else None}
    if on_reply:
        await on_reply(reply)
    return {**reply, "audio": None if stream_voice else await speak(key, spoken, memory.language)}
