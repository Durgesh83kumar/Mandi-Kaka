"""How many conversations can run at once? Opens N live sessions together and times the reply.

    python evals/concurrency.py            # 1, 3, 5 and 10 at once

Typed question, real Gemini, run from this machine (not through Vercel or the phone line).
Writes evals/concurrency.json.
"""
import asyncio
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from time import monotonic

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from google import genai

from backend import sessions  # noqa: F401  (loads .env)
from backend.call import _say, live_config
from backend.kaka import Memory


async def one(client):
    began = monotonic()
    async with asyncio.timeout(45):
        async with client.aio.live.connect(model="gemini-4-live", config=live_config(Memory())) as session:
            await _say(session, "राम-राम काका, का हाल है?")
            async for message in session.receive():
                if message.data:
                    return monotonic() - began
    raise RuntimeError("no audio")


async def main():
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"], http_options={"api_version": "v1beta"})
    levels = []
    for count in (1, 3, 5, 10):
        results = await asyncio.gather(*(one(client) for _ in range(count)), return_exceptions=True)
        times = sorted(item for item in results if isinstance(item, float))
        errors = sorted({str(item)[:120] for item in results if not isinstance(item, float)})
        level = {"at_once": count, "succeeded": len(times),
                 "median_seconds": round(times[len(times) // 2], 1) if times else None,
                 "slowest_seconds": round(times[-1], 1) if times else None, "errors": errors}
        levels.append(level)
        print(level, flush=True)
        await asyncio.sleep(20)  # Let per-minute limits recover.
    Path(__file__).with_name("concurrency.json").write_text(
        json.dumps({"date": datetime.now().strftime("%d %B %Y"), "levels": levels}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main())
