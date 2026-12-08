import json
import logging
import os
from datetime import date, datetime, timedelta, timezone
from difflib import get_close_matches
from decimal import Decimal, InvalidOperation
from math import isfinite
from pathlib import Path
from tempfile import gettempdir
from threading import Lock, Thread
from time import time

import requests

from . import places
from .catalog import AGMARKNET_CROP_IDS, AGMARKNET_STATE_ID, CHINHAT_POINT, MANDIS, PIN_AREAS, STATE


AGMARKNET = "https://api.agmarknet.gov.in/v1/dashboard-data/"
ORS = "https://api.heigit.org/openrouteservice/v2/matrix/driving-car"
GEOCODE = "https://api.heigit.org/pelias/v1/search"
INDIA_TZ = timezone(timedelta(hours=5, minutes=30))
MARKETS = {mandi.agmarknet_id: mandi for mandi in MANDIS}


def normalized(text):
    return "".join(text.casefold().split())


CROP_KEYS = {normalized(name): name for name in AGMARKNET_CROP_IDS}
TOWNS = {normalized(name): mandi.area_point for mandi in MANDIS for name in (mandi.name, mandi.hindi)}
TOWNS.update({"chinhat": CHINHAT_POINT, "चिनहट": CHINHAT_POINT})
# Vercel allows writing only in the temporary folder.
CACHE_FILE = (Path(gettempdir()) / "kaka-cache" if os.getenv("VERCEL")
              else Path(__file__).resolve().parents[1] / ".cache") / "prices.json"
RECENT_SECONDS = 10 * 60       # Today and yesterday still receive late reports.
OLDER_SECONDS = 6 * 60 * 60    # Earlier days rarely change.
RETRY_SECONDS = 60             # Wait this long before asking a failing feed again.
KEEP_DAYS = 30
STALE_SECONDS = 12 * 60 * 60   # An older copy is shown at once while a new one is fetched.
_refreshing = set()
_reports = None                # day -> (fetched at, prices)
_failed = {}                   # day -> when the last fetch failed
_report_lock = Lock()
log = logging.getLogger(__name__)


# Approximate points for places the map service does not find.
TOWNS.update({"kakori": (80.793, 26.871), "amausi": (80.8801, 26.7706)})
# Localities the map service misses, from OpenStreetMap (Nominatim).
for _names, _point in ((("ahmamau", "अहमामऊ", "अहिमामऊ", "अहममऊ", "ahammau", "ahimamau", "ahmau"), (81.0047, 26.8010)), (("itaunja", "इटौंजा"), (80.8930, 27.0778)),
                       (("bakshikatalab", "बख्शीकातालाब", "बक्शीकातालाब"), (80.9207, 26.9837)), (("mall", "माल"), (80.7381, 27.0232))):
    TOWNS.update({name: _point for name in _names})
# Lucknow areas and nearby villages the map service does not find (OpenStreetMap points).
for _names, _point in (
    (('indiranagar', 'इंदिरानगर'), (80.9900, 26.8823)),
    (('aliganj', 'अलीगंज'), (80.9480, 26.9051)),
    (('jankipuram', 'जानकीपुरम'), (80.9476, 26.9215)),
    (('alambagh', 'आलमबाग'), (80.9078, 26.8140)),
    (('charbagh', 'चारबाग'), (80.9264, 26.8335)),
    (('aminabad', 'अमीनाबाद'), (80.9270, 26.8487)),
    (('chowk', 'चौक'), (80.9056, 26.8612)),
    (('telibagh', 'तेलीबाग'), (80.9440, 26.7807)),
    (('sarojininagar', 'सरोजिनीनगर'), (80.8612, 26.7423)),
    (('dubagga', 'दुबग्गा'), (80.8559, 26.8744)),
    (('matiyari', 'मटियारी'), (81.0380, 26.8864)),
    (('kursi', 'कुर्सी'), (81.0450, 27.0634)),
    (('hazratganj', 'हज़रतगंज'), (80.9458, 26.8544)),
    (('nagram', 'नगराम'), (81.1408, 26.6190)),
    (('nigohan', 'निगोहां'), (81.0308, 26.5618)),
    (('sidhauli', 'सिधौली'), (80.8345, 27.2820)),  # The town, not its smaller namesakes.
    (('dewa', 'devasharif', 'dewasharif', 'देवा'), (81.1669, 27.0362)),
    (('safipur', 'सफीपुर'), (80.3435, 26.7378)),
    (('mahmudabad', 'महमूदाबाद'), (81.116, 27.292)),
    (('biswan', 'बिसवां'), (81.000, 27.490)),
):
    TOWNS.update({name: _point for name in _names})
