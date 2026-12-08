"""Backtest: would following the best recent price have beaten a farmer's usual choice?

    python evals/outcome.py

For each past day the choice uses only reports published BEFORE that day (what Kaka could have
said). It is then paid at the price that mandi actually reported on that day, and compared with
the usual mandi's price on the same day. Days where either did not report are left out.

Two usual choices are tested: the nearest mandi, and always the main Lucknow mandi.
Writes evals/OUTCOME.md and static/outcome.json (used by the Highlights page).
"""
import json
import sys
from datetime import timedelta
from pathlib import Path
from time import sleep

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend import market, sessions  # noqa: F401  (loads .env)
from backend.catalog import CHINHAT_POINT, CROP_NAMES

DAYS = 60
QUINTALS = 20
MAX_KM = 60                  # How far a farmer is assumed willing to travel.
RECENT = 7                   # A price older than this is not used to choose.
RATES = (3, 4.5, 6.5)        # Transport, rupees per quintal per km (from Lucknow mini-truck listings).
MIDDLE = 4.5
LUCKNOW = 315
ORIGINS = {"Chinhat": CHINHAT_POINT, "Malihabad": (80.71078, 26.92223), "Mohanlalganj": (80.98237, 26.67985)}
CROPS = ("Potato", "Tomato", "Wheat", "Onion")
# Left out: common paddy shows gaps of several hundred rupees a quintal between mandis, which
# most likely reflects different varieties and cannot be trusted as a gain.


def history():
    today, snapshots = market.india_today(), {}
    for age in range(1, DAYS + RECENT + 1):
        day = today - timedelta(days=age)
        try:
            snapshots[day] = market.daily_prices(day)
        except market.FeedUnavailable:
            continue
        sleep(0.2)
    return snapshots


def trips(snapshots, distances, crop, rate, baseline):
    """One entry per day on which advice could be given and then checked."""
    nearby = {key: km for key, km in distances.items() if km <= MAX_KM}
    for day in sorted(snapshots)[RECENT:]:
        known = {}
        for age in range(RECENT, 0, -1):
            for (key, name), price in snapshots.get(day - timedelta(days=age), {}).items():
                if name == crop and key in nearby:
                    known[key] = float(price)
        today = {key: float(price) for (key, name), price in snapshots[day].items() if name == crop and key in nearby}
        if not known:
            continue
        usual = LUCKNOW if baseline == "lucknow" else min(known, key=nearby.get)
        advised = max(known, key=lambda key: known[key] - rate * nearby[key])
        if advised not in today or usual not in today:
            continue

        def net(key):
            return (today[key] - rate * nearby[key]) * QUINTALS

        yield {"day": day, "gain": net(advised) - net(usual), "usual": usual, "advised": advised,
               "usual_price": today[usual], "advised_price": today[advised],
               "usual_km": nearby[usual], "advised_km": nearby[advised],
               "usual_net": net(usual), "advised_net": net(advised)}


def summary(found):
    gains = [trip["gain"] for trip in found]
    return {"trips": len(gains), "better": sum(g > 0 for g in gains), "same": sum(g == 0 for g in gains),
            "worse": sum(g < 0 for g in gains),
            "average": round(sum(gains) / len(gains)) if gains else None,
            "worst": round(min(gains)) if gains else None}


def example(found_by_origin):
    """A typical improved trip: the middle one by size, not the best."""
    better = sorted((t for t in found_by_origin if t["gain"] > 0), key=lambda t: t["gain"])
    if not better:
        return None
    trip = better[len(better) // 2]
    return {"origin": trip["origin"], "date": f"{trip['day']:%d %b %Y}",
            "usual": market.MARKETS[trip["usual"]].name, "advised": market.MARKETS[trip["advised"]].name,
            **{key: round(trip[key]) for key in ("usual_price", "advised_price", "usual_km", "advised_km",
                                                 "usual_net", "advised_net", "gain")}}


def main():
    snapshots = history()
    distances = {name: market.road_distances(point) for name, point in ORIGINS.items()}
    results = {}
    for crop in CROPS:
        results[crop] = {}
        for baseline in ("nearest", "lucknow"):
            results[crop][baseline] = {}
            for rate in RATES:
                found = [{**trip, "origin": origin} for origin, roads in distances.items()
                         for trip in trips(snapshots, roads, crop, rate, baseline)]
                results[crop][baseline][str(rate)] = summary(found)
                if baseline == "nearest" and rate == MIDDLE and crop == "Potato":
                    sample = example(found)

    first, last = sorted(snapshots)[RECENT], max(snapshots)
    data = {"from": f"{first:%d %b}", "to": f"{last:%d %b %Y}", "quintals": QUINTALS, "rates": list(RATES),
            "middle": MIDDLE, "origins": list(ORIGINS), "names": {c: CROP_NAMES[c] for c in CROPS},
            "results": results, "example": sample}
    (ROOT / "static" / "outcome.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    lines = ["# Outcome backtest", "",
             f"Real Agmarknet reports, {data['from']} to {data['to']}. {QUINTALS} quintals a trip from "
             f"{', '.join(ORIGINS)}, mandis within {MAX_KM} km by road. Advice uses only reports published before "
             "the sale day. A strict replay that assumes the farmer always acts on the latest price without checking; "
             "Kaka gives every price with its date and the farmer decides. Wholesale averages, not measured farmer earnings.", ""]
    for baseline, title in (("nearest", "Compared with going to the nearest mandi"),
                            ("lucknow", "Compared with always going to Lucknow mandi")):
        lines += [f"## {title}", "", "| Crop | Transport ₹/q/km | Trips | Better mandi found / nearest already best / price changed before sale | Average gain | Largest price change before sale |",
                  "| --- | --- | --- | --- | --- | --- |"]
        for crop in CROPS:
            for rate in RATES:
                r = results[crop][baseline][str(rate)]
                money = lambda value: "–" if value is None else f"₹{value:,}"
                lines.append(f"| {crop} | {rate} | {r['trips']} | {r['better']} / {r['same']} / {r['worse']} | "
                             (f"Not comparable: the usual mandi rarely reported | – |" if r['better'] == 0 and r['worse']
                              else f"{money(r['average'])} | {money(r['worst'])} |"))
        lines.append("")
    lines += [f"Example (typical improved potato trip): {sample}", ""]
    Path(__file__).with_name("OUTCOME.md").write_text("\n".join(lines), encoding="utf-8")
    Path(__file__).with_name("outcome.json").unlink(missing_ok=True)
    print("\n".join(lines))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
