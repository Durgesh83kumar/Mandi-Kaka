import asyncio
import json

import httpx
import pytest

from app import app
from backend import sessions
from backend.live import serve_transcript
from backend.prompts import GREETING


def test_greeting_is_generated_only_for_an_active_session(monkeypatch):
    monkeypatch.setattr(sessions, "sessions", {})
    generated = []

    async def greet():
        generated.append(True)
        return {"audio": "dynamic-wav"}

    monkeypatch.setattr(sessions, "greet", greet)

    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as client:
            assert (await client.get("/")).status_code == 200
            start = (await client.post("/api/start")).json()
            assert start["greeting"] == GREETING and not generated
            headers = {"X-Kaka-Session": start["session"]}
            response = await client.post("/api/greeting", headers=headers)
            assert response.json() == {"audio": "dynamic-wav"} and generated == [True]
            await client.post("/api/end", headers=headers)
            assert (await client.post("/api/greeting", headers=headers)).status_code == 409

    asyncio.run(check())


@pytest.mark.parametrize("stream_audio", [False, True])
def test_partial_transcript_arrives_before_end_of_speech(monkeypatch, stream_audio):
    monkeypatch.setattr(sessions, "sessions", {})
    token = sessions.start_conversation()

    class Socket:
        headers = {"origin": "http://local", "host": "local"}

        def __init__(self):
            self.incoming = asyncio.Queue()
            self.sent = asyncio.Queue()
            self.closed = False

        async def accept(self):
            pass

        async def receive_text(self):
            return json.dumps({"session": token, "sample_rate": 16000, "stream_audio": stream_audio})

        async def receive(self):
            return await self.incoming.get()

        async def send_json(self, event):
            await self.sent.put(event)

        async def send_bytes(self, data):
            await self.sent.put(data)

        async def close(self):
            self.closed = True

    async def transcribe(frames, rate, on_transcript):
        assert rate == 16000
        async for packet in frames:
            assert packet == b"\x01\x00"
            await on_transcript("आलू", True)
        await on_transcript("आलू बेचूँ?", False)
        return "आलू बेचूँ?"

    async def answer(turn, memory, *, on_reply, stream_voice=False):
        assert turn.text == "आलू बेचूँ?"
        result = {"farmer": turn.text, "reply": "केतना आलू अहै?"}
        await on_reply(result)
        return {**result, "audio": None if stream_voice else "response-wav"}

    async def read_aloud(line, send):
        assert await line == "केतना आलू अहै?"
        await send(b"first chunk")

    monkeypatch.setattr(sessions, "transcribe", transcribe)
    monkeypatch.setattr(sessions, "talk", answer)
    monkeypatch.setattr(sessions, "read_aloud", read_aloud)

    async def check():
        socket = Socket()
        task = asyncio.create_task(serve_transcript(socket))
        await socket.incoming.put({"type": "websocket.receive", "bytes": b"\x01\x00"})
        partial = await asyncio.wait_for(socket.sent.get(), timeout=1)
        assert partial == {"type": "transcript", "text": "आलू", "interim": True}
        await socket.incoming.put({"type": "websocket.receive", "text": "end"})
        await asyncio.wait_for(task, timeout=1)
        assert (await socket.sent.get())["interim"] is False
        assert (await socket.sent.get())["type"] == "reply_text"
        if stream_audio:
            assert await socket.sent.get() == b"first chunk"
        assert (await socket.sent.get())["result"]["audio"] == (None if stream_audio else "response-wav")
        assert socket.closed

    asyncio.run(check())
