"""Who used Kaka, how much and for what, plus daily limits. The words of each call are kept apart from the counts, for a week.

Kept in Firestore when it is configured, otherwise in this server's memory.
"""
import hashlib
import hmac
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Lock, Thread
from time import time
from uuid import uuid4

from . import store
from .market import INDIA_TZ
from .recording import KEEP_DAYS, Transcript

USERS, CALLS, CONFIG = "kaka_users", "kaka_calls", "kaka_config"
AUDIO, WORDS = "kaka_audio", "kaka_transcripts"
DEFAULTS = {"enabled": True, "user_calls": 10, "user_minutes": 30, "all_calls": 200, "max_call_minutes": 10}
DEVICE = re.compile(r"[A-Za-z0-9-]{16,64}")
HELPLINE = ("14416", "एक चार चार एक छह")
# Estimates for the cost card. Gemini Live is about $0.023 a minute (third-party figure).
GEMINI_RUPEES_PER_MINUTE = 0.023 * float(os.getenv("USD_INR", "85"))
PHONE_RUPEES_PER_MINUTE = 0.5
log = logging.getLogger(__name__)


class Memory:
    def __init__(self):
        self.data = {}

    def get(self, collection, key):
        value = self.data.get(collection, {}).get(key)
        return dict(value) if value else None

    def set(self, collection, key, value):
        self.data.setdefault(collection, {})[key] = dict(value)

    def delete(self, collection, key):
        self.data.get(collection, {}).pop(key, None)

    def since(self, collection, field, value, limit=2000):
        items = [(key, dict(item)) for key, item in self.data.get(collection, {}).items() if item.get(field, 0) >= value]
        return sorted(items, key=lambda pair: pair[1][field], reverse=True)[:limit]

    def before(self, collection, field, value, limit=100):
        return [(key, dict(item)) for key, item in self.data.get(collection, {}).items()
                if item.get(field, 0) < value][:limit]

    def where(self, collection, field, value):
        return [(key, dict(item)) for key, item in self.data.get(collection, {}).items() if item.get(field) == value]


def _filter(field, operator, value):
    from google.cloud.firestore_v1.base_query import FieldFilter

    return FieldFilter(field, operator, value)


class Firestore:
    def __init__(self, client):
        self.client = client

    def get(self, collection, key):
        return self.client.collection(collection).document(key).get(timeout=8).to_dict()

    def set(self, collection, key, value):
        self.client.collection(collection).document(key).set(value, timeout=8)

    def delete(self, collection, key):
        self.client.collection(collection).document(key).delete(timeout=8)

    def since(self, collection, field, value, limit=2000):
        query = (self.client.collection(collection).where(filter=_filter(field, ">=", value))
                 .order_by(field, direction="DESCENDING").limit(limit))
        return [(item.id, item.to_dict()) for item in query.stream(timeout=15)]

    def before(self, collection, field, value, limit=100):
        query = self.client.collection(collection).where(filter=_filter(field, "<", value)).limit(limit)
        return [(item.id, item.to_dict()) for item in query.stream(timeout=15)]

    def where(self, collection, field, value):
        query = self.client.collection(collection).where(filter=_filter(field, "==", value)).limit(500)
        return [(item.id, item.to_dict()) for item in query.stream(timeout=15)]


_memory = Memory()


def _db():
    return Firestore(store._client()) if store.enabled() else _memory


