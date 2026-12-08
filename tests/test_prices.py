from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from math import isfinite
from time import sleep

import pytest

from backend.catalog import AGMARKNET_CROP_IDS, AGMARKNET_STATE_ID, CROPS, MANDIS, STATE


DATA_GOV_URL = "https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070"
AGMARKNET_URL = "https://api.agmarknet.gov.in/v1/dashboard-data/"
AGMARKNET_HEADERS = {"Accept": "application/json", "User-Agent": "Mozilla/5.0"}
CEDA_URL = "https://api.ceda.ashoka.edu.in/v1/agmarknet"


def name_key(name):
    key = "".join(character for character in name.strip().casefold().removesuffix(" apmc")
                  if character.isalnum())
    return {
        "banthra": "banthara",
        "biswan": "viswan",
        "mahmudabad": "mehmoodabad",
        "mahmoodabad": "mehmoodabad",
        "mehmudabad": "mehmoodabad",
        "commonpaddy": "paddycommon",
    }.get(key, key)


MARKETS_BY_NAME = {name_key(mandi.name): mandi for mandi in MANDIS}
CROPS_BY_NAME = {name_key(crop): crop for crop in CROPS}
DISTRICTS = tuple(dict.fromkeys(mandi.district for mandi in MANDIS))


@pytest.fixture(scope="session")
def days():
    india_time = timezone(timedelta(hours=5, minutes=30))
    today = datetime.now(india_time).date()
    return tuple(today - timedelta(days=offset) for offset in range(9, -1, -1))


def add_quote(quotes, market, crop, day, raw_price, variety=""):
    try:
        price = float(raw_price)
    except (TypeError, ValueError):
        return
    if isfinite(price) and price > 0:
        quotes[market, crop, day].add((variety, price))


def report_prices(source, days, quotes, price_label="modal"):
    print(f"\n{source} | {days[0]} to {days[-1]} (India time)")
    for mandi in MANDIS:
        for crop in CROPS:
            reported = [day for day in days if quotes.get((mandi.name, crop, day))]
            missing = ", ".join(day.isoformat() for day in days if day not in reported)
            print(f"{mandi.name} | {crop} | {len(reported)}/{len(days)} days | "
                  f"today: {'reported' if days[-1] in reported else 'missing'} | "
                  f"missing: {missing or 'none'}")
            for day in reported:
                for variety, price in sorted(quotes[mandi.name, crop, day]):
                    age = (days[-1] - day).days
                    detail = f"{variety} | " if variety else ""
                    print(f"  {day} | {age} day(s) old | {detail}{price_label} {price:g}")
    assert quotes, f"{source} returned no valid prices for the selected markets and dates"


def test_data_gov_price_snapshot(setting, api_json, days):
    key = setting("DATA_GOV_IN_API_KEY")
    quotes = defaultdict(set)
    page_size = 500
    for district in DISTRICTS:
        offset = 0
        while True:
            payload = api_json("GET", DATA_GOV_URL, params={
                "api-key": key, "format": "json", "limit": page_size, "offset": offset,
                "filters[state]": STATE, "filters[district]": district,
            })
            rows = payload["records"]
            for row in rows:
                mandi = MARKETS_BY_NAME.get(name_key(row["market"]))
                crop = CROPS_BY_NAME.get(name_key(row["commodity"]))
                if mandi and crop and name_key(mandi.district) == name_key(row["district"]):
                    day = datetime.strptime(row["arrival_date"], "%d/%m/%Y").date()
                    if day in days:
                        add_quote(quotes, mandi.name, crop, day, row["modal_price"], row["variety"])
            offset += len(rows)
            if len(rows) < page_size:
                break
    report_prices("data.gov.in snapshot", days, quotes)


