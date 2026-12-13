"""Načítá odeslané formuláře, ověřuje jejich token, zjišťuje přihlášeného uživatele a kontroluje jeho oprávnění."""
import time
from contextlib import contextmanager
from urllib.parse import parse_qsl

from fastapi import Depends, HTTPException, Request

from .db import connection
from .security import same_token, token_hash, valid_token

SESSION = "supersporty_session"
CSRF = "supersporty_csrf"
SESSION_SECONDS = 12 * 60 * 60
FLEET = ("fleet", "admin")
BOOKING = ("booking", "admin")


def auth_user(request, conn):
    cookie = request.cookies.get(SESSION, "")
    if not valid_token(cookie):
        return None
    return conn.execute(
        """SELECT u.id, u.role FROM users u
           JOIN sessions s ON s.user_id=u.id
           WHERE s.token_hash=? AND s.expires_at>? AND u.active=1""",
        (token_hash(cookie), int(time.time())),
    ).fetchone()


def get_user(request: Request):
    with connection(request.app.state.db) as conn:
        return auth_user(request, conn)


def check_role(user, *roles):
    if user is None:
        raise HTTPException(401)
    if roles and user["role"] not in roles:
        raise HTTPException(403)
    return user


def protect(*roles):
    def protected(user=Depends(get_user)):
        return check_role(user, *roles)
    return protected


@contextmanager
def write(request, *roles):
    with connection(request.app.state.db, write=True) as conn:
        actor = check_role(auth_user(request, conn), *roles)
        yield conn, actor


async def submitted(request: Request):
    if request.headers.get("content-type", "").split(";", 1)[0] != "application/x-www-form-urlencoded":
        raise HTTPException(415)
    # Bound total form size even when no Content-Length header was sent.
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 16_384:
            raise HTTPException(413)
        body.extend(chunk)
    try:
        pairs = parse_qsl(body.decode("utf-8"), keep_blank_values=True, max_num_fields=25, errors="strict")
    except (UnicodeError, ValueError):
        raise HTTPException(400) from None
    fields = dict(pairs)
    if len(fields) != len(pairs) or not same_token(request.cookies.get(CSRF, ""), fields.pop("csrf", "")):
        raise HTTPException(403)
    return fields


def cookie(request, response, name, value):
    response.set_cookie(name, value, max_age=SESSION_SECONDS, secure=request.app.state.secure,
                        httponly=True, samesite="lax")


def required_row(row):
    if row is None:
        raise HTTPException(404)
    return row


def valid_return(path):
    # The login form accepts only catalogue detail destinations.
    prefix = "/vozy/"
    suffix = path.removeprefix(prefix)
    if path.startswith(prefix) and suffix.isascii() and suffix.isdigit() and len(suffix) <= 19:
        return path
    return "/"
