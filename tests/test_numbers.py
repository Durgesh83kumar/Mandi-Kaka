import pytest

from backend.numbers import note_days, spoken_numbers, to_words, unsupported, wrong_claims, wrong_distances


@pytest.mark.parametrize("value", [*range(0, 100), 100, 101, 800, 1306, 1450, 2854, 3200, 7700, 16000, 60000,
                                   114746, 250000])
def test_words_read_back_as_the_same_number(value):
    assert spoken_numbers(to_words(value)) == [value]


@pytest.mark.parametrize("sentence, expected", [
    ("लखनऊ मा आठ सौ रुपया कुंतल रहा", [800]),
    ("बत्तीस सौ रुपया", [3200]),
    ("हाथ मा सतहत्तर सौ रुपया बची", [7700]),
    ("साढ़े सात सौ किलो", [750]),
    ("डेढ़ हजार रुपया", [1500]),
    ("भाव ₹2,854 रहा", [2854]),
    ("5 तारीख का भाव आठ सौ", [5, 800]),
    ("दो हज़ार सात सौसड़सठ रुपये", [2767]),
    ("हम सौदा करब", []),
])
def test_reads_the_ways_amounts_are_spoken(sentence, expected):
    assert spoken_numbers(sentence) == expected


def test_flags_nearness_without_distance_and_wrong_days():
    days = {}
    note_days({"rows": [{"mandi": "बाराबंकी", "say_day": "कल", "earlier_reports": [{"say_day": "5 तारीख"}]}]}, days)
    assert wrong_claims("बाराबंकी मा आज भाव पाँच सौ रहा", days, True)
    assert wrong_claims("बाराबंकी मा कल भाव पाँच सौ रहा", days, True) == []
    assert wrong_claims("कल बाराबंकी मा का होई, ई कोऊ नाहीं जानत", {"बाराबंकी": set()}, True) == []
    assert wrong_claims("बंथरा पास पड़ी", {}, False)
    assert wrong_claims("बंथरा पास पड़ी", {}, True) == []


def test_a_distance_must_be_a_real_road_distance():
    assert wrong_distances("लखनऊ लगभग दस किलोमीटर है", []) == [10]
    assert wrong_distances("लखनऊ लगभग चौबीस किलोमीटर है", [24.4]) == []


def test_never_interrupts_a_safety_message():
    for message in ("खतरा होय तौ 112 मिलावा", "एक चार चार एक छह पर फोन करौ, पास पड़ोस मा बताओ"):
        assert unsupported(message, set()) == []
        assert wrong_claims(message, {}, False) == []


def test_flags_only_amounts_the_data_does_not_hold():
    allowed = {800.0, 564.11, 20.0, 16000.0}
    assert unsupported("आठ सौ रुपया, कुल सोलह हजार, संडीला पाँच सौ चौंसठ", allowed) == []
    assert unsupported("लखनऊ मा नौ सौ रुपया", allowed) == [900]
