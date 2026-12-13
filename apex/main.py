"""Sestaví aplikaci FastAPI, připraví databázi a připojí URL adresy, statické soubory a chybové stránky."""
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .db import configured_path, initialize
from .routers import bookings, login, users, vehicles
from .views import APP_DIR, redirect, render
from .web import get_user, valid_return


def create_app(db_path=None, *, secure=None):
    @asynccontextmanager
    async def lifespan(app):
        initialize(app.state.db)
        yield

    app = FastAPI(title="Supersporty", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.db = Path(db_path) if db_path is not None else configured_path()
    app.state.secure = os.getenv("SUPERSPORTY_SECURE_COOKIES", "0") == "1" if secure is None else secure
    app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
    for module in (vehicles, login, bookings, users):
        app.include_router(module.router)

    @app.middleware("http")
    async def response_headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' https:; form-action 'self'; frame-ancestors 'none'; "
            "base-uri 'none'; object-src 'none'"
        )
        if not request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(StarletteHTTPException)
    def http_error(request, exc):
        if exc.status_code == 401:
            target = valid_return(request.url.path)
            return redirect("/prihlaseni" + ("?next=" + target if target != "/" else ""))
        return render(request, "error.html", get_user(request), status_code=exc.status_code, code=exc.status_code)
    return app


app = create_app()
