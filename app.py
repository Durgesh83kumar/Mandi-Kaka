import mimetypes
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from threading import Event, Thread

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from backend import market, usage
from backend.admin import router as admin_router
from backend.catalog import CROP_NAMES
from backend.call import serve_call
from backend.decision import HISTORY_DAYS
from backend.kaka import TurnInput
from backend.live import serve_greeting, serve_transcript
from backend.phone import serve_phone
from backend.prompts import GREETING
from backend.rates import rates
from backend.trace import log as trace_log
from backend.sessions import COOKIE, SESSION_SECONDS, end_conversation, run_greeting, run_turn, start_conversation


ROOT = Path(__file__).resolve().parent

# The Windows registry can map .js to text/plain, which browsers reject for module scripts.
mimetypes.add_type("text/javascript", ".js")


def keep_prices_ready(stop):
    """Fetch prices in the background so that a farmer's question does not wait for them."""
    usage.refusal("warm-up")  # Opens the database connection and counts today's calls ahead of the first caller.
    while True:
        for age in range(HISTORY_DAYS):
            if stop.is_set():
                return
            try:
                market.daily_prices(market.india_today() - timedelta(days=age))
            except market.FeedUnavailable:
                pass  # Tried again on the next round.
        if stop.wait(market.RECENT_SECONDS):
            return


@asynccontextmanager
async def lifespan(_):
    stop = Event()
    Thread(target=keep_prices_ready, args=(stop,), daemon=True).start()
    yield
    stop.set()


app = FastAPI(title="Mandi Kaka", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
templates = Jinja2Templates(directory=ROOT / "templates")


@app.get("/privacy", response_class=HTMLResponse)
def privacy(request: Request):
    return templates.TemplateResponse(request=request, name="privacy.html")


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(request=request, name="index.html", context={"greeting": GREETING},
                                      headers={"Cache-Control": "no-store"})


class Feedback(BaseModel):
    call: str
    device: str
    value: str


class ClientProblem(BaseModel):
    problem: str
    seconds: float = 0
    call: str = ""


PROBLEMS = {"no_voice_in_time": "no voice from Kaka within 20 s", "mic_denied": "microphone permission refused",
            "mic_failed": "microphone could not start", "start_failed": "could not reach the server",
            "socket_closed": "connection closed unexpectedly", "unsupported": "browser cannot record"}


@app.post("/api/problem", status_code=204)
def client_problem(body: ClientProblem):
    reason = PROBLEMS.get(body.problem)
    if reason:
        call = body.call[:6] if body.call.isalnum() else ""
        trace_log.warning("Call %s [phone screen] PROBLEM '%s' after=%.1fs", call or "?", reason,
                          min(max(body.seconds, 0), 3600))
    return Response(status_code=204)


@app.post("/api/feedback", status_code=204)
def call_feedback(body: Feedback):
    if not usage.feedback(body.call, usage.device_user(body.device)[0], body.value):
        raise HTTPException(404, "No such call")
    return Response(status_code=204)


app.include_router(admin_router)


@app.get("/api/rates")
def mandi_rates(crop: str = "Potato"):
    if crop not in CROP_NAMES:
        raise HTTPException(404, "यह फसल उपलब्ध नहीं है।")
    return rates(crop)


@app.post("/api/turn")
async def conversation(turn: TurnInput, request: Request, response: Response):
    explicit = request.headers.get("X-Kaka-Session")
    token = explicit if explicit is not None else request.cookies.get(COOKIE)
    token, reply = await run_turn(turn, token, explicit=explicit is not None)
    if explicit is None:
        response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                            secure=request.url.scheme == "https", samesite="strict")
    response.headers["Cache-Control"] = "no-store"
    return reply


@app.post("/api/start", status_code=201)
def start(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return {"session": start_conversation(), "greeting": GREETING}


@app.post("/api/greeting")
async def greeting(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return await run_greeting(request.headers.get("X-Kaka-Session"))


# VoiceLink connects here. The last part of the address is the secret PHONE_KEY.
@app.websocket("/api/phone/{key}")
async def phone(socket: WebSocket, key: str):
    await serve_phone(socket, key)


@app.websocket("/api/call")
async def call(socket: WebSocket):
    await serve_call(socket)


@app.websocket("/api/listen")
async def listen(socket: WebSocket):
    await serve_transcript(socket)


@app.websocket("/api/greeting")
async def greeting_stream(socket: WebSocket):
    await serve_greeting(socket)


@app.post("/api/end", status_code=204)
async def end(request: Request):
    end_conversation(request.headers.get("X-Kaka-Session"))
    return Response(status_code=204)
