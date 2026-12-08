from asyncio import CancelledError, Lock, Task, create_task, gather, get_running_loop
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from secrets import token_urlsafe
from time import monotonic

from dotenv import load_dotenv
from fastapi import HTTPException

from . import store
from .kaka import Memory, TurnInput, VoiceUnavailable, decode_recording, greet, read_aloud, talk, transcribe


load_dotenv(Path(__file__).resolve().parents[1] / ".env")
SESSION_SECONDS = 30 * 60
COOKIE = "kaka_session"


@dataclass
class Conversation:
    expires: float
    memory: Memory = field(default_factory=Memory)
    lock: Lock = field(default_factory=Lock)
    task: Task | None = None


sessions: dict[str, Conversation] = {}


def remove_expired_sessions():
    now = monotonic()
    for token in [key for key, item in sessions.items() if item.expires <= now and not item.lock.locked()]:
        del sessions[token]


def start_conversation():
    remove_expired_sessions()
    if len(sessions) >= 256:
        raise HTTPException(503, "अभी काका व्यस्त हैं। थोड़ी देर में फिर कोशिश करें।")
    token = token_urlsafe(24)
    sessions[token] = Conversation(monotonic() + SESSION_SECONDS)
    store.save(token, sessions[token].memory)
    return token


def find_conversation(token):
    """This server's session, refreshed from Firestore when another server has been using it."""
    conversation = sessions.get(token)
    if conversation is not None and conversation.lock.locked():
        return conversation
    memory = store.load(token)
    if memory is not None:
        conversation = conversation or Conversation(0)
        conversation.memory, conversation.expires = memory, monotonic() + SESSION_SECONDS
        sessions[token] = conversation
    return conversation


def end_conversation(token):
    store.delete(token)
    conversation = sessions.pop(token, None)
    if conversation and conversation.task:
        conversation.task.cancel()


async def run_turn(turn: TurnInput, token: str | None, *, explicit=False):
    try:
        pcm = decode_recording(turn.audio) if turn.audio else None
    except ValueError as error:
        raise HTTPException(422, "ऑडियो ठीक नहीं मिला। फिर से रिकॉर्ड करें।") from error
    return await _use_session(token, lambda memory: talk(turn, memory, pcm), explicit=explicit)


async def run_greeting(token, on_audio=None):
    _, result = await _use_session(token, lambda _: greet(on_audio) if on_audio else greet(), explicit=True)
    return result


async def run_live_turn(token, frames, sample_rate, on_transcript, on_reply, on_audio=None):
    async def respond(memory):
        line = get_running_loop().create_future()
        voice = create_task(read_aloud(line, on_audio)) if on_audio else None
        try:
            heard = await transcribe(frames, sample_rate, on_transcript)
            if not heard:
                raise ValueError("Missing transcript")
            reply = await talk(TurnInput(text=heard), memory, on_reply=on_reply, stream_voice=bool(voice))
            if voice:
                if not line.done():
                    line.set_result(reply["reply"])
                try:
                    await voice
                except VoiceUnavailable:
                    pass  # The verified reply is still available as text.
            return reply
        finally:
            if voice:
                voice.cancel()
                await gather(voice, return_exceptions=True)

    _, result = await _use_session(token, respond, explicit=True)
    return result


async def _use_session(token, operation, *, explicit):
    remove_expired_sessions()
    created = token not in sessions
    if created:
        if explicit:
            raise HTTPException(409, "यह बातचीत खत्म हो गई। माइक दबाकर फिर शुरू करें।")
        token = start_conversation()
    conversation = sessions[token]
    if conversation.lock.locked():
        raise HTTPException(409, "काका अभी आपका पिछला सवाल सुन रहे हैं।")

    async with conversation.lock:
        updated = deepcopy(conversation.memory)
        conversation.task = create_task(operation(updated))
        try:
            result = await conversation.task
        except CancelledError:
            if token not in sessions:
                raise HTTPException(409, "बातचीत खत्म हो गई।") from None
            raise
        except VoiceUnavailable as error:
            if created:
                sessions.pop(token, None)
            raise HTTPException(503, "अभी काका से संपर्क नहीं हो पाया। फिर से कोशिश करें।") from error
        finally:
            conversation.task = None
        if token not in sessions:
            raise HTTPException(409, "बातचीत खत्म हो गई।")
        conversation.memory = updated
        conversation.expires = monotonic() + SESSION_SECONDS
    return token, result
