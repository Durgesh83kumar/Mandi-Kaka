from backend import places


def test_villages_are_found_without_the_map_service():
    assert places.find("Mohanlalganj")[0]
    assert places.find("Kanpur") == (None, [])


def test_a_repeated_name_is_asked_about_not_guessed():
    point, districts = places.find("Rahimabad")
    assert point is None and len(districts) > 1
    assert places.find("Sultanpur", near=(80.7108, 26.9222))[0]


def test_another_district_is_not_taken_for_a_village():
    assert places.outside_district("Sultanpur") and places.outside_district("Rae Bareli")
    assert not places.outside_district("Sultanpur near Malihabad")
    assert not places.outside_district("Mohanlalganj")


def test_a_village_beside_a_town_is_never_placed_on_the_mandi(monkeypatch):
    from backend import market

    monkeypatch.setattr(market, "_ors_headers", lambda: {})
    monkeypatch.setattr(market, "_json", lambda *a, **k: {"features": []})
    assert market.resolve_place("Nosuchvillage near Lucknow") is None
    assert market.resolve_place("Mohanlalganj near Lucknow") == (80.9824, 26.6798)
