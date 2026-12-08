import asyncio
import json
from urllib.parse import urlsplit

from fastapi import HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from .sessions import run_greeting, run_live_turn


async def serve_greeting(socket: WebSocket):
    origin = socket.headers.get("origin")
    if origin and urlsplit(origin).netloc != socket.headers.get("host"):
        await socket.close(code=1008)
        return
    await socket.accept()
    try:
        token = await asyncio.wait_for(socket.receive_text(), timeout=5)
        await run_greeting(token, socket.send_bytes)
        await socket.close()
    except WebSocketDisconnect:
        return
    except (HTTPException, TimeoutError):
        await socket.close(code=1011)


class StreamStart(BaseModel):
    session: str = Field(min_length=16, max_length=64)
    stream_audio: bool = False
    sample_rate: int = Field(strict=True, ge=8000, le=96000)


async def _frames(socket, sample_rate):
    received = 0
    while True:
        message = await socket.receive()
        if message["type"] == "websocket.disconnect":
            raise WebSocketDisconnect(message["code"])
        data = message.get("bytes")
        if data:
            received += len(data)
            if len(data) % 2 or len(data) > 32768 or received > sample_rate * 21 * 2:
                raise ValueError("Invalid audio stream")
            yield data
        elif message.get("text") == "end" and received:
            return
        else:
            raise ValueError("Unexpected audio stream message")


async def serve_transcript(socket: WebSocket):
    origin = socket.headers.get("origin")
    if origin and urlsplit(origin).netloc != socket.headers.get("host"):
        await socket.close(code=1008)
        return

    await socket.accept()

    async def transcript(text, interim):
        await socket.send_json({"type": "transcript", "text": text, "interim": interim})

    async def reply_text(result):
        await socket.send_json({"type": "reply_text", "result": result})

    try:
        raw = await asyncio.wait_for(socket.receive_text(), timeout=5)
        if len(raw) > 256:
            raise ValueError("Invalid stream setup")
        start = StreamStart.model_validate(json.loads(raw))
        result = await run_live_turn(start.session, _frames(socket, start.sample_rate),
                                     start.sample_rate, transcript, reply_text,
                                     socket.send_bytes if start.stream_audio else None)
        await socket.send_json({"type": "reply", "result": result})
    except WebSocketDisconnect:
        return
    except HTTPException as error:
        await socket.send_json({"type": "error", "message": error.detail, "closed": error.status_code == 409})
    except (ValueError, TimeoutError, KeyError):
        await socket.send_json({"type": "error", "message": "आवाज़ ठीक नहीं मिली। फिर से बोलिए।"})
    await socket.close()
