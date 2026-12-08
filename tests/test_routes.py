import os
from math import isfinite

from backend.catalog import MANDIS, TEST_ORIGIN


ORS_MATRIX = "https://api.heigit.org/openrouteservice/v2/matrix/driving-car"


def test_road_distance_to_lucknow_mandis(setting, api_json):
    key = setting("ORS_API_KEY")
    override = os.getenv("ROUTE_ORIGIN")
    origin = tuple(map(float, override.split(","))) if override else TEST_ORIGIN
    assert len(origin) == 2 and -180 <= origin[0] <= 180 and -90 <= origin[1] <= 90, (
        "Set ROUTE_ORIGIN as longitude,latitude"
    )
    result = api_json("POST", ORS_MATRIX, headers={"Authorization": key}, json={
        "locations": [origin, *(mandi.area_point for mandi in MANDIS)],
        "sources": [0],
        "destinations": list(range(1, len(MANDIS) + 1)),
        "metrics": ["distance", "duration"],
        "units": "km",
    })
    distances, = result["distances"]
    durations, = result["durations"]
    missing = []
    print(f"Road routes from {origin} to approximate mandi-area points")
    for mandi, distance, seconds in zip(MANDIS, distances, durations, strict=True):
        if any(value is None or not isfinite(value) or value <= 0 for value in (distance, seconds)):
            missing.append(mandi.name)
            continue
        print(f"{mandi.name}, {mandi.district} | {distance:.1f} km | {seconds / 60:.1f} min")
    assert not missing, f"No valid road route for: {', '.join(missing)}"
