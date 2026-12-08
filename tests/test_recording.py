from backend import usage


def _empty_database(monkeypatch):
    monkeypatch.setattr(usage.store, "enabled", lambda: False)
    monkeypatch.setattr(usage, "_memory", usage.Memory())


def test_a_call_can_be_read_and_is_removed_with_its_user(monkeypatch):
    _empty_database(monkeypatch)
    call = usage.CallLog("d_test", "Device test", "web")
    call.words.add("farmer", "आलू का ")
    call.words.add("farmer", "भाव?")
    call.save()  # Saved during the call, in case it is cut off.
    assert [line["text"] for line in usage.transcript(call.id)["lines"]] == ["आलू का भाव?"]

    usage.forget("d_test")
    assert usage.transcript(call.id) is None


def test_the_admin_list_says_which_call_to_open(monkeypatch):
    _empty_database(monkeypatch)
    call = usage.CallLog("d_test", "Device test", "web")
    call.finish()
    assert [item["id"] for item in usage.overview()["calls"]] == [call.id]