# The map service mostly knows these only by their English spelling.
HINDI_PLACES = {
    "मोहनलालगंज": "Mohanlalganj", "मलिहाबाद": "Malihabad", "काकोरी": "Kakori", "गोसाईंगंज": "Gosainganj",
    "बख्शीकातालाब": "Bakshi Ka Talab", "इटौंजा": "Itaunja", "गोमतीनगर": "Gomti Nagar", "अमौसी": "Amausi",
    "बांगरमऊ": "Bangarmau",
}
COVERED_DISTRICTS = {"lucknow", "barabanki", "unnao", "sitapur", "hardoi"}


class FeedUnavailable(Exception):
    pass


def india_today():
    return datetime.now(INDIA_TZ).date()


def _json(method, url, **kwargs):
    try:
        response = requests.request(method, url, timeout=(4, 8), **kwargs)
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError) as error:
        raise FeedUnavailable from error


def _shared():
    """The price document every server reads, or None without a database."""
    from . import store  # Imported here: store depends on modules that depend on this one.

    return store._client().collection("kaka_cache").document("prices") if store.enabled() else None


def _saved_text():
    try:
        document = _shared()
        if document is not None:
            found = document.get(timeout=5).to_dict()
            if found:
                return found["data"]
    except Exception:
        log.warning("Could not read the shared prices", exc_info=True)
    return CACHE_FILE.read_text(encoding="utf-8")


def _load():
    try:
        saved = json.loads(_saved_text())
        return {date.fromisoformat(day): (entry["fetched"],
                                          {(market, crop): Decimal(price) for market, crop, price in entry["prices"]})
                for day, entry in saved.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, InvalidOperation):
        return {}  # A missing or damaged cache is simply fetched again.


def _save():
    oldest = india_today() - timedelta(days=KEEP_DAYS)
    saved = {day.isoformat(): {"fetched": fetched,
                               "prices": [[market, crop, str(price)] for (market, crop), price in prices.items()]}
             for day, (fetched, prices) in _reports.items() if day >= oldest}
    try:
        document = _shared()
        if document is not None:
            document.set({"data": json.dumps(saved)}, timeout=5)
    except Exception:
        log.warning("Could not share the prices", exc_info=True)
    try:
        CACHE_FILE.parent.mkdir(exist_ok=True)
        temporary = CACHE_FILE.with_suffix(f".{os.getpid()}.tmp")
        temporary.write_text(json.dumps(saved), encoding="utf-8")
        temporary.replace(CACHE_FILE)
    except OSError:
        log.warning("Could not save the price cache", exc_info=True)


def daily_prices(day: date):
    """One day's prices. A saved copy is used while fresh, or when the feed is down."""
    global _reports
    with _report_lock:
        if _reports is None:
            _reports = _load()
        saved = _reports.get(day)
        lifetime = RECENT_SECONDS if (india_today() - day).days <= 1 else OLDER_SECONDS
        if saved and time() - saved[0] < lifetime:
            return saved[1]
        if time() - _failed.get(day, 0) < RETRY_SECONDS:
            if saved:
                return saved[1]
            raise FeedUnavailable
        if saved and time() - saved[0] < STALE_SECONDS:
            if day not in _refreshing:
                _refreshing.add(day)
                Thread(target=_refresh, args=(day, saved), daemon=True).start()
            return saved[1]
    return _fetch_and_store(day, saved)


def _refresh(day, saved):
    try:
        _fetch_and_store(day, saved)
    except FeedUnavailable:
        pass
    finally:
        _refreshing.discard(day)


def _fetch_and_store(day, saved):
    try:
        result = _fetch_daily_prices(day)
    except (FeedUnavailable, KeyError, TypeError, ValueError) as error:
        with _report_lock:
            _failed[day] = time()
        if saved:
            return saved[1]
        raise FeedUnavailable from error
    with _report_lock:
        _failed.pop(day, None)
        _reports[day] = (time(), result)
        _save()
    return result


