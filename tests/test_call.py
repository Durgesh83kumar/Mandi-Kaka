import asyncio
from types import SimpleNamespace as Fake

import pytest

from backend import call
from backend.trace import Trace


def test_the_call_goes_on_after_kaka_looks_something_up(monkeypatch):
    monkeypatch.setattr(call, "run_tool", lambda memory, name, args: {"status": "ok"})
    monkeypatch.setattr(call.store, "save", lambda token, memory: None)
    answered = []

    class Session:
        turns = 0

        async def receive(self):
            self.turns += 1
            if self.turns == 1:
                lookup = Fake(id="1", name="mandi_lookup", args={"crop": "Potato"})
                yield Fake(session_resumption_update=None, go_away=None, data=None, server_content=None,
                           tool_call=Fake(function_calls=[lookup]))

        async def send_tool_response(self, function_responses):
            answered.extend(function_responses)

    state = {"trace": Trace("app"), "record": Fake(lookup=lambda *_: None), "token": "t", "failures": 0}
    # The fake call ends only because Gemini has nothing more to say.
    with pytest.raises(OSError):
        asyncio.run(call._from_kaka(None, Session(), Fake(), state))
    assert [reply.name for reply in answered] == ["mandi_lookup"]
