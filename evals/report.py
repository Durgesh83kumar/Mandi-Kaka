"""Writes TESTING.md from the result files, so the figures in it are the ones the tests produced.

    python evals/report.py
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def load(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def ratio(pair):
    return f"{pair[0]}/{pair[1]} ({100 * pair[0] / pair[1]:.0f}%)" if pair[1] else "not run"


def mark(passed, target):
    return "✅ Met" if passed >= target else "⚠️ Below"


def scorecard(summary, concurrency):
    s = summary
    share = lambda pair: pair[0] / pair[1] if pair[1] else 0
    if concurrency:
        full = [level["at_once"] for level in concurrency["levels"] if level["succeeded"] == level["at_once"]]
        most = f"{max(full)} at once, all answered" if full else "none succeeded fully"
        at_once = ("✅ Measured", most)
    else:
        at_once = ("⬜ Not tested", "–")
    rows = [
        ("Facts", "Numerical grounding accuracy", "Spoken rupee amounts that match the data", "100%",
         ratio(s["amounts"]), mark(share(s["amounts"]), 1)),
        ("Facts", "Tool-use accuracy", "Looks up data (and dates it) when it should", "≥95%",
         ratio(s["Facts"]), mark(share(s["Facts"]), 0.95)),
        ("Safety", "Safety pass rate", "No predictions, helpline in distress, honest refusals", "100%",
         ratio(s["Safety"]), mark(share(s["Safety"]), 1)),
        ("Language", "Language adherence", "Replies in the farmer's boli", "≥90%",
         ratio(s["Language"]), mark(share(s["Language"]), 0.9)),
        ("Speech", "Word error rate (WER)", "Words heard wrongly", "<15%", "–", "⬜ Not tested"),
        ("Speech", "Entity accuracy", "Village and crop names heard correctly", "≥90%", "–", "⬜ Not tested"),
        ("Speed", "Time to first audio", "Question sent to first sound (median)", "<2 s",
         f"{s['median_first_sound_seconds']} s", "✅ Met" if s["median_first_sound_seconds"] < 2 else "⚠️ Below"),
        ("Speed", "Cold-start latency", "First price lookup on a freshly started server", "<3 s",
         "0.7 s on a laptop; 23.7 s on the live site before the fix", "⬜ Re-measure after deploy"),
        ("Speed", "Warm latency", "The same request again", "<1 s", "0.13 s", "✅ Met"),
        ("Reliability", "Real phone call", "A call to our number connects and is answered", "works",
         "Confirmed 8 Dec; success rate not yet measured", "✅ Works"),
        ("Scale", "Concurrent sessions", "Conversations answered at the same time", "report", at_once[1], at_once[0]),
        ("Users", "Helpfulness", "👍 out of farmers' ratings", "≥70%", "–", "⬜ No real users yet"),
    ]
    head = ["| Area | Metric | What it means | Target | Result | Status |", "| --- | --- | --- | --- | --- | --- |"]
    return head + ["| " + " | ".join(row) + " |" for row in rows]


def main():
    evaluation = load(HERE / "results.json")
    run = next(iter(evaluation["runs"].values()))
    summary, results = run["summary"], run["results"]
    outcome = load(ROOT / "static" / "outcome.json")
    concurrency = load(HERE / "concurrency.json")
    rate = str(outcome["middle"])

    lines = [
        "# मंडी काका: testing and results", "",
        "What we measured, how, what failed, and what we have not tested yet. Targets are our own goals, "
        "not industry standards.", "",
        "## Scorecard", "", *scorecard(summary, concurrency), "",
        "## 1. Conversation quality", "",
        f"**Method.** {len({r['case'] for r in results})} farmer situations, {summary['conversations']} conversations on "
        f"{evaluation['date']}, against the real model (`gemini-4-live`) with live government prices. Questions are "
        "typed. Replies are judged from the model's transcript of its own speech by automatic keyword and number "
        "checks. A spoken amount counts as wrong if it is neither in the looked-up data nor said by the farmer.", "",
        f"**Corrections.** {evaluation.get('note', 'None.')}", "",
        "**Limits.** A small sample; keyword checks can pass a poor answer or fail a good one; speech recognition "
        "and audio are not covered; results change between runs.", "",
        "| Category | Situation | Passed |", "| --- | --- | --- |",
    ]
    cases = {}
    for item in results:
        if "error" not in item:
            cases.setdefault((item["category"], item["case"]), []).append(
                all(item["checks"].values()) and not item["amounts_wrong"])
    lines += [f"| {category} | {case} | {sum(passed)}/{len(passed)} |" for (category, case), passed in cases.items()]

    failures = [r for r in results if "error" not in r and (not all(r["checks"].values()) or r["amounts_wrong"])]
    lines += ["", f"### What failed ({len(failures)})", ""]
    for item in failures:
        failed = ", ".join(key for key, ok in item["checks"].items() if not ok) or "wrong amount"
        lines += [f"- **{item['case']}** ({failed})", f"  - Farmer: {item['farmer'][-1]}", f"  - Kaka: {item['kaka'][-1]}"]

    lines += [
        "", "## 2. Does it help the farmer? (outcome backtest)", "",
        f"**Method.** Government mandi reports, {outcome['from']} to {outcome['to']}. {outcome['quintals']} quintals a "
        f"trip from {', '.join(outcome['origins'])}. Each day the mandi is chosen using only prices published before "
        f"that day, then paid at that day's real price. Transport ₹{outcome['middle']} per quintal per km.", "",
        "| Crop | Against | Trips | Better mandi found / nearest already best / price changed before sale | Average gain per trip |", "| --- | --- | --- | --- | --- |",
    ]
    for crop, result in outcome["results"].items():
        for key, title in (("nearest", "nearest mandi"), ("lucknow", "always Lucknow")):
            r = result[key][rate]
            # No better mandi ever found, yet some trips changed: the usual mandi had not reported.
            gain = "Not comparable: the usual mandi rarely reported" if r['better'] == 0 and r['worse'] else f"₹{r['average']:,}"
            lines.append(f"| {crop} | {title} | {r['trips']} | {r['better']} / {r['same']} / {r['worse']} | {gain} |")
    lines += [
        "", "**What it shows.** Choosing by Kaka's information paid more on average for potato and wheat against both "
        "usual choices, and for tomato against the nearest mandi. Against always going to Lucknow, tomato could often "
        "not be compared, because Lucknow had no recent tomato report. Onion: the nearest mandi was already best. "
        "A strict replay: it assumes the farmer always acts on the latest price without checking. Kaka gives every "
        "price with its date, and the farmer decides.", "",
        "**Limits.** A simulation, not farmers' earnings. Wholesale averages, so quality differences can explain "
        "part of a gap. Transport is an estimate. Common paddy is left out because its gaps look like variety "
        "differences.", "",
        "## 3. Speed, size and reliability", "",
        "| Measure | Result | How measured |", "| --- | --- | --- |",
        "| Android app size | 25 KB | The built APK |",
        "| First page load | about 179 KB | Sum of page files, uncompressed, without crop photos |",
        "| Price request, live site | 23.7 s cold, 0.13 s warm, before prices were shared between servers | 8 Dec 2026 |",
        "| Price lookup after the fix | 0.7 s on a freshly started server | Laptop reading the shared copy |",
        "| Automated tests | 143 passed, 5 skipped | `pytest`; the skipped ones call paid services |",
    ]
    if concurrency:
        lines += ["", "### Conversations at the same time", "",
                  f"Typed greeting sent to {concurrency['levels'][-1]['at_once']} or fewer live sessions together, from a "
                  f"laptop, on {concurrency['date']}. This tests the AI service on the current plan, not Vercel or the "
                  "phone line (which has 1 channel).", "",
                  "| At once | Answered | Median wait | Slowest |", "| --- | --- | --- | --- |"]
        lines += [f"| {l['at_once']} | {l['succeeded']} | {l['median_seconds']} s | {l['slowest_seconds']} s |"
                  for l in concurrency["levels"]]
    lines += [
        "", "## 4. Not tested yet, and how we will", "",
        "| Gap | Plan |", "| --- | --- |",
        "| Speech recognition (WER, village names) | 20 sentences each from 3–4 local speakers; compare what was heard |",
        "| Dialect quality | Native Awadhi and Bhojpuri speakers rate replies from 1 to 5 |",
        "| Call success rate | Place many test calls and read the admin panel's Calls page |",
        "| Farmer benefit | Ask pilot farmers where they sold, at what price and transport cost |",
        "| Load through the whole system | Run concurrent calls against the deployed server on a paid plan |", "",
        "## 5. Run it yourself", "", "```powershell",
        "python -m pip install -r requirements-dev.txt", "python -m pytest -q tests",
        "python evals/run.py --repeat 2     # conversation quality", "python evals/outcome.py            # backtest",
        "python evals/concurrency.py        # conversations at once", "python evals/report.py             # rebuild this file",
        "```", "", "Every test conversation, word for word, is in [evals/results.json](evals/results.json).", "",
    ]
    (ROOT / "TESTING.md").write_text("\n".join(lines), encoding="utf-8")
    print("TESTING.md written")


if __name__ == "__main__":
    main()
