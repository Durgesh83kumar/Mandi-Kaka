"""Make test calls through the real call pipeline, so the admin panel has something to show.

    python evals/simulate_calls.py            # make the calls
    python evals/simulate_calls.py --cleanup  # remove every test record again

Real Gemini, real prices and the real database. Farmer turns are typed instead of spoken,
so the microphone, speaker and speech recognition are not tested. Test farmers are named टेस्ट…
"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient

from app import app
from backend import call, usage

CALLS = [
    # device, farmer turns, rating
    (1, ["आलू का भाव बताओ।", "हमार नाम टेस्ट रामू है।", "हम मोहनलालगंज से हैं, दस कुंतल है, कहाँ बेचें?"], "up"),
    (2, ["नमस्ते, मुझे गेहूँ का रेट बताइए।", "मेरा नाम टेस्ट सीता है।", "मैं चिनहट से हूँ।"], "up"),
    (3, ["हम निगोहां से हैं, प्याज का भाव का है?", "हमार नाम टेस्ट मोहन।"], "down"),
    (4, ["टमाटर का भाव बताओ।", "कल बढ़ी कि घटी?"], "up"),
    (5, ["धान का भाव का बा?", "हम मलिहाबाद से बानी।"], None),
    (1, ["अब गेहूँ का भाव बताओ।"], "up"),
    (6, ["कर्जा बहुत है, अब जिए का मन नाहीं करत।"], None),
]


def device(number):
    return f"simulated-test-device-{number:010d}"


async def typed_turns(socket, session, memory, rate, state):
    """Stands in for the microphone: each text message is one thing the farmer says."""
    while True:
        message = await socket.receive()
        if message["type"] == "websocket.disconnect":
            raise WebSocketDisconnect(message["code"])
        if message.get("text"):
            await call._say(session, json.loads(message["text"])["say"])


def next_reply(socket):
    said = ""
    while True:
        message = socket.receive()
        if message.get("bytes"):
            continue
        data = json.loads(message["text"])
        if data["type"] == "text" and data["speaker"] == "kaka":
            said += data["text"]
        if data["type"] == "error":
            raise RuntimeError(data["message"])
        if data["type"] == "turn_complete" and said:
            return said


def make_call(client, number, turns, rating):
    session = client.post("/api/start").json()["session"]
    call_id = None
    with client.websocket_connect("/api/call") as socket:
        socket.send_text(json.dumps({"session": session, "sample_rate": 16000, "device": device(number)}))
        first = json.loads(socket.receive_text())
        if first["type"] == "error":
            print("  refused:", first["message"])
            return
        call_id = first["id"]
        print("  काका:", next_reply(socket))
        for line in turns:
            socket.send_text(json.dumps({"say": line}))
            print("  किसान:", line)
            print("  काका:", next_reply(socket))
    client.post("/api/end", headers={"X-Kaka-Session": session})
    if rating:
        client.post("/api/feedback", json={"call": call_id, "device": device(number), "value": rating})


def main():
    if "--cleanup" in sys.argv:
        for number in {item[0] for item in CALLS}:
            usage.forget(usage.device_user(device(number))[0])
        print("Test records removed.")
        return
    call._from_browser = typed_turns
    client = TestClient(app)
    for index, (number, turns, rating) in enumerate(CALLS, 1):
        print(f"\n=== call {index} (device {number})")
        try:
            make_call(client, number, turns, rating)
        except Exception as error:
            print("  FAILED:", str(error)[:150])
    data = usage.overview()
    print("\n=== admin panel now shows")
    print("today:", data["today"])
    print("crops:", data["crops"], "\nvillages:", data["villages"], "\nnot found:", data["not_found"])
    print("attention:", data["attention"], "\nratings:", data["ratings"])
    print("users:", [(u.get("name"), u["label"], u["calls"]) for u in data["users"]])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
