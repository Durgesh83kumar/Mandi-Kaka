"""Usage records, limits and the admin panel. Uses in-memory storage, never the real database."""
import pytest
from fastapi.testclient import TestClient

from app import app
from backend import usage
from backend.kaka import Memory

DEVICE = "0123456789abcdef0123456789abcdef"


@pytest.fixture(autouse=True)
def memory_storage(monkeypatch):
    storage = usage.Memory()
    monkeypatch.setattr(usage, "_db", lambda: storage)
    monkeypatch.setattr(usage, "_total", (0.0, 0))
    monkeypatch.setenv("ADMIN_PASSWORD", "test-password")
    return storage


def finish_call(user="d_one", label="Device one"):
    record = usage.CallLog(user, label, "web")
    farmer = Memory(crop="Potato", place="Chinhat", origin=(81.0, 26.8))
    record.lookup(farmer, {"status": "prices_only", "place_status": "found"})
    record.turn("हेल्पलाइन एक चार चार एक छह", [900])
    record.finish()
    return record


def test_a_call_is_counted_for_its_user():
    finish_call()
    data = usage.overview()
    assert data["today"]["calls"] == 1 and data["today"]["users"] == 1
    assert data["crops"] == [("Potato", 1)] and data["villages"] == [("Chinhat", 1)]
    assert data["attention"]["wrong_amounts"] == 1 and data["attention"]["distress"] == 1
    assert data["users"][0]["calls"] == 1


def test_limits_blocking_and_the_off_switch():
    assert usage.refusal("d_one") is None
    usage.set_limits({"user_calls": 1})
    finish_call()
    assert usage.refusal("d_one")
    assert usage.refusal("d_two") is None
    usage.set_blocked("d_one", True)
    assert usage.refusal("d_one")
    usage.set_limits({"enabled": False})
    assert usage.refusal("d_two")


def test_phone_numbers_are_not_kept():
    user, label = usage.phone_user("919876543210")
    assert label == "Phone ••3210" and "9876543210" not in user
    assert usage.phone_user("09876543210")[0] == user


def test_only_the_caller_can_rate_a_call():
    record = finish_call(*usage.device_user(DEVICE))
    client = TestClient(app)
    body = {"call": record.id, "device": DEVICE, "value": "up"}
    assert client.post("/api/feedback", json={**body, "device": "f" * 32}).status_code == 404
    assert client.post("/api/feedback", json=body).status_code == 204
    assert usage.overview()["helpful"] == {"percent": 100, "ratings": 1}


def test_admin_needs_the_password():
    finish_call()
    client = TestClient(app, base_url="https://testserver")
    assert client.get("/api/admin/overview").status_code == 401
    assert client.delete("/api/admin/users/d_one").status_code == 401
    assert client.post("/api/admin/login", json={"password": "wrong"}).status_code == 401
    assert client.post("/api/admin/login", json={"password": "test-password"}).status_code == 204
    assert client.get("/api/admin/overview").json()["today"]["calls"] == 1
    assert client.delete("/api/admin/users/d_one").status_code == 204
    assert client.get("/api/admin/overview").json()["today"]["calls"] == 0


def test_repeated_wrong_passwords_are_stopped():
    client = TestClient(app)
    for _ in range(10):
        assert client.post("/api/admin/login", json={"password": "no"}).status_code == 401
    assert client.post("/api/admin/login", json={"password": "test-password"}).status_code == 429


def test_without_a_password_there_is_no_panel(monkeypatch):
    monkeypatch.delenv("ADMIN_PASSWORD")
    assert TestClient(app).get("/admin").status_code == 404


def test_extra_money_compares_the_best_mandi_with_the_nearest():
    rows = [{"distance_km": 10, "sale_value": 10000, "old_report": False},
            {"distance_km": 40, "sale_value": 16000, "old_report": False},
            {"distance_km": 90, "sale_value": 90000, "old_report": True}]
    assert usage.extra_money({"rows": rows}) == {"amount": 6000, "after_freight": False}
    assert usage.extra_money({"rows": [{"distance_km": 5, "old_report": False}]}) is None
    rows[0]["net"], rows[1]["net"] = 9700, 14500
    assert usage.extra_money({"rows": rows[:2]}) == {"amount": 4800, "after_freight": True}
    record = usage.CallLog("d_gain", "Device gain", "web")
    record.lookup(Memory(crop="Potato"), {"rows": rows[:2]})
    record.finish()
    assert usage.overview()["benefit"] == {"pointed_out": 4800, "compared": 1, "better": 1, "average": 4800}


def test_a_dropped_call_still_remembers_the_farmer():
    record = usage.CallLog("d_drop", "Device drop", "web")
    record.save()
    record.lookup(Memory(name="रामू", crop="Potato"), {"status": "saved"})
    record.save()  # The connection drops here: finish() is never called.
    assert usage.name_of("d_drop") == "रामू"
    record.finish()
    user = next(u for u in usage.overview()["users"] if u["id"] == "d_drop")
    assert user["calls"] == 1