def test_agmarknet_daily_history(api_json, days):
    markets = {mandi.agmarknet_id: mandi.name for mandi in MANDIS}
    quotes = defaultdict(set)
    errors = []
    for day in days:
        filters = {
            "dashboard": "market_details_sp", "date": day.isoformat(),
            "state": [AGMARKNET_STATE_ID], "market": list(markets),
            "commodity": list(AGMARKNET_CROP_IDS.values()), "limit": 100, "page": 1, "format": "json",
        }
        try:
            while True:
                sleep(1.5)
                payload = api_json("POST", AGMARKNET_URL, headers=AGMARKNET_HEADERS,
                                   retry_rate_limit=True, json=filters)
                if payload.get("status") is False:
                    if payload.get("message") == "No data available.":
                        break
                    raise RuntimeError("Agmarknet did not return a successful daily report")
                for row in payload["data"]["records"]:
                    if (row["status"], row["state_name"], row["unit_name_price"]) != (
                        "Reported Markets", STATE, "Rs./Quintal",
                    ):
                        continue
                    mandi = markets.get(int(row["mkt_id"]))
                    crop = CROPS_BY_NAME.get(name_key(row["cmdt_name"]))
                    if mandi and crop:
                        add_quote(quotes, mandi, crop, day, row["modal_price_wt"])
                if filters["page"] >= int(payload["pagination"]["total_pages"]):
                    break
                filters["page"] += 1
        except RuntimeError as error:
            errors.append(f"{day}: {error}")
    for error in errors:
        print(error)
    print(f"Agmarknet coverage: {len(quotes)} market-crop-day combinations, "
          f"{len({day for _, _, day in quotes})}/{len(days)} dates with prices, "
          f"{sum(day == days[-1] for _, _, day in quotes)} combinations today")
    report_prices("Agmarknet daily reports", days, quotes, price_label="weighted modal INR/quintal")
    assert not errors, f"Agmarknet failed to deliver {len(errors)} daily report(s); see output"


def test_ceda_price_history(setting, api_json, days):
    headers = {"Authorization": f"Bearer {setting('CEDA_API_KEY')}"}

    def ceda(method, endpoint, **kwargs):
        payload = api_json(method, f"{CEDA_URL}/{endpoint}", headers=headers,
                           retry_rate_limit=True, **kwargs)
        output = payload.get("output", {})
        assert output.get("type") == "success", f"CEDA {endpoint} did not report success"
        return output["data"]

    crop_ids = {name_key(row["commodity_name"]): row["commodity_id"]
                for row in ceda("GET", "commodities")}
    ceda_crop_names = {"Paddy (Common)": "Paddy(Dhan)(Common)"}
    districts = {name_key(row["census_district_name"]): row
                 for row in ceda("GET", "geographies")
                 if name_key(row["census_state_name"]) == name_key(STATE)}
    locations = [districts[name_key(district)] for district in DISTRICTS]
    district_ids = [row["census_district_id"] for row in locations]
    state_id = locations[0]["census_state_id"]
    quotes = defaultdict(set)
    for crop in CROPS:
        ceda_crop_name = ceda_crop_names.get(crop, crop)
        commodity_id = crop_ids.get(name_key(ceda_crop_name))
        if commodity_id is None:
            print(f"CEDA commodity catalog has no exact match for {ceda_crop_name}")
            continue
        rows = ceda("POST", "prices", json={
            "commodity_id": commodity_id, "state_id": state_id, "district_id": district_ids,
            "from_date": days[0].isoformat(), "to_date": days[-1].isoformat(),
        })
        print(f"CEDA returned {len(rows)} price rows for {crop} across the requested districts")
        market_names = {}
        reported_districts = {row["census_district_id"] for row in rows if row.get("market_id")}
        for district_id in sorted(reported_districts):
            for market in ceda("POST", "markets", json={
                "commodity_id": commodity_id, "state_id": state_id,
                "district_id": district_id, "indicator": "price",
            }):
                market_names[market["market_id"]] = name_key(market["market_name"])
        for row in rows:
            mandi = MARKETS_BY_NAME.get(market_names.get(row.get("market_id")))
            day = date.fromisoformat(row["date"][:10])
            if mandi and day in days:
                add_quote(quotes, mandi.name, crop, day, row.get("modal_price"))
    report_prices("CEDA history", days, quotes)
