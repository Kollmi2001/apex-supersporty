"""Vykresluje šablony Jinja2, formátuje ceny a data a zajišťuje přesměrování a stránkování."""
from datetime import date
from pathlib import Path

from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from .db import ROLES
from .security import token, valid_token
from .web import CSRF, cookie

APP_DIR = Path(__file__).resolve().parent
TEMPLATES = Jinja2Templates(directory=APP_DIR / "templates")
STATUSES = {
    "pending": "Čeká na vyřízení",
    "approved": "Schválená",
    "rejected": "Zamítnutá",
    "cancelled": "Zrušená",
}


def crowns(value):
    return f"{value:,}".replace(",", " ") + " Kč"


def human_date(value):
    parsed = date.fromisoformat(value)
    return f"{parsed.day}. {parsed.month}. {parsed.year}"


TEMPLATES.env.filters.update(crowns=crowns, human_date=human_date)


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
        cookie(request, response, CSRF, csrf)
    return response


def redirect(path):
    return RedirectResponse(path, status_code=303)


def page_for(request, count, size):
    pages = max(1, (count + size - 1) // size)
    value = request.query_params.get("strana", "1")
    page = int(value) if value.isascii() and value.isdigit() and len(value) <= 9 else 1
    page = min(pages, max(1, page))
    return page, pages, (page - 1) * size
