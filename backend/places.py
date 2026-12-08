"""Villages and towns of the five covered districts, so finding one needs no map service.

places.txt holds name|district|longitude|latitude, taken from GeoNames (geonames.org, CC BY 4.0).
"""
import re
from functools import lru_cache
from math import cos, hypot, radians
from pathlib import Path

DISTRICTS = {"lucknow": "Lucknow", "barabanki": "Barabanki", "unnao": "Unnao", "sitapur": "Sitapur", "hardoi": "Hardoi"}
SAME_PLACE_KM = 5
# Other Uttar Pradesh districts. Said alone, such a name means the district, not a village of ours.
OTHER_DISTRICTS = """agra aligarh ambedkarnagar amethi amroha auraiya ayodhya azamgarh baghpat bahraich ballia
balrampur banda bareilly basti bhadohi bijnor budaun bulandshahr chandauli chitrakoot deoria etah etawah
faizabad farrukhabad fatehpur firozabad ghaziabad ghazipur gonda gorakhpur hamirpur hapur hathras jalaun
jaunpur jhansi kannauj kanpur kasganj kaushambi kushinagar lakhimpur lalitpur maharajganj mahoba mainpuri
mathura mau meerut mirzapur moradabad muzaffarnagar pilibhit pratapgarh prayagraj raebareli rampur
saharanpur sambhal shahjahanpur shamli shravasti siddharthnagar sonbhadra sultanpur varanasi""".split()
NEARBY_KM = 25


def spelling(name):
    """One key for the usual ways of writing a village name in English letters."""
    key = re.sub("[^a-z]", "", name.casefold())
    for written, plain in (("ee", "i"), ("oo", "u"), ("w", "v")):
        key = key.replace(written, plain)
    return re.sub(r"(.)\1+", r"\1", key)


@lru_cache(maxsize=1)
def _index():
    index = {}
    for line in (Path(__file__).with_name("places.txt")).read_text(encoding="utf-8").splitlines():
        name, district, longitude, latitude = line.split("|")
        index.setdefault(spelling(name), []).append((district, (float(longitude), float(latitude))))
    return index


def _apart(first, second):
    return hypot((first[0] - second[0]) * 111 * cos(radians(first[1])), (first[1] - second[1]) * 111)


def outside_district(place):
    return spelling(place.casefold().replace("district", "")) in {spelling(name) for name in OTHER_DISTRICTS}


def find(place, near=None):
    """(point, []) when one place is meant; (None, districts) when the name repeats; (None, []) when unknown."""
    words = re.findall("[a-z]+", place.casefold())
    named = [DISTRICTS[word] for word in words if word in DISTRICTS]
    rest = [word for word in words if word not in DISTRICTS and word not in ("district", "jila", "zila")]
    # "Lucknow" alone is a place; "Kakori, Lucknow" is a place with its district.
    matches = _index().get(spelling("".join(rest or words)), [])
    if named and rest:
        matches = [match for match in matches if match[0] == named[-1]]
    if not matches:
        return None, []
    if near:
        # Of the namesakes, the one beside the town the farmer mentioned.
        distance, point = min((_apart(near, point), point) for _, point in matches)
        return (point, []) if distance <= NEARBY_KM else (None, sorted({district for district, _ in matches}))
    # One spot written twice is one place. Real namesakes are asked about, never guessed.
    if all(_apart(matches[0][1], point) <= SAME_PLACE_KM for _, point in matches):
        return matches[0][1], []
    return None, sorted({district for district, _ in matches})
