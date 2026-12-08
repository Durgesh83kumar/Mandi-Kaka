"""Hindi number words: write amounts for Kaka to read, and check the amounts he says."""
import re

ONES = """शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस
बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस
छत्तीस सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस
उनचास पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरसठ चौंसठ
पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर
अठहत्तर उनासी अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानवे
बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे""".split()
assert len(ONES) == 100


def _plain(word):
    """Ignore the spelling differences that do not change a number."""
    return word.replace("ँ", "ं").replace("़", "")


VALUES = {_plain(word): value for value, word in enumerate(ONES)}
VALUES.update({_plain(word): value for word, value in {
    "पांच": 5, "छः": 6, "छै": 6, "छे": 6, "दुइ": 2, "दुई": 2, "तीनि": 3, "चारि": 4, "पन्द्रह": 15, "अट्ठारह": 18,
    "उन्तीस": 29, "उन्नतीस": 29, "चौबिस": 24, "छब्बिस": 26,
}.items()})
# "तीस सौ" style multipliers and the spoken fractions.
SCALES = {_plain("सौ"): 100, _plain("हज़ार"): 1000, _plain("लाख"): 100_000}
FRACTIONS = {_plain("सवा"): 0.25, _plain("साढ़े"): 0.5, _plain("पौने"): -0.25}
WHOLE_FRACTIONS = {_plain("डेढ़"): 1.5, _plain("ढाई"): 2.5, _plain("अढ़ाई"): 2.5}
TOKEN = re.compile(r"\d[\d,]*(?:\.\d+)?|[ऀ-ॣॱ-ॿ]+")


def to_words(value):
    """800 -> आठ सौ, 3200 -> तीन हज़ार दो सौ. Paise are rounded away."""
    value = round(float(value))
    if value < 0:
        return "घाटा " + to_words(-value)
    if value < 100:
        return ONES[value]
    parts = []
    for size, name in ((100_000, "लाख"), (1000, "हज़ार"), (100, "सौ")):
        count, value = divmod(value, size)
        if count:
            parts.append(f"{to_words(count)} {name}")
    if value:
        parts.append(ONES[value])
    return " ".join(parts)


def _split_joined(tokens):
    """Captions sometimes join two number words, such as सौसड़सठ."""
    for token in tokens:
        for scale in ("सौ", "हज़ार", "हजार", "लाख"):
            rest = token[len(scale):]
            if token.startswith(scale) and _plain(rest) in VALUES:
                yield scale
                yield rest
                break
        else:
            yield token


def spoken_numbers(text):
    """Every number in a sentence, whether written in digits or in words."""
    found = []
    total = current = 0.0
    fraction = 0.0
    active = False

    def finish():
        nonlocal total, current, fraction, active
        if active:
            found.append(total + current)
        total = current = fraction = 0.0
        active = False

    for raw in _split_joined(TOKEN.findall(text)):
        word = _plain(raw)
        if raw[0].isdigit():
            number = float(raw.replace(",", ""))
        else:
            number = VALUES.get(word, WHOLE_FRACTIONS.get(word))
        if word in FRACTIONS:
            finish()
            fraction = FRACTIONS[word]
        elif word in SCALES:
            scale = SCALES[word]
            multiplier = (current or 1) + fraction
            fraction = 0.0
            if scale >= 1000:
                total += multiplier * scale
                current = 0.0
            else:
                current = multiplier * scale
            active = True
        elif number is not None:
            # A small number after हज़ार or सौ completes it; otherwise it starts a new one.
            if active and current % 100 == 0 and (current >= 100 or total) and number < 100:
                current += number
            else:
                held = fraction
                finish()
                fraction, current, active = held, float(number), True
        else:
            finish()
    finish()
    return found


def wrong_distances(text, allowed):
    """Distances Kaka said that the map did not give."""
    found = []
    for match in re.finditer("किलोमीटर|किमी", text):
        numbers = spoken_numbers(text[max(0, match.start() - 40):match.start()])
        if numbers and not any(abs(numbers[-1] - value) <= 1 for value in allowed):
            found.append(numbers[-1])
    return found


def correction(wrong):
    """What Kaka is told when a figure he said is not in the data."""
    said = ", ".join(f"{number:g}" for number in wrong)
    return (f"(जाँच: आपने {said} कहा, जो आँकड़ों में नहीं है। जरूरत हो तो किसान की जगह के साथ mandi_lookup चलाइए, "
            "फिर नतीजे से सही रकम या दूरी एक छोटे वाक्य में "
            "फिर से बताइए, किसान की बोली में। सही न पता हो तो कहिए कि कार्ड पर देख लें या मंडी में पूछ लें।)")


NEARNESS = re.compile("पास पड़|पास मा |पास में |नजदीक|नज़दीक|सबसे पास|लगे पड़")
FUTURE = ("होई", "होगा", "होइ", "बढ़ी", "बढ़ेगा", "घटी", "घटेगा", "भविष्य")


def note_days(result, days):
    """Remember which days each mandi actually reported, from a lookup result."""
    for row in result.get("rows", []):
        reports = [row, *row.get("earlier_reports", [])]
        days.setdefault(row["mandi"], set()).update(r["say_day"] for r in reports if r.get("say_day"))


def wrong_claims(text, days, knows_distances):
    """Claims in words: a mandi called near with no distance, or priced on a day it did not report."""
    claims = []
    if any(mark in text for mark in HELPLINES):
        return claims
    if not knows_distances and NEARNESS.search(text):
        claims.append("बिना दूरी देखे किसी मंडी को पास बताया")
    for clause in re.split("[।?!,]| और | अउर ", text):
        named = [mandi for mandi in days if mandi in clause]
        if len(named) != 1 or any(word in clause for word in FUTURE):
            continue
        words = set(TOKEN.findall(clause))
        for day in ("आज", "कल"):
            if day in words and day not in days[named[0]]:
                claims.append(f"{named[0]} का भाव '{day}' का नहीं है")
    return claims


def claim_correction(claims):
    return (f"(जाँच: {'; '.join(claims)}। जरूरत हो तो गाँव के साथ mandi_lookup चलाइए, और एक छोटे वाक्य में सही बात "
            "किसान की बोली में कहिए।)")


def collect(value, into):
    """Gather every number from a lookup result."""
    if isinstance(value, bool) or value is None:
        return into
    if isinstance(value, (int, float)):
        into.add(round(abs(float(value)), 2))
    elif isinstance(value, dict):
        for item in value.values():
            collect(item, into)
    elif isinstance(value, (list, tuple)):
        for item in value:
            collect(item, into)
    return into


# A reply about someone's safety is never second-guessed or interrupted.
HELPLINES = ("14416", "112", "एक चार चार एक छह", "१४४१६", "११२", "एक एक दो")


def unsupported(text, allowed):
    """Amounts of 100 or more that Kaka said but neither the data nor the farmer gave."""
    def known(number):
        # Rounding to the nearest rupee, or "लगभग", is not an error.
        return any(abs(number - value) <= max(1.0, value * 0.006) for value in allowed)

    if any(mark in text for mark in HELPLINES):
        return []
    return [number for number in spoken_numbers(text)
            if number >= 100 and number not in (2025, 2026, 2027) and not known(number)]
