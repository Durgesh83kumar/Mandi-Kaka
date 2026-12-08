import asyncio
import json
import re
import wave
from pathlib import Path

import httpx
import pytest
from google import genai
from google.genai import types
from websockets.exceptions import WebSocketException

from backend import kaka


TESTS_DIR = Path(__file__).resolve().parent
MODEL = "gemini-4-live"


def test_reply_speech_falls_back_when_the_primary_model_is_rate_limited(monkeypatch):
    requested_models = []

    def reply(request):
        payload = json.loads(request.content)
        requested_models.append(payload["model"])
        assert payload["generation_config"]["speech_config"] == [{"voice": "Algenib"}]
        if len(requested_models) == 1:
            return httpx.Response(429)
        return httpx.Response(200, json={"steps": [
            {"type": "model_output", "content": [{"type": "audio", "data": "test-audio"}]},
        ]})

    monkeypatch.setattr(kaka, "AsyncClient", lambda **options: httpx.AsyncClient(
        transport=httpx.MockTransport(reply), **options,
    ))
    assert asyncio.run(kaka.speak("fixture-key", "राम-राम!", "awadhi")) == "test-audio"
    assert requested_models == ["gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts"]


async def voice_turn(api_key, audio, sample_rate):
    config = types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(disabled=True)
        ),
        system_instruction=(
            "You are Mandi Kaka, a friendly voice advisor for farmers. "
            "Reply in one short Hindi sentence. Ask for crop quantity and location "
            "when needed. You have no verified market prices in this voice test."
        ),
    )
    input_text, output_text, output_audio = [], [], bytearray()
    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
    async with client.aio as async_client:
        async with async_client.live.connect(model=MODEL, config=config) as session:
            await session.send_realtime_input(activity_start=types.ActivityStart())
            chunk_size = max(1, sample_rate // 10) * 2
            for offset in range(0, len(audio), chunk_size):
                await session.send_realtime_input(audio=types.Blob(
                    data=audio[offset:offset + chunk_size],
                    mime_type=f"audio/pcm;rate={sample_rate}",
                ))
            await session.send_realtime_input(activity_end=types.ActivityEnd())

            async for message in session.receive():
                content = message.server_content
                if content is None:
                    continue
                if content.input_transcription:
                    input_text.append(content.input_transcription.text or "")
                if content.output_transcription:
                    output_text.append(content.output_transcription.text or "")
                if content.model_turn:
                    for part in content.model_turn.parts or []:
                        if part.inline_data and part.inline_data.data:
                            output_audio.extend(part.inline_data.data)

    return "".join(input_text), "".join(output_text), output_audio


def test_gemini_4_live_hindi_turn(setting):
    key = setting("GEMINI_API_KEY")
    recording = TESTS_DIR / "hindi_question.wav"
    if not recording.is_file():
        pytest.skip("Save a Hindi recording as tests/hindi_question.wav")
    with wave.open(str(recording), "rb") as sound:
        assert sound.getnchannels() == 1 and sound.getsampwidth() == 2, (
            "Use a mono 16-bit PCM WAV"
        )
        sample_rate = sound.getframerate()
        frames = sound.getnframes()
        assert 0 < frames <= sample_rate * 15, "Use a recording up to 15 seconds"
        audio = sound.readframes(frames)

    try:
        question, reply, pcm = asyncio.run(asyncio.wait_for(
            voice_turn(key, audio, sample_rate), timeout=45,
        ))
    except (OSError, TimeoutError, WebSocketException, genai.errors.APIError) as error:
        status = getattr(error, "code", None)
        status_hint = f" ({status})" if status is not None else ""
        pytest.fail(f"{MODEL} session failed: {type(error).__name__}{status_hint}", pytrace=False)

    print(f"Farmer: {question}\nKaka: {reply}")
    assert pcm and len(pcm) % 2 == 0, "Gemini did not return playable PCM audio"
    with wave.open(str(TESTS_DIR / "kaka_reply.wav"), "wb") as sound:
        sound.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        sound.writeframes(pcm)
    print("Listen to tests/kaka_reply.wav to verify clarity and pronunciation.")
    assert re.search(r"आल[ूु]|aaloo|aloo|aalu|alu", question, re.IGNORECASE)
    assert re.search(r"बेच|bech", question, re.IGNORECASE)
    assert re.search(r"रुक|ruk", question, re.IGNORECASE)
    assert re.search(r"[\u0904-\u0939]|\b(aap|kitne|kitna|mandi|aloo|aaloo)\b", reply, re.IGNORECASE), (
        "Expected a Hindi reply transcript"
    )
