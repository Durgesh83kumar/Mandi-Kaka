import asyncio
from datetime import date, timedelta
from decimal import Decimal

import httpx

from app import app
from backend import market, sessions
from backend.decision import evaluate
from backend.kaka import Memory, TurnInput, advice, interpret
from backend.replies import say


TODAY = date(2026, 12, 7)
LUCKNOW, BARABANKI = 315, 301
DISTANCES = {LUCKNOW: 9.4, BARABANKI: 28.8}
PRICES = {(LUCKNOW, "Potato"): Decimal("1250"), (BARABANKI, "Potato"): Decimal("1450")}


def test_ranks_by_proceeds_after_transport(monkeypatch):
    monkeypatch.setattr(market, "daily_prices", lambda _: PRICES)
    result = evaluate("Potato", Decimal("10"), DISTANCES, {
        LUCKNOW: Decimal("400"), BARABANKI: Decimal("2600"),
    }, "compare", TODAY)

    assert result["status"] == "best_if_selling"
    assert result["best_mandi"] == market.MARKETS[LUCKNOW].hindi
    assert result["runner_up_mandi"] == market.MARKETS[BARABANKI].hindi
    assert result["advantage_inr"] == 200


def test_missing_quote_uses_break_even_instead_of_a_recommendation(monkeypatch):
    monkeypatch.setattr(market, "daily_prices", lambda _: PRICES)
    result = evaluate("Potato", Decimal("10"), DISTANCES, {}, "wait", TODAY)

    assert result["status"] == "needs_freight"
    assert result["forecast_available"] is False
    assert result["break_even"]["extra_freight_threshold_inr"] == 2000
    assert "best_mandi" not in result


def test_does_not_mix_dates_or_recommend_on_stale_prices(monkeypatch):
    snapshots = {
        TODAY: {(LUCKNOW, "Potato"): Decimal("1300")},
        TODAY - timedelta(days=1): {(BARABANKI, "Potato"): Decimal("1500")},
        TODAY - timedelta(days=2): PRICES,
    }
    monkeypatch.setattr(market, "daily_prices", snapshots.__getitem__)
    result = evaluate("Potato", Decimal("10"), DISTANCES, {}, "compare", TODAY)

    assert result["age_days"] == 2
    assert result["status"] == "insufficient_comparable_prices"
    assert {row["price"] for row in result["rows"]} == {1250, 1450}
    spoken = say(result, "awadhi", "wait")
    assert "2 दिन पुराना" in spoken and "भरोसेमंद अंदाज़ा" in spoken
    assert "₹" not in spoken and "ज़्यादा बच" not in spoken
    assert "बाराबंकी मा भाव ऊँचा रहा" in spoken


def test_short_quantity_answer_after_quintal_question():
    memory = Memory(awaiting_quantity=True)
    args, _ = asyncio.run(interpret("", TurnInput(text="२५"), memory, None))
    assert args["intent"] == "continue"
    assert Decimal(args["quantity_quintals"]) == 25


def test_no_recommendation_when_freight_exceeds_proceeds(monkeypatch):
    monkeypatch.setattr(market, "daily_prices", lambda _: PRICES)
    result = evaluate("Potato", Decimal("1"), DISTANCES, {
        LUCKNOW: Decimal("1300"), BARABANKI: Decimal("1600"),
    }, "compare", TODAY)

    assert result["status"] == "cost_exceeds_proceeds"


def test_place_lookup_keeps_distinct_towns_separate(monkeypatch):
    def feature(layer, county, coordinates):
        return {"properties": {"layer": layer, "confidence": 1, "county": county},
                "geometry": {"coordinates": coordinates}}

    monkeypatch.setenv("ORS_API_KEY", "fixture-key")
    monkeypatch.setattr(market, "_json", lambda *args, **kwargs: {"features": [
        feature("locality", "Lucknow", [81.03477, 26.87449]),
        feature("neighbourhood", "Lucknow", [81.03477, 26.87449]),
        feature("street", "Lucknow", [81.02474, 26.86644]),
        feature("locality", "Barabanki", [81.12502, 27.17101]),
    ]})

    assert market.resolve_place("226028") == (81.03477, 26.87449)
    assert market.resolve_place("Example") is None
    assert market.resolve_place("Example Lucknow") == (81.03477, 26.87449)


def test_route_preserves_facts_across_turns(monkeypatch):
    monkeypatch.setattr(market, "daily_prices", lambda _: PRICES)
    monkeypatch.setattr(market, "road_distances", lambda _: DISTANCES)
    monkeypatch.setattr(sessions, "sessions", {})

    async def fake_model(turn, memory, _pcm):
        arguments = {
            "first": {"intent": "compare", "crop": "Potato", "place": "Lucknow", "quantity_quintals": 10},
            "follow-up": {"intent": "continue", "quantity_quintals": 15, "language": "bhojpuri"},
        }[turn.text]
        result = advice(memory, arguments)
        return {"reply": "ok", "comparison": result, "language": memory.language}

    monkeypatch.setattr(sessions, "talk", fake_model)

    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as client:
            first = await client.post("/api/turn", json={"text": "first"})
            assert first.status_code == 200
            assert first.json()["comparison"]["break_even"]["extra_freight_threshold_inr"] == 2000
            assert "HttpOnly" in first.headers["set-cookie"]
            followup = await client.post("/api/turn", json={"text": "follow-up"})
            assert followup.status_code == 200
            assert followup.json()["comparison"]["break_even"]["extra_freight_threshold_inr"] == 3000
            assert followup.json()["language"] == "bhojpuri"

    asyncio.run(check())


def test_ending_the_conversation_cancels_a_pending_turn(monkeypatch):
    monkeypatch.setattr(sessions, "sessions", {})

    async def check():
        started = asyncio.Event()

        async def fake_model(turn, memory, _pcm):
            if turn.text == "wait":
                started.set()
                await asyncio.Event().wait()
            previous_crop, memory.crop = memory.crop, "Potato"
            return {"reply": "ok", "previous_crop": previous_crop}

        monkeypatch.setattr(sessions, "talk", fake_model)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as client:
            first = await client.post("/api/start")
            assert first.status_code == 201
            token = first.json()["session"]
            headers = {"X-Kaka-Session": token}
            reply = await client.post("/api/turn", json={"text": "remember"}, headers=headers)
            assert reply.status_code == 200 and reply.json()["previous_crop"] is None

            pending = asyncio.create_task(client.post("/api/turn", json={"text": "wait"}, headers=headers))
            await asyncio.wait_for(started.wait(), timeout=1)
            assert (await client.post("/api/end", headers=headers)).status_code == 204
            assert (await asyncio.wait_for(pending, timeout=1)).status_code == 409
            assert (await client.post("/api/turn", json={"text": "late"}, headers=headers)).status_code == 409

            fresh = await client.post("/api/start")
            new_token = fresh.json()["session"]
            assert new_token != token
            reply = await client.post("/api/turn", json={"text": "fresh"}, headers={"X-Kaka-Session": new_token})
            assert reply.status_code == 200 and reply.json()["previous_crop"] is None

    asyncio.run(check())
