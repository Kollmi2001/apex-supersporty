"""Společné funkce pro formuláře, přihlášení a zobrazení stránek."""
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl

from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from db import ROLES, connection
from security import same_token, token, token_hash, valid_email, valid_token

ROOT = Path(__file__).resolve().parent
TEMPLATES = Jinja2Templates(directory=ROOT / "templates")
STATUSES = {
    "pending": "Čeká na vyřízení",
    "approved": "Schválená",
    "rejected": "Zamítnutá",
    "cancelled": "Zrušená",
}
SESSION = "supersporty_session"
CSRF = "supersporty_csrf"
SESSION_SECONDS = 12 * 60 * 60
FLEET = ("fleet", "admin")
BOOKING = ("booking", "admin")


def crowns(value):
    return f"{value:,}".replace(",", " ") + " Kč"


def human_date(value):
    parsed = date.fromisoformat(value)
    return f"{parsed.day}. {parsed.month}. {parsed.year}"


TEMPLATES.env.filters.update(crowns=crowns, human_date=human_date)


def auth_user(request, conn):
    cookie = request.cookies.get(SESSION, "")
    if not valid_token(cookie):
        return None
    return conn.execute(
        """SELECT u.id, u.name, u.email, u.role FROM users u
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


def cookie(request, response, name, value, max_age):
    response.set_cookie(name, value, max_age=max_age, secure=request.app.state.secure,
                        httponly=True, samesite="lax")


def render(request, template, user=None, status_code=200, **values):
    csrf = request.cookies.get(CSRF, "")
    fresh = not valid_token(csrf)
    if fresh:
        csrf = token()
    response = TEMPLATES.TemplateResponse(
        request=request, name=template, status_code=status_code,
        context=dict(user=user, csrf=csrf, roles=ROLES, statuses=STATUSES, **values),
    )
    if fresh:
        cookie(request, response, CSRF, csrf, SESSION_SECONDS)
    return response


def redirect(path):
    return RedirectResponse(path, status_code=303)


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


def page_for(request, count, size):
    pages = max(1, (count + size - 1) // size)
    value = request.query_params.get("strana", "1")
    page = int(value) if value.isascii() and value.isdigit() and len(value) <= 9 else 1
    page = min(pages, max(1, page))
    return page, pages, (page - 1) * size


def account_fields(fields):
    values = {key: fields.get(key, "").strip() for key in ("name", "email")}
    values["email"] = values["email"].casefold()
    errors = {}
    if not 1 <= len(values["name"]) <= 100:
        errors["name"] = "Zadejte jméno dlouhé 1 až 100 znaků."
    if not valid_email(values["email"]):
        errors["email"] = "Zadejte platný e-mail."
    return values, errors
