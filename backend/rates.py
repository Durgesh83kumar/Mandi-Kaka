"""Every mandi's latest reported price for one crop, for the rates screen."""
from . import market
from .catalog import CROP_NAMES, MANDIS
from .decision import recent_reports


def rates(crop):
    unchecked = []
    history = recent_reports(crop, market.india_today(), unchecked)
    rows = []
    for mandi in MANDIS:
        reports = history.get(mandi.agmarknet_id)
        if not reports:
            continue
        latest = reports[0]
        week = [report for report in reports if report["days_ago"] <= 7]
        rows.append({"mandi": mandi.hindi, **latest,
                     "change": round(latest["price"] - week[-1]["price"], 2) if len(week) > 1 else None,
                     "old": latest["days_ago"] > 7})
    # Fresh reports first, highest price at the top.
    rows.sort(key=lambda row: (row["old"], -row["price"]))
    return {"crops": CROP_NAMES, "crop": crop, "rows": rows, "unchecked_days": len(unchecked)}
