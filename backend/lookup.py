"""The live call's single lookup: all the facts and sums. Kaka decides what to say."""
import re
from datetime import timedelta
from decimal import Decimal

from pydantic import ValidationError

from . import market, places
from .catalog import CROP_NAMES, MANDIS
from .decision import recent_reports, rupees
from .kaka import AdviceInput
from .numbers import to_words

LUCKNOW = MANDIS[0].agmarknet_id
# Tomato prices move fast and mandis often skip reporting it, so growers are asked to confirm by phone.
FAST_CHANGING = {"Tomato": "टमाटर कै भाव जल्दी बदलत है। माल लादै से पहिले मंडी मा फोन कइके आज का भाव पूछ लेव।"}

LOOKUP_TOOL = {
    "name": "mandi_lookup",
    "description": "Get the latest prices, trend, distances and money sums for a crop. "
                   "Send whatever the farmer has said. For a distance question, the place alone is enough.",
    "parameters": {
        "type": "object",
        "properties": {
            "crop": {"type": "string", "enum": list(CROP_NAMES)},
            "place": {"type": "string", "description": "Where the farmer is starting from: village, locality or PIN, always in English "
                                                    "letters, e.g. Gomti Nagar. Add the district after a comma if they said it, or a nearby town as 'Sultanpur near Malihabad'. Never a mandi they are only asking about or may sell at."},
            "quantity_quintals": {"type": "number"},
            "language": {"type": "string", "enum": ["awadhi", "bhojpuri", "hindi"]},
            "freight_quotes": {"type": "array", "description": "Total transport cost to a mandi.",
                               "items": {"type": "object", "properties": {
                                   "market_id": {"type": "integer"}, "total_inr": {"type": "number"},
                               }, "required": ["market_id", "total_inr"]}},
        },
    },
}


def is_mandi(place):
    """True for "लखनऊ मंडी" or "Barabanki mandi": a destination, not where the farmer is."""
    return "मंडी" in place or "mandi" in place.casefold()


def names_a_mandi(place):
    key = market.normalized(place)
    return any(key in (market.normalized(mandi.name), market.normalized(mandi.hindi)) for mandi in MANDIS)


def _remember(memory, update):
    if update.language:
        memory.language = update.language
    if update.crop:
        memory.crop = update.crop
    if update.quantity_quintals is not None:
        memory.quantity = update.quantity_quintals
    # Once the farmer's place is known, a bare mandi name is taken as somewhere they are asking about.
    if update.place and not is_mandi(update.place) and not (memory.place and names_a_mandi(update.place)) and (
            not memory.place or update.place.casefold() != memory.place.casefold()):
        memory.set_place(update.place)
    for quote in update.freight_quotes:
        if quote.market_id in market.MARKETS:
            memory.freight[quote.market_id] = quote.total_inr


def _locate(memory):
    """Fill in road distances if possible. Prices are still given when this fails."""
    if not memory.place:
        return "unknown"
    try:
        if memory.origin is None:
            memory.origin = market.resolve_place(memory.place)
        if memory.origin is None:
            if places.outside_district(memory.place):
                return "this_is_a_district_we_do_not_cover"
            districts = places.find(memory.place.partition(" near ")[0])[1]
            if districts:
                return "several_villages_have_this_name_in: " + ", ".join(districts)
            return "not_found_or_not_covered"
        longitude, latitude = memory.origin
        if not (79.9 <= longitude <= 81.8 and 26 <= latitude <= 28.1):
            return "not_covered"
        if memory.distances is None:
            memory.distances = market.road_distances(memory.origin)
    except market.FeedUnavailable:
        return "distance_service_unavailable"
    return "found"


def trend(prices):
    """Words for a week's movement. Prices are newest first."""
    latest, oldest, high, low = prices[0], prices[-1], max(prices), min(prices)
    small = latest * 0.05
    if high - low < small:
        return "टिका है"
    if latest > oldest and latest >= high - small:
        return "चढ़ा है"
    if latest < oldest and latest <= low + small:
        return "गिरा है"
    return "ऊपर-नीचे होत रहा"


AMOUNTS = ("price", "sale_value", "net", "freight", "take_home", "extra_freight_worth_paying")


def add_words(value):
    """Write each rupee amount in words beside it, so Kaka reads it instead of converting digits."""
    if isinstance(value, list):
        for item in value:
            add_words(item)
    elif isinstance(value, dict):
        for key in list(value):
            amount = value[key]
            if (key in AMOUNTS or key.startswith("sale_value_minus_")) and isinstance(amount, (int, float)):
                value[key + "_words"] = to_words(amount)
            else:
                add_words(amount)
    return value


NAME_TOOL = {
    "name": "save_farmer_name",
    "description": "Remember the farmer's name once they tell it, or correct it.",
    "parameters": {"type": "object", "properties": {
        "name": {"type": "string", "description": "Only the name, in Devanagari, without जी or भइया."}},
        "required": ["name"]},
}
NOT_IN_NAMES = re.compile(r"[^\u0900-\u0963\u0971-\u097FA-Za-z .'-]")


def clean_name(value):
    """A short plain name. It is later shown to the admin and given back to the model."""
    name = " ".join(NOT_IN_NAMES.sub("", str(value or "")).split())
    return name if 2 <= len(name) <= 30 and len(name.split()) <= 4 else None


