"""Keeps each call's details in Firestore, so that any server can carry the call on.

Switched on by FIREBASE_SERVICE_ACCOUNT (the service account JSON itself) or
FIREBASE_SERVICE_ACCOUNT_FILE (a path to it). Without either, every function here
does nothing and sessions stay in this server's memory.
"""
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from functools import cache

from .kaka import Memory

COLLECTION = "kaka_sessions"
LIFETIME = timedelta(minutes=30)
TOKEN = re.compile(r"[A-Za-z0-9_-]{16,64}")
log = logging.getLogger(__name__)


@cache
def _client():
    raw = os.getenv("FIREBASE_SERVICE_ACCOUNT", "").strip()
    path = os.getenv("FIREBASE_SERVICE_ACCOUNT_FILE", "").strip()
    if not raw and not path:
        return None
    try:
        from google.cloud import firestore

        if raw:
            return firestore.Client.from_service_account_info(json.loads(raw))
        return firestore.Client.from_service_account_json(path)
    except Exception:
        # A wrong key must not stop farmers from talking to Kaka.
        log.exception("Firestore could not be set up; sessions stay in memory")
        return None


def enabled():
    return _client() is not None


def _document(token):
    if not enabled() or not isinstance(token, str) or not TOKEN.fullmatch(token):
        return None
    return _client().collection(COLLECTION).document(token)


def to_data(memory):
    return {
        "name": memory.name, "language": memory.language, "intent": memory.intent, "crop": memory.crop, "place": memory.place,
        "awaiting_quantity": memory.awaiting_quantity,
        "quantity": None if memory.quantity is None else str(memory.quantity),
        "origin": None if memory.origin is None else list(memory.origin),
        "distances": None if memory.distances is None else {str(k): v for k, v in memory.distances.items()},
        "freight": {str(k): str(v) for k, v in memory.freight.items()},
        "recent": memory.recent,
    }


def from_data(data):
    return Memory(
        name=data.get("name"), language=data["language"], intent=data["intent"], crop=data["crop"], place=data["place"],
        awaiting_quantity=data["awaiting_quantity"],
        quantity=None if data["quantity"] is None else Decimal(data["quantity"]),
        origin=None if data["origin"] is None else tuple(data["origin"]),
        distances=None if data["distances"] is None else {int(k): v for k, v in data["distances"].items()},
        freight={int(k): Decimal(v) for k, v in data["freight"].items()},
        recent=list(data["recent"]),
    )


def save(token, memory):
    document = _document(token)
    if document is None:
        return
    try:
        document.set({"memory": to_data(memory), "expires_at": datetime.now(timezone.utc) + LIFETIME})
    except Exception:
        log.warning("Could not save the session", exc_info=True)


def load(token):
    """The saved details, or None if there are none or they have expired."""
    document = _document(token)
    if document is None:
        return None
    try:
        saved = document.get().to_dict()
        if not saved or saved["expires_at"] <= datetime.now(timezone.utc):
            return None
        return from_data(saved["memory"])
    except (KeyError, TypeError, ValueError, InvalidOperation):
        log.warning("Ignoring a damaged session", exc_info=True)
    except Exception:
        log.warning("Could not read the session", exc_info=True)
    return None


def delete(token):
    document = _document(token)
    if document is None:
        return
    try:
        document.delete()
    except Exception:
        log.warning("Could not delete the session", exc_info=True)
