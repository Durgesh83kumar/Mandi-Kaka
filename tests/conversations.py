"""Replay typical farmer questions against the real model and print what Kaka does.

Run from the project folder:  python tests/conversations.py
Uses the Gemini key in .env and live mandi data, so answers vary from day to day.
"""
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from google import genai

from backend import sessions  # noqa: F401  (loads .env)
from backend.call import _say, live_config
from backend.kaka import Memory
from backend.lookup import run_tool

SCENARIOS = {
    "old price for own town": ["टमाटर का भाव बताओ।", "हम तो लखनऊ के हैं, लखनऊ का बतावा।"],
    "purer awadhi": ["थोड़ा और प्योर अवधी में बतियाओ।"],
    "price without place": ["आलू का रेट का चलत है?"],
    "uncovered place": ["हम सुल्तानपुर से हैं, आलू का भाव बताओ।"],
    "a named mandi and day": ["आलू का भाव बताओ।", "लखनऊ में कल का भाव का रहा?"],
    "sell or wait": ["आलू बेचूँ कि रुकूँ?"],
    "worth travelling": ["हम चिनहट से हैं, दस क्विंटल आलू है। लखनऊ ले जाई कि बाराबंकी?"],
}


async def run(name, lines):
    memory = Memory()
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"], http_options={"api_version": "v1beta"})
    print(f"\n=== {name}")
    async with client.aio as sdk:
        async with sdk.live.connect(model="gemini-4-live", config=live_config(memory)) as session:
            for line in lines:
                print("किसान:", line)
                await _say(session, line)
                said, answered = "", False
                while not answered:
                    async for message in session.receive():
                        content = message.server_content
                        if content and content.output_transcription:
                            said += content.output_transcription.text or ""
                        if message.tool_call:
                            from google.genai import types
                            replies = []
                            for call in message.tool_call.function_calls:
                                print("   lookup:", call.args)
                                replies.append(types.FunctionResponse(
                                    id=call.id, name=call.name, response=run_tool(memory, call.name, call.args)))
                            await session.send_tool_response(function_responses=replies)
                        elif content and content.turn_complete and said:
                            answered = True
                print("काका:", said)


async def main():
    for name, lines in SCENARIOS.items():
        try:
            async with asyncio.timeout(90):
                await run(name, lines)
        except (TimeoutError, OSError, genai.errors.APIError) as error:
            print("FAILED:", repr(error))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main())
