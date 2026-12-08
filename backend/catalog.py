from typing import NamedTuple


STATE = "Uttar Pradesh"
AGMARKNET_STATE_ID = 34
AGMARKNET_CROP_IDS = {"Potato": 24, "Wheat": 1, "Tomato": 65, "Paddy (Common)": 2, "Onion": 23}
CROPS = tuple(AGMARKNET_CROP_IDS)
CROP_NAMES = {"Potato": "आलू", "Wheat": "गेहूँ", "Tomato": "टमाटर",
              "Paddy (Common)": "साधारण धान", "Onion": "प्याज़"}
TEST_ORIGIN = (80.9462, 26.8467)  # Central Lucknow, longitude then latitude


class Mandi(NamedTuple):
    name: str
    hindi: str
    district: str
    agmarknet_id: int
    area_point: tuple[float, float]


# Approximate market-area coordinates for the Lucknow pilot.
MANDIS = (
    Mandi("Lucknow", "लखनऊ", "Lucknow", 315, (80.918, 26.905)),
    Mandi("Banthara", "बंथरा", "Lucknow", 2224, (80.825, 26.716)),
    Mandi("Barabanki", "बाराबंकी", "Bara Banki", 301, (81.194, 26.938)),
    Mandi("Safdarganj", "सफ़दरगंज", "Bara Banki", 1760, (81.327, 26.907)),
    Mandi("Unnao", "उन्नाव", "Unnao", 1143, (80.491, 26.547)),
    Mandi("Purwa", "पुरवा", "Unnao", 2217, (80.775, 26.458)),
    Mandi("Sitapur", "सीतापुर", "Sitapur", 324, (80.683, 27.568)),
    Mandi("Viswan", "बिसवां", "Sitapur", 2228, (81.000, 27.490)),
    Mandi("Mehmoodabad", "महमूदाबाद", "Sitapur", 1774, (81.116, 27.292)),
    Mandi("Sandila", "संडीला", "Hardoi", 1775, (80.513, 27.077)),
)

CHINHAT_POINT = (81.03477, 26.87449)

# Post office areas for the pilot, using approximate locality points for routing.
PIN_AREAS = {
    "226001": TEST_ORIGIN,
    "226028": CHINHAT_POINT,
    "225001": (81.194, 26.938),
    "225412": (81.327, 26.907),
    "261001": (80.683, 27.568),
    "241204": (80.513, 27.077),
}