def run_tool(memory, name, arguments):
    if name == NAME_TOOL["name"]:
        farmer = clean_name((arguments or {}).get("name"))
        if not farmer:
            return {"status": "not_a_name"}
        memory.name = farmer
        return {"status": "saved", "farmer_name": farmer}
    return lookup(memory, arguments or {})


def ask_about_place(status, place):
    """Said inside the result, because the same rule in the instructions alone was ignored."""
    if status.startswith(("several_villages", "not_found")):
        return (f"The village '{place}' could not be placed on the map. Prices belong to mandis, not villages, so never "
                "say there is no price for this village. Give the mandi price in one short line, then ask which bigger "
                "town or bazaar is next to their village, and look up again as 'village near town'.")
    return None


def lookup(memory, raw, today=None):
    details, rejected = {**raw, "intent": "prices"}, []
    try:
        update = AdviceInput.model_validate(details)
    except ValidationError as error:
        # Drop only what is wrong, so the rest of the question is still answered.
        rejected = sorted({str(problem["loc"][0]) for problem in error.errors() if problem["loc"]})
        try:
            update = AdviceInput.model_validate({key: value for key, value in details.items() if key not in rejected})
        except ValidationError:
            return {"status": "invalid_details"}
    if "quantity_quintals" in rejected:
        memory.quantity = None
    _remember(memory, update)
    place_status = _locate(memory)
    distances = memory.distances if place_status == "found" else {}
    # Whole kilometres: the mandi points are approximate.
    road = {market.MARKETS[key].hindi: round(km) for key, km in distances.items()}
    if not memory.crop:
        return {"status": "needs_crop", "place_status": place_status, "road_distance_km": road}
    unchecked = []
    today = today or market.india_today()
    history = recent_reports(memory.crop, today, unchecked)
    # A gap in the past week would make the movement misleading.
    week_complete = all((today - timedelta(days=age)).isoformat() not in unchecked for age in range(8))
    for reports in history.values():
        for report in reports:
            day = int(report["date"][-2:])
            report["say_day"] = {0: "आज", 1: "कल"}.get(report["days_ago"], f"{day} तारीख")
    result = {"price_warning": FAST_CHANGING.get(memory.crop), "rejected_details": rejected, "nearest_mandi": min(road, key=road.get) if road else None,
              "crop": CROP_NAMES[memory.crop], "place": memory.place, "place_status": place_status,
              "do_this_now": ask_about_place(place_status, memory.place),
              "quantity_quintals": float(memory.quantity) if memory.quantity is not None else None,
              "road_distance_km": road, "days_that_could_not_be_checked": sorted(unchecked)}
    # The exact dates a farmer means by these words.
    result["day_words"] = {word: (today - timedelta(days=age)).isoformat()
                           for word, age in (("आज", 0), ("कल", 1), ("परसों", 2))}
    if not history:
        return {**result, "status": "feed_unavailable" if unchecked else "no_recent_prices"}

    # Nearest first when we know where the farmer is, otherwise Lucknow then highest price.
    def order(key):
        if distances:
            return distances.get(key, float("inf")), 0
        return key != LUCKNOW, -history[key][0]["price"]

    rows = []
    for key in sorted(history, key=order):
        reports = history[key]
        row = {"market_id": key, "mandi": market.MARKETS[key].hindi, **reports[0]}
        if key in distances:
            row["distance_km"] = round(distances[key])
        week = [report for report in reports if report["days_ago"] <= 7]
        if len(week) > 1 and week_complete:
            row["change_this_week"] = round(week[0]["price"] - week[-1]["price"], 2)
            # Decide the wording here so that Kaka does not judge the movement himself.
            row["trend"] = trend([report["price"] for report in week])
        if memory.quantity is not None:
            value = Decimal(str(row["price"])) * memory.quantity
            row["sale_value"] = rupees(value)
            if key in memory.freight:
                row["freight"] = rupees(memory.freight[key])
                row["net"] = rupees(value - memory.freight[key])
        row["earlier_reports"] = reports[1:]
        rows.append(row)

    # How much extra transport a dearer mandi is worth, compared with the closest one.
    # Reports older than a week are shown if asked for, but never compared with fresh ones.
    fresh = [row for row in rows if row["days_ago"] <= 7]
    for row in rows:
        row["old_report"] = row["days_ago"] > 7
    base = fresh[0] if fresh else rows[0]
    quantity = memory.quantity or Decimal(1)
    worth = [{"mandi": row["mandi"], "than": base["mandi"],
              "extra_freight_worth_paying": rupees((Decimal(str(row["price"])) - Decimal(str(base["price"]))) * quantity),
              "for_quintals": float(quantity)}
             for row in fresh if row["price"] > base["price"]]
    # Ready-made sums, so that Kaka never adds or subtracts.
    money = []
    if memory.quantity is not None:
        for row in rows:
            take_home = row.get("net", row["sale_value"])
            money.append({"mandi": row["mandi"], "sale_value": row["sale_value"], "freight": row.get("freight"),
                          "take_home": take_home, "old_report": row["old_report"],
                          "sale_value_minus_" + base["mandi"]: rupees(
                              Decimal(str(row["sale_value"])) - Decimal(str(base["sale_value"])))})
    newest = min(rows, key=lambda row: row["days_ago"])
    return add_words({**result, "status": "prices_only", "rows": rows, "worth_travelling": worth, "money": money,
            "highest_price_mandi": max(fresh, key=lambda row: row["price"])["mandi"] if fresh else None,
            "report_date": newest["date"], "confidence": "medium" if newest["days_ago"] <= 1 else "low"})
