"""HTTP routes and server-rendered views for the rental application."""
import os
import sqlite3
import time
from contextlib import asynccontextmanager, contextmanager
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

from db import ROLES, configured_path, connection, initialize
from reservations import check_availability, find_reservation, parse_term, today, transition
from security import hasher, same_token, token, token_hash, valid_email, valid_password, valid_token, verify_password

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
DUMMY_PASSWORD_HASH = hasher.hash(token())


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


def reservation_display(row):
    result = dict(row)
    result["days"] = (date.fromisoformat(row["end_date"]) - date.fromisoformat(row["start_date"])).days
    result["total"] = result["days"] * row["daily_price"]
    return result


def page_for(request, count, size):
    pages = max(1, (count + size - 1) // size)
    value = request.query_params.get("strana", "1")
    page = int(value) if value.isascii() and value.isdigit() and len(value) <= 9 else 1
    page = min(pages, max(1, page))
    return page, pages, (page - 1) * size


def create_app(db_path=None, *, secure=None):
    @asynccontextmanager
    async def lifespan(app):
        initialize(app.state.db)
        yield

    app = FastAPI(title="Supersporty", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.db = Path(db_path) if db_path is not None else configured_path()
    app.state.secure = os.getenv("SUPERSPORTY_SECURE_COOKIES", "0") == "1" if secure is None else secure
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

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

    @app.get("/")
    def catalogue(request: Request, user=Depends(get_user)):
        with connection(app.state.db) as conn:
            count = conn.execute("SELECT COUNT(*) FROM cars WHERE active=1").fetchone()[0]
            page, pages, offset = page_for(request, count, 18)
            cars = conn.execute(
                "SELECT * FROM cars WHERE active=1 ORDER BY id LIMIT 18 OFFSET ?", (offset,),
            ).fetchall()
        return render(request, "catalogue.html", user, cars=cars, page=page, pages=pages)

    @app.get("/vozy/{car_id:int}")
    def car_detail(request: Request, car_id: int, user=Depends(get_user)):
        with connection(app.state.db) as conn:
            car = required_row(conn.execute("SELECT * FROM cars WHERE id=? AND active=1", (car_id,)).fetchone())
        return render(request, "car.html", user, car=car)

    @app.get("/registrace")
    def registration(request: Request, user=Depends(get_user)):
        if user:
            return redirect("/")
        return render(request, "account.html", mode="register", values={})

    @app.post("/registrace")
    def register(request: Request, fields=Depends(submitted), user=Depends(get_user)):
        if user:
            return redirect("/")
        name = fields.get("name", "").strip()
        email = fields.get("email", "").strip().casefold()
        password = fields.get("password", "")
        values = dict(name=name, email=email)
        errors = {}
        if not 1 <= len(name) <= 100:
            errors["name"] = "Zadejte jméno dlouhé 1 až 100 znaků."
        if not valid_email(email):
            errors["email"] = "Zadejte platný e-mail."
        if not valid_password(password):
            errors["password"] = "Heslo musí mít 4 až 128 znaků."
        if not errors:
            hashed = hasher.hash(password)
            try:
                with connection(app.state.db, write=True) as conn:
                    conn.execute(
                        "INSERT INTO users (role, name, email, password_hash) VALUES ('customer', ?, ?, ?)",
                        (name, email, hashed),
                    )
            except sqlite3.IntegrityError:
                errors["email"] = "Účet s tímto e-mailem už existuje."
        if errors:
            return render(request, "account.html", status_code=422, mode="register", values=values, errors=errors)
        return redirect("/prihlaseni?registered=1")

    @app.get("/prihlaseni")
    def login_page(request: Request, next: str = "", registered: bool = False, user=Depends(get_user)):
        target = valid_return(next)
        if user:
            return redirect(target)
        return render(request, "account.html", mode="login", values={}, target=target, registered=registered)

    @app.post("/prihlaseni")
    def login(request: Request, fields=Depends(submitted), user=Depends(get_user)):
        target = valid_return(fields.get("next", ""))
        if user:
            return redirect(target)
        email = fields.get("email", "").strip().casefold()
        password = fields.get("password", "")
        with connection(app.state.db) as conn:
            account = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        encoded = account["password_hash"] if account else DUMMY_PASSWORD_HASH
        verified = verify_password(encoded, password)
        if not verified or not account or not account["active"]:
            return render(request, "account.html", status_code=401, mode="login", values={"email": email},
                          target=target, error="E-mail nebo heslo není správné, případně je účet neaktivní.")
        session_token = token()
        now = int(time.time())
        with connection(app.state.db, write=True) as conn:
            latest = conn.execute("SELECT active, password_hash FROM users WHERE id=?", (account["id"],)).fetchone()
            if not latest or not latest["active"] or latest["password_hash"] != encoded:
                return redirect("/prihlaseni")
            conn.execute("DELETE FROM sessions WHERE expires_at<=?", (now,))
            conn.execute("INSERT INTO sessions VALUES (?, ?, ?)",
                         (token_hash(session_token), account["id"], now + SESSION_SECONDS))
        response = redirect(target)
        cookie(request, response, SESSION, session_token, SESSION_SECONDS)
        cookie(request, response, CSRF, token(), SESSION_SECONDS)
        return response

    @app.post("/odhlaseni")
    def logout(request: Request, fields=Depends(submitted)):
        current = request.cookies.get(SESSION, "")
        if valid_token(current):
            with connection(app.state.db, write=True) as conn:
                conn.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(current),))
        response = redirect("/")
        response.delete_cookie(SESSION, secure=app.state.secure, httponly=True, samesite="lax")
        cookie(request, response, CSRF, token(), SESSION_SECONDS)
        return response

    def reservation_form(request, user, car, **values):
        return render(request, "reservation_form.html", user, car=car, minimum_date=today().isoformat(), **values)

    @app.get("/vozy/{car_id:int}/rezervace")
    def reservation_page(request: Request, car_id: int, user=Depends(protect("customer"))):
        with connection(app.state.db) as conn:
            car = required_row(conn.execute("SELECT * FROM cars WHERE id=? AND active=1", (car_id,)).fetchone())
        return reservation_form(request, user, car, values={})

    @app.post("/vozy/{car_id:int}/rezervace")
    def create_reservation(request: Request, car_id: int, fields=Depends(submitted)):
        values = {key: fields.get(key, "") for key in ("start_date", "end_date")}
        with write(request, "customer") as (conn, user):
            car = required_row(conn.execute("SELECT * FROM cars WHERE id=?", (car_id,)).fetchone())
            try:
                start, end = parse_term(values["start_date"], values["end_date"])
                check_availability(conn, car, start, end)
            except ValueError as exc:
                return reservation_form(request, user, car, values=values, error=str(exc), status_code=422)
            # Confirm the price displayed before submission if it changed while the form was open.
            if fields.get("quoted_price") != str(car["daily_price"]):
                return reservation_form(request, user, car, values=values, status_code=409,
                                        error="Cena se změnila. Zkontrolujte novou cenu a odešlete žádost znovu.")
            new_id = conn.execute(
                """INSERT INTO reservations (customer_id, car_id, start_date, end_date, daily_price)
                   VALUES (?, ?, ?, ?, ?)""",
                (user["id"], car_id, start, end, car["daily_price"]),
            ).lastrowid
        return redirect(f"/moje-rezervace/{new_id}")

    def reservation_list(request, user, *, staff):
        where = "" if staff else " WHERE r.customer_id=?"
        query = """
            SELECT r.*, c.brand, c.model, u.name AS customer_name
            FROM reservations r JOIN cars c ON c.id=r.car_id JOIN users u ON u.id=r.customer_id
        """
        parameters = () if staff else (user["id"],)
        with connection(app.state.db) as conn:
            count = conn.execute("SELECT COUNT(*) FROM reservations r" + where, parameters).fetchone()[0]
            page, pages, offset = page_for(request, count, 20)
            rows = conn.execute(
                query + where + " ORDER BY (r.status='pending') DESC, r.id DESC LIMIT 20 OFFSET ?",
                (*parameters, offset),
            ).fetchall()
        return render(request, "reservations.html", user, staff=staff,
                      reservations=map(reservation_display, rows), page=page, pages=pages)

    @app.get("/moje-rezervace")
    def my_reservations(request: Request, user=Depends(protect("customer"))):
        return reservation_list(request, user, staff=False)

    @app.get("/sprava/rezervace")
    def staff_reservations(request: Request, user=Depends(protect(*BOOKING))):
        return reservation_list(request, user, staff=True)

    @app.get("/moje-rezervace/{reservation_id:int}")
    def my_reservation(request: Request, reservation_id: int, user=Depends(protect("customer"))):
        with connection(app.state.db) as conn:
            row = required_row(find_reservation(conn, reservation_id, user["id"]))
        return render(request, "reservation.html", user, reservation=reservation_display(row), staff=False)

    @app.get("/sprava/rezervace/{reservation_id:int}")
    def staff_reservation(request: Request, reservation_id: int, user=Depends(protect(*BOOKING))):
        with connection(app.state.db) as conn:
            row = required_row(find_reservation(conn, reservation_id))
        return render(request, "reservation.html", user, reservation=reservation_display(row), staff=True)

    @app.post("/moje-rezervace/{reservation_id:int}/zrusit")
    def cancel(request: Request, reservation_id: int, fields=Depends(submitted)):
        with write(request, "customer") as (conn, user):
            row = required_row(find_reservation(conn, reservation_id, user["id"]))
            try:
                transition(conn, row, "cancelled")
            except ValueError as exc:
                return render(request, "reservation.html", user, status_code=409, staff=False,
                              reservation=reservation_display(row), error=str(exc))
        return redirect(f"/moje-rezervace/{reservation_id}")

    @app.post("/sprava/rezervace/{reservation_id:int}/rozhodnout")
    def decide(request: Request, reservation_id: int, fields=Depends(submitted)):
        action = fields.get("action")
        reason = fields.get("reason", "").strip()
        if action not in ("approved", "rejected"):
            raise HTTPException(400)
        with write(request, *BOOKING) as (conn, user):
            row = required_row(find_reservation(conn, reservation_id))
            try:
                transition(conn, row, action, actor_id=user["id"], reason=reason)
            except ValueError as exc:
                return render(request, "reservation.html", user, status_code=409, staff=True,
                              reservation=reservation_display(row), error=str(exc), reason=reason)
        return redirect(f"/sprava/rezervace/{reservation_id}")

    @app.get("/sprava/vozy")
    def fleet(request: Request, user=Depends(protect(*FLEET))):
        with connection(app.state.db) as conn:
            cars = conn.execute("SELECT * FROM cars ORDER BY active DESC, brand, model, id").fetchall()
        return render(request, "fleet.html", user, cars=cars, saved=request.query_params.get("ulozeno") == "1")

    @app.get("/sprava/vozy/nove")
    def new_car(request: Request, user=Depends(protect(*FLEET))):
        return render(request, "car_form.html", user, car=None, values={"active": True})

    @app.get("/sprava/vozy/{car_id:int}")
    def edit_car(request: Request, car_id: int, user=Depends(protect(*FLEET))):
        with connection(app.state.db) as conn:
            car = required_row(conn.execute("SELECT * FROM cars WHERE id=?", (car_id,)).fetchone())
        return render(request, "car_form.html", user, car=car, values=dict(car))

    def save_car(request, fields, car_id=None):
        keys = ("brand", "model", "description", "photo_url", "daily_price")
        values = {key: fields.get(key, "").strip() for key in keys}
        values["active"] = fields.get("active") == "1"
        errors = {}
        for key, limit in (("brand", 60), ("model", 80), ("description", 2000)):
            if not 1 <= len(values[key]) <= limit:
                errors[key] = f"Zadejte hodnotu v rozsahu 1 až {limit} znaků."
        photo = values["photo_url"]
        if photo and photo not in ("/static/cars/ferrari.webp", "/static/cars/huracan.webp", "/static/cars/gt3.webp"):
            try:
                source = urlsplit(photo)
                if (source.scheme != "https" or not source.hostname or source.username is not None
                        or len(photo) > 1000 or any(ch.isspace() for ch in photo)):
                    raise ValueError
            except ValueError:
                errors["photo_url"] = "Zadejte platnou adresu fotografie začínající https://."
        price = values["daily_price"]
        if not price.isascii() or not price.isdigit() or len(price) > 7 or int(price) <= 0:
            errors["daily_price"] = "Zadejte celou cenu od 1 do 9 999 999 Kč."
        with write(request, *FLEET) as (conn, user):
            car = None if car_id is None else required_row(
                conn.execute("SELECT * FROM cars WHERE id=?", (car_id,)).fetchone()
            )
            if errors:
                return render(request, "car_form.html", user, status_code=422, car=car, values=values, errors=errors)
            values["daily_price"] = int(price)
            keys_and_values = tuple(values[key] for key in (*keys, "active"))
            if car_id is None:
                conn.execute(
                    "INSERT INTO cars (brand, model, description, photo_url, daily_price, active) VALUES (?, ?, ?, ?, ?, ?)",
                    keys_and_values,
                )
            else:
                conn.execute(
                    "UPDATE cars SET brand=?, model=?, description=?, photo_url=?, daily_price=?, active=? WHERE id=?",
                    (*keys_and_values, car_id),
                )
        return redirect("/sprava/vozy?ulozeno=1")

    @app.post("/sprava/vozy/nove")
    def create_car(request: Request, fields=Depends(submitted)):
        return save_car(request, fields)

    @app.post("/sprava/vozy/{car_id:int}")
    def update_car(request: Request, car_id: int, fields=Depends(submitted)):
        return save_car(request, fields, car_id)

    @app.get("/sprava/uzivatele")
    def users(request: Request, user=Depends(protect("admin"))):
        with connection(app.state.db) as conn:
            accounts = conn.execute("SELECT id, name, email, role, active FROM users ORDER BY name, id").fetchall()
        return render(request, "users.html", user, accounts=accounts, saved=request.query_params.get("ulozeno") == "1")

    @app.get("/sprava/uzivatele/{account_id:int}")
    def edit_user(request: Request, account_id: int, user=Depends(protect("admin"))):
        with connection(app.state.db) as conn:
            row = required_row(conn.execute(
                "SELECT id, name, email, role, active FROM users WHERE id=?", (account_id,),
            ).fetchone())
        return render(request, "user_form.html", user, account_id=account_id, values=dict(row))

    @app.post("/sprava/uzivatele/{account_id:int}")
    def save_user(request: Request, account_id: int, fields=Depends(submitted)):
        values = dict(
            name=fields.get("name", "").strip(),
            email=fields.get("email", "").strip().casefold(),
            role=fields.get("role"),
            active=fields.get("active") == "1",
        )
        new_password = fields.get("new_password", "")
        errors = {}

        if not 1 <= len(values["name"]) <= 100:
            errors["name"] = "Zadejte jméno dlouhé 1 až 100 znaků."
        if not valid_email(values["email"]):
            errors["email"] = "Zadejte platný e-mail."
        if values["role"] not in ROLES:
            errors["role"] = "Vyberte platnou roli."
        if new_password and not valid_password(new_password):
            errors["new_password"] = "Heslo musí mít 4 až 128 znaků."

        with write(request, "admin") as (conn, user):
            account = required_row(conn.execute(
                "SELECT role, active FROM users WHERE id=?", (account_id,),
            ).fetchone())

            loses_admin_access = values["role"] != "admin" or not values["active"]
            if account["role"] == "admin" and account["active"] and loses_admin_access:
                other_admin = conn.execute(
                    "SELECT 1 FROM users WHERE role='admin' AND active=1 AND id<>?",
                    (account_id,),
                ).fetchone()
                if not other_admin:
                    errors["role"] = "V aplikaci musí zůstat alespoň jeden aktivní administrátor."

            if conn.execute(
                "SELECT 1 FROM users WHERE email=? AND id<>?",
                (values["email"], account_id),
            ).fetchone():
                errors["email"] = "Tento e-mail už používá jiný účet."

            if errors:
                return render(
                    request, "user_form.html", user, status_code=422,
                    account_id=account_id, values=values, errors=errors,
                )

            conn.execute(
                "UPDATE users SET name=?, email=?, role=?, active=? WHERE id=?",
                (values["name"], values["email"], values["role"], values["active"], account_id),
            )
            if new_password:
                conn.execute(
                    "UPDATE users SET password_hash=? WHERE id=?",
                    (hasher.hash(new_password), account_id),
                )
            if new_password or not values["active"]:
                conn.execute("DELETE FROM sessions WHERE user_id=?", (account_id,))

        if account_id == user["id"] and (loses_admin_access or new_password):
            return redirect("/")
        return redirect("/sprava/uzivatele?ulozeno=1")

    @app.post("/sprava/uzivatele/{account_id:int}/smazat")
    def delete_user(request: Request, account_id: int, fields=Depends(submitted)):
        with write(request, "admin") as (conn, user):
            account = required_row(conn.execute(
                "SELECT id, name, email, role, active FROM users WHERE id=?",
                (account_id,),
            ).fetchone())

            error = None
            if account_id == user["id"]:
                error = "Přihlášený administrátor nemůže smazat vlastní účet."
            elif conn.execute(
                "SELECT 1 FROM reservations WHERE customer_id=? OR decided_by=? LIMIT 1",
                (account_id, account_id),
            ).fetchone():
                error = "Účet je spojený s rezervacemi. Místo smazání ho deaktivujte."

            if error:
                return render(
                    request, "user_form.html", user, status_code=409,
                    account_id=account_id, values=dict(account), delete_error=error,
                )

            conn.execute("DELETE FROM sessions WHERE user_id=?", (account_id,))
            conn.execute("DELETE FROM users WHERE id=?", (account_id,))

        return redirect("/sprava/uzivatele")
    
    return app


app = create_app()