def day_start(days_ago=0):
    now = datetime.now(INDIA_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    return (now - timedelta(days=days_ago)).timestamp()


def device_user(device):
    if not isinstance(device, str) or not DEVICE.fullmatch(device):
        return "d_unknown", "Unknown device"
    digest = hashlib.sha256(device.encode()).hexdigest()
    return f"d_{digest[:20]}", f"Device {digest[:4]}"


def phone_user(number):
    """The number itself is never kept: only a keyed fingerprint and its last four digits."""
    digits = re.sub(r"\D", "", str(number or ""))
    if len(digits) < 6:
        return "p_unknown", "Phone (no number)"
    secret = os.getenv("PHONE_KEY", "kaka").encode()
    return f"p_{hmac.new(secret, digits[-10:].encode(), 'sha256').hexdigest()[:20]}", f"Phone ••{digits[-4:]}"


def limits():
    try:
        saved = _db().get(CONFIG, "limits") or {}
    except Exception:
        log.warning("Could not read the limits", exc_info=True)
        saved = {}
    return {**DEFAULTS, **{key: saved[key] for key in DEFAULTS if key in saved}}


def set_limits(changes):
    value = limits()
    for key, new in changes.items():
        if key == "enabled":
            value[key] = bool(new)
        elif key in DEFAULTS:
            value[key] = max(1, min(int(new), 100_000))
    _db().set(CONFIG, "limits", value)
    return value


_total = (0.0, 0)  # (counted at, calls today). Reading every call is slow, so it is reused for a minute.


def _today_total():
    global _total
    counted_at, count = _total
    if time() - counted_at > 60:
        count = len(_db().since(CALLS, "started", day_start()))
        _total = (time(), count)
    return count


def refusal(user):
    """Why this user may not start a call now, or None. A storage fault never blocks a farmer."""
    try:
        # The reads run together: one after another they were too slow for a waiting caller.
        with ThreadPoolExecutor(4) as pool:
            reading_rules = pool.submit(limits)
            reading_user = pool.submit(_db().get, USERS, user)
            reading_mine = pool.submit(_db().where, CALLS, "user", user)
            reading_total = pool.submit(_today_total)
            rules = reading_rules.result()
        if not rules["enabled"]:
            return "अभी काका आराम कर रहे हैं। थोड़ी देर में फिर कोशिश करें।"
        if (reading_user.result() or {}).get("blocked"):
            return "इस फ़ोन से बात करना बंद किया गया है।"
        mine = [item for _, item in reading_mine.result() if item["started"] >= day_start()]
        if len(mine) >= rules["user_calls"] or sum(i["seconds"] for i in mine) >= rules["user_minutes"] * 60:
            return "आज की बातचीत पूरी हो गई। कल फिर बात करेंगे।"
        if reading_total.result() >= rules["all_calls"]:
            return "आज काका बहुत व्यस्त रहे। कल फिर कोशिश करें।"
    except Exception:
        log.warning("Could not check the limits", exc_info=True)
    return None


def extra_money(result):
    """How much more the best mandi would pay than the nearest one, for this farmer's quantity.

    Needs their place and quantity. Old reports are not compared. Freight is taken off only when the
    farmer gave it for both mandis. Returns None when no honest comparison is possible.
    """
    rows = [row for row in result.get("rows", [])
            if not row.get("old_report") and "distance_km" in row and "sale_value" in row]
    if not rows:
        return None
    nearest = min(rows, key=lambda row: row["distance_km"])
    with_freight = "net" in nearest
    usable = [row for row in rows if not with_freight or "net" in row]
    field = "net" if with_freight else "sale_value"
    best = max(usable, key=lambda row: row[field])
    return {"amount": round(best[field] - nearest[field]), "after_freight": with_freight}


def name_of(user):
    try:
        return (_db().get(USERS, user) or {}).get("name")
    except Exception:
        log.warning("Could not read the user's name", exc_info=True)
        return None


def village_of(user):
    try:
        village = (_db().get(USERS, user) or {}).get("village")
    except Exception:
        log.warning("Could not read the user's village", exc_info=True)
        return None
    # A shared GPS point is not kept, only the fact that it was shared.
    return None if village == "साझा की गई लोकेशन" else village


class CallLog:
    """One call's counts, saved as it goes so that a dropped connection still leaves a record."""

    def __init__(self, user, label, channel):
        self.id = uuid4().hex
        self.user, self.label, self.channel = user, label, channel
        self.began = time()
        self.words = Transcript()
        self.saving = Lock()  # Two saves at once would count the call twice.
        self.counted = None  # Seconds already added to the user's total; None before the first save.
        self.record = {"user": user, "channel": channel, "started": self.began, "seconds": 0, "crops": [],
                       "village": None, "name": None, "not_found": [], "language": "awadhi", "warnings": 0,
                       "distress": False, "failed": False, "price_failures": 0, "feedback": None,
                       "updated": self.began, "ended": False}

    def lookup(self, memory, result):
        self.record["name"] = memory.name or self.record["name"]
        # Common paddy is left out: its gaps between mandis look like differences of variety.
        found = extra_money(result) if memory.crop != "Paddy (Common)" else None
        if found:
            gains = self.record.setdefault("gains", {})
            gains[memory.crop] = found
        if memory.crop and memory.crop not in self.record["crops"]:
            self.record["crops"].append(memory.crop)
        self.record["language"] = memory.language
        place = memory.place
        if place and memory.origin is None and result.get("place_status") not in (None, "unknown", "found"):
            if place not in self.record["not_found"]:
                self.record["not_found"].append(place[:60])
        elif place and memory.origin is not None:
            self.record["village"] = place[:60]
        if result.get("status") == "feed_unavailable":
            self.record["price_failures"] += 1

    def turn(self, said, wrong):
        if wrong:
            self.record["warnings"] += 1
        if any(mark in said for mark in HELPLINE):
            self.record["distress"] = True

    def save_soon(self):
        """Save without keeping the conversation waiting."""
        Thread(target=self.save, daemon=True).start()

    def save(self, failed=False):
        with self.saving:
            self._save(failed)

    def _save(self, failed):
        """Record the call and its user now. A call that simply drops has already been counted."""
        self.record["seconds"] = round(time() - self.began)
        self.record["failed"] = self.record["failed"] or failed
        self.record["updated"] = time()
        try:
            current = _db().get(CALLS, self.id)
            if current and current.get("feedback"):
                self.record["feedback"] = current["feedback"]
            self._keep_words()
            _db().set(CALLS, self.id, self.record)
            user = _db().get(USERS, self.user) or {"first_seen": self.began, "calls": 0, "seconds": 0, "blocked": False}
            user.update({"label": self.label, "channel": self.channel, "last_seen": time(),
                         "calls": user["calls"] + (self.counted is None),
                         "seconds": user["seconds"] + self.record["seconds"] - (self.counted or 0),
                         "village": self.record["village"] or user.get("village"),
                         "name": self.record["name"] or user.get("name"),
                         "crop": (self.record["crops"] or [user.get("crop")])[-1]})
            _db().set(USERS, self.user, user)
            self.counted = self.record["seconds"]
        except Exception:
            log.warning("Could not save the call record", exc_info=True)

    def _keep_words(self):
        """A fault here must not lose the call's counts."""
        try:
            lines = self.words.copy()
            if lines:
                _db().set(WORDS, self.id, {"at": self.began, "lines": lines})
            self.record["recorded"] = bool(lines)
        except Exception:
            log.warning("Could not save the transcript", exc_info=True)

    def finish(self, failed=False):
        self.record["ended"] = True
        self.save(failed)
        drop_old_recordings(20)


def drop_old_recordings(limit=100):
    try:
        for collection in (AUDIO, WORDS):
            for key, _ in _db().before(collection, "at", time() - KEEP_DAYS * 86400, limit):
                _db().delete(collection, key)
    except Exception:
        log.warning("Could not delete old recordings", exc_info=True)


def _valid_call(call_id):
    return bool(re.fullmatch(r"[0-9a-f]{32}", call_id or ""))


def transcript(call_id):
    found = _db().get(WORDS, call_id) if _valid_call(call_id) else None
    if not found or found["at"] < time() - KEEP_DAYS * 86400:
        return None
    return {"lines": found["lines"]}


def feedback(call_id, user, value):
    record = _db().get(CALLS, call_id) if re.fullmatch(r"[0-9a-f]{32}", call_id or "") else None
    if not record or record["user"] != user or value not in ("up", "down"):
        return False
    record["feedback"] = value
    _db().set(CALLS, call_id, record)
    return True


def set_blocked(user, blocked):
    record = _db().get(USERS, user)
    if not record:
        return False
    _db().set(USERS, user, {**record, "blocked": bool(blocked)})
    return True


def forget(user):
    for call_id, _ in _db().where(CALLS, "user", user):
        for key, _ in _db().where(AUDIO, "call", call_id):
            _db().delete(AUDIO, key)
        _db().delete(WORDS, call_id)
        _db().delete(CALLS, call_id)
    _db().delete(USERS, user)


def _count(values):
    totals = {}
    for value in values:
        totals[value] = totals.get(value, 0) + 1
    return sorted(totals.items(), key=lambda pair: -pair[1])[:8]


def _cost(calls):
    return round(sum(c["seconds"] / 60 * (GEMINI_RUPEES_PER_MINUTE
                                          + (PHONE_RUPEES_PER_MINUTE if c["channel"] == "phone" else 0))
                     for c in calls))


def overview():
    drop_old_recordings()
    month_start = datetime.now(INDIA_TZ).replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    calls = [{**item, "id": key} for key, item in _db().since(CALLS, "started", min(day_start(6), month_start), 5000)]
    today = [c for c in calls if c["started"] >= day_start()]
    yesterday = [c for c in calls if day_start(1) <= c["started"] < day_start()]
    week = [c for c in calls if c["started"] >= day_start(6)]
    users = [{"id": key, **item} for key, item in _db().since(USERS, "last_seen", 0, 200)]
    rated = [c["feedback"] for c in week if c["feedback"]]
    days = []
    for ago in range(6, -1, -1):
        start, end = day_start(ago), day_start(ago) + 86400
        that_day = [c for c in week if start <= c["started"] < end]
        days.append({"day": datetime.fromtimestamp(start, INDIA_TZ).strftime("%a"), "calls": len(that_day),
                     "minutes": round(sum(c["seconds"] for c in that_day) / 60), "cost": _cost(that_day)})
    labels = {u["id"]: u.get("label") for u in users}
    names = {u["id"]: u.get("name") for u in users}
    recent = [{**c, "label": names.get(c["user"]) or c.get("name") or labels.get(c["user"]) or "Unknown"}
              for c in calls[:500]]
    # A call is in progress if it has not ended and was heard from in the last two minutes.
    live = [c for c in today if not c.get("ended", True) and time() - c.get("updated", 0) < 120]
    advised = [c for c in week if c.get("gains")]
    better = [c for c in advised if any(g["amount"] > 0 for g in c["gains"].values())]
    pointed_out = sum(g["amount"] for c in better for g in c["gains"].values() if g["amount"] > 0)
    return {
        "benefit": {"pointed_out": pointed_out, "compared": len(advised), "better": len(better),
                    "average": round(pointed_out / len(better)) if better else 0},
        "on_call_now": len(live),
        "today": {"calls": len(today), "yesterday": len(yesterday), "users": len({c["user"] for c in today}),
                  "new_users": sum(u["first_seen"] >= day_start() for u in users),
                  "minutes": round(sum(c["seconds"] for c in today) / 60), "cost": _cost(today),
                  "month_cost": _cost([c for c in calls if c["started"] >= month_start])},
        "helpful": {"percent": round(100 * rated.count("up") / len(rated)) if rated else None, "ratings": len(rated)},
        "days": days,
        "crops": _count(crop for c in week for crop in c["crops"]),
        "villages": _count(c["village"] for c in week if c["village"]),
        "not_found": _count(place for c in week for place in c["not_found"]),
        "languages": _count(c["language"] for c in week),
        "channels": _count(c["channel"] for c in week),
        "attention": {"wrong_amounts": sum(c["warnings"] for c in week), "failed": sum(c["failed"] for c in week),
                      "distress": sum(c["distress"] for c in week),
                      "price_failures": sum(c["price_failures"] for c in week)},
        "users": users,
        "calls": recent,
        "ratings": {"up": rated.count("up"), "down": rated.count("down")},
        "limits": limits(),
        "temporary": not store.enabled(),
    }