def _fetch_daily_prices(day):
    criteria = {"dashboard": "market_details_sp", "date": day.isoformat(),
                "state": [AGMARKNET_STATE_ID], "market": list(MARKETS),
                "commodity": list(AGMARKNET_CROP_IDS.values()), "limit": 100, "format": "json"}
    prices = {}
    # One weighted-modal price per market and crop is expected from this report.
    for page in range(1, 6):
        data = _json("POST", AGMARKNET, json={**criteria, "page": page},
                     headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0"})
        if data.get("status") is False:
            if page == 1 and data.get("message") == "No data available.":
                return {}
            raise FeedUnavailable
        for row in data["data"]["records"]:
            if (row["status"], row["state_name"], row["unit_name_price"]) != (
                "Reported Markets", STATE, "Rs./Quintal",
            ):
                continue
            market = int(row["mkt_id"])
            crop = CROP_KEYS.get(normalized(row["cmdt_name"]))
            try:
                price = Decimal(str(row["modal_price_wt"]))
            except InvalidOperation:
                continue
            if market in MARKETS and crop and price.is_finite() and price > 0:
                key = (market, crop)
                if key in prices and prices[key] != price:
                    raise FeedUnavailable
                prices[key] = price
        if page >= int(data["pagination"]["total_pages"]):
            return prices
    raise FeedUnavailable


def _ors_headers():
    key = os.getenv("ORS_API_KEY", "").strip()
    if not key:
        raise FeedUnavailable
    return {"Authorization": key}


def resolve_place(place):
    village, found, town = place.partition(" near ")
    if found:
        beside = resolve_place(town.strip())
        point = (places.find(village, near=beside)[0] if beside else None) or resolve_place(village.strip())
        if point:
            return point
        # An unfindable village is measured from the town beside it, but never from a mandi: that reads as 0 km.
        return beside if beside not in {mandi.area_point for mandi in MANDIS} else None
    place = HINDI_PLACES.get(normalized(place), place)
    key = normalized(place)
    known = TOWNS.get(key) or PIN_AREAS.get(key)
    if known is None and len(key) >= 6:
        # The same village is often spelled a little differently, such as Ahamamau for Ahmamau.
        close = get_close_matches(key, TOWNS, n=1, cutoff=0.9)
        known = TOWNS[close[0]] if close else None
    if known is not None:
        return known
    if places.outside_district(place):
        return None
    point, districts = places.find(place)
    if point or districts:
        return point  # A repeated name is left for the farmer to settle, not guessed.
    reply = _json("GET", GEOCODE, headers=_ors_headers(), params={
        "text": place, "size": 4, "boundary.country": "IND",
        "layers": "locality,localadmin,neighbourhood,postalcode",
        "boundary.rect.min_lon": 79.9, "boundary.rect.max_lon": 81.8,
        "boundary.rect.min_lat": 26.0, "boundary.rect.max_lat": 28.1,
    })
    try:
        candidates = set()
        for feature in reply["features"]:
            details = feature["properties"]
            if (details.get("confidence", 0) < 0.8 or details.get("layer") not in
                    {"locality", "localadmin", "neighbourhood", "postalcode"}):
                continue
            county = details.get("county")
            if county and normalized(county) not in COVERED_DISTRICTS:
                continue
            if county and county.casefold() in place.casefold():
                # Prefer an explicit district match when place names are repeated.
                priority = 0
            else:
                priority = 1
            longitude, latitude = feature["geometry"]["coordinates"]
            if 79.9 <= longitude <= 81.8 and 26 <= latitude <= 28.1:
                candidates.add((priority, round(longitude, 5), round(latitude, 5)))
        if candidates:
            best_priority = min(item[0] for item in candidates)
            locations = {(longitude, latitude) for priority, longitude, latitude in candidates
                         if priority == best_priority}
            if len(locations) == 1:
                return locations.pop()
    except (KeyError, TypeError, ValueError) as error:
        raise FeedUnavailable from error
    return None


def road_distances(origin):
    reply = _json("POST", ORS, headers=_ors_headers(), json={
        "locations": [origin, *(mandi.area_point for mandi in MANDIS)],
        "sources": [0], "destinations": list(range(1, len(MANDIS) + 1)),
        "metrics": ["distance"], "units": "km",
    })
    try:
        distances, = reply["distances"]
        return {mandi.agmarknet_id: distance for mandi, distance in zip(MANDIS, distances, strict=True)
                if distance is not None and isfinite(distance) and distance >= 0}
    except (KeyError, TypeError, ValueError) as error:
        raise FeedUnavailable from error
