from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from . import market
from .catalog import CROP_NAMES


def rupees(value):
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


HISTORY_DAYS = 15


def recent_reports(crop, today, unchecked=None):
    """Each mandi's reports from the past two weeks, newest first."""
    def load(age):
        try:
            return age, market.daily_prices(today - timedelta(days=age))
        except market.FeedUnavailable:
            if unchecked is not None:
                unchecked.append((today - timedelta(days=age)).isoformat())
            return age, {}

    history = {}
    with ThreadPoolExecutor(3) as pool:
        for age, snapshot in pool.map(load, range(HISTORY_DAYS)):
            for (market_id, name), price in snapshot.items():
                if name == crop:
                    history.setdefault(market_id, []).append(
                        {"days_ago": age, "date": (today - timedelta(days=age)).isoformat(), "price": rupees(price)})
    return history


def evaluate(crop, quantity, distances, freight, intent, today=None):
    today = today or market.india_today()
    nearby = sorted(distances, key=distances.get)[:3]
    result = {"crop": CROP_NAMES[crop], "source": "Agmarknet", "unit": "INR/quintal",
              "price_type": "reported weighted modal; no variety-specific quote",
              "route_destinations": "approximate mandi area", "forecast_available": False,
              "rows": [], "confidence": "low"}
    selected = None
    for age in range(3):
        day = today - timedelta(days=age)
        try:
            snapshot = market.daily_prices(day)
        except market.FeedUnavailable:
            continue
        offers = [(market_id, snapshot[market_id, crop]) for market_id in nearby
                  if (market_id, crop) in snapshot]
        if offers and (selected is None or len(offers) >= 2):
            selected = (day, age, offers)
        if len(offers) >= 2:
            break
    if selected is None:
        return {**result, "status": "no_recent_prices"}

    report_day, age, offers = selected
    result.update({"report_date": report_day.isoformat(), "age_days": age,
                   "confidence": "medium" if len(offers) >= 2 and age <= 1 else "low"})
    net = {}
    for market_id, price in offers:
        cost = freight.get(market_id)
        row = {"market_id": market_id, "mandi": market.MARKETS[market_id].hindi,
               "price": rupees(price), "distance_km": round(distances[market_id], 1)}
        if quantity is not None and cost is not None:
            net[market_id] = price * quantity - cost
            row.update({"freight": rupees(cost), "net": rupees(net[market_id])})
        result["rows"].append(row)

    if intent == "prices":
        return {**result, "status": "prices_only"}
    if len(offers) < 2 or age > 1:
        return {**result, "status": "insufficient_comparable_prices"}
    if quantity is None:
        return {**result, "status": "needs_quantity"}
    result["quantity_quintals"] = float(quantity)
    if len(net) == len(offers):
        ranked = sorted(net, key=net.get, reverse=True)
        if net[ranked[0]] <= 0:
            return {**result, "status": "cost_exceeds_proceeds"}
        advantage = net[ranked[0]] - net[ranked[1]]
        if advantage == 0:
            return {**result, "status": "tie"}
        return {**result, "status": "best_if_selling", "best_mandi": market.MARKETS[ranked[0]].hindi,
                "runner_up_mandi": market.MARKETS[ranked[1]].hindi,
                "advantage_inr": rupees(advantage)}

    closest_id, closest_price = offers[0]
    best_price_id, best_price = max(offers, key=lambda offer: offer[1])
    result["missing_freight"] = [market.MARKETS[key].hindi for key, _ in offers if key not in net]
    if best_price > closest_price:
        result["break_even"] = {"near_mandi": market.MARKETS[closest_id].hindi,
                                "higher_price_mandi": market.MARKETS[best_price_id].hindi,
                                "extra_freight_threshold_inr": rupees((best_price - closest_price) * quantity)}
    return {**result, "status": "needs_freight"}
