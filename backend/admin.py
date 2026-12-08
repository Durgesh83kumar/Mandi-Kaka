"""The admin panel: one password (ADMIN_PASSWORD), a signed cookie, and a few actions."""
import hmac
import os
from secrets import compare_digest
from time import time

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel
from pathlib import Path

from . import usage

COOKIE = "kaka_admin"
SESSION_SECONDS = 8 * 60 * 60
WINDOW_SECONDS, MAX_FAILURES = 10 * 60, 10
PAGE = Path(__file__).resolve().parents[1] / "templates" / "admin.html"
router = APIRouter()


def _password():
    value = os.getenv("ADMIN_PASSWORD", "")
    if not value:
        raise HTTPException(404, "Not found")  # Without a password there is no admin panel.
    return value


def _sign(expires):
    return hmac.new(_password().encode(), f"admin:{expires}".encode(), "sha256").hexdigest()


def _check(request):
    expires, _, signature = request.cookies.get(COOKIE, "").partition(".")
    if not expires.isdigit() or int(expires) < time() or not compare_digest(signature, _sign(expires)):
        raise HTTPException(401, "Please log in")


def _failures():
    record = usage._db().get(usage.CONFIG, "login") or {}
    return [moment for moment in record.get("failures", []) if moment > time() - WINDOW_SECONDS]


class Login(BaseModel):
    password: str


class Block(BaseModel):
    blocked: bool


@router.get("/admin", include_in_schema=False)
def page():
    _password()
    return FileResponse(PAGE, media_type="text/html", headers={"Cache-Control": "no-store"})


@router.post("/api/admin/login", status_code=204)
def login(body: Login, request: Request):
    failures = _failures()
    if len(failures) >= MAX_FAILURES:
        raise HTTPException(429, "Too many wrong passwords. Wait ten minutes.")
    if not compare_digest(body.password.encode(), _password().encode()):
        usage._db().set(usage.CONFIG, "login", {"failures": [*failures, time()]})
        raise HTTPException(401, "Wrong password")
    expires = int(time()) + SESSION_SECONDS
    response = Response(status_code=204)
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(COOKIE, f"{expires}.{_sign(expires)}", max_age=SESSION_SECONDS, httponly=True,
                        secure=secure, samesite="strict")
    return response


@router.post("/api/admin/logout", status_code=204)
def logout():
    response = Response(status_code=204)
    response.delete_cookie(COOKIE)
    return response


@router.get("/api/admin/overview")
def overview(request: Request, response: Response):
    _check(request)
    response.headers["Cache-Control"] = "no-store"
    return usage.overview()


@router.get("/api/admin/calls/{call_id}")
def call_words(call_id: str, request: Request, response: Response):
    _check(request)
    response.headers["Cache-Control"] = "no-store"
    found = usage.transcript(call_id)
    if not found:
        raise HTTPException(404, "No transcript for this call")
    return found


@router.post("/api/admin/limits")
def limits(changes: dict, request: Request):
    _check(request)
    try:
        return usage.set_limits(changes)
    except (TypeError, ValueError) as error:
        raise HTTPException(422, "Limits must be whole numbers") from error


@router.post("/api/admin/users/{user}/block", status_code=204)
def block(user: str, body: Block, request: Request):
    _check(request)
    if not usage.set_blocked(user, body.blocked):
        raise HTTPException(404, "No such user")
    return Response(status_code=204)


@router.delete("/api/admin/users/{user}", status_code=204)
def delete(user: str, request: Request):
    _check(request)
    usage.forget(user)
    return Response(status_code=204)
