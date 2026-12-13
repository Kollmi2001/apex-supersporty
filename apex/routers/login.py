"""Obsluhuje registraci, ověřuje přihlašovací údaje a při přihlášení a odhlášení spravuje relaci."""
import sqlite3
import time

from fastapi import APIRouter, Depends, Request

from ..db import connection
from ..forms import account_fields, valid_password
from ..security import hasher, token, token_hash, valid_token, verify_password
from ..views import redirect, render
from ..web import CSRF, SESSION, SESSION_SECONDS, cookie, get_user, submitted, valid_return

DUMMY_PASSWORD_HASH = hasher.hash(token())

router = APIRouter()


@router.get("/registrace")
def registration(request: Request, user=Depends(get_user)):
    if user:
        return redirect("/")
    return render(request, "account.html", mode="register", values={})

@router.post("/registrace")
def register(request: Request, fields=Depends(submitted), user=Depends(get_user)):
    if user:
        return redirect("/")
    values, errors = account_fields(fields)
    password = fields.get("password", "")
    if not valid_password(password):
        errors["password"] = "Heslo musí mít 4 až 128 znaků."
    if not errors:
        hashed = hasher.hash(password)
        try:
            with connection(request.app.state.db, write=True) as conn:
                conn.execute(
                    "INSERT INTO users (role, name, email, password_hash) VALUES ('customer', ?, ?, ?)",
                    (values["name"], values["email"], hashed),
                )
        except sqlite3.IntegrityError:
            errors["email"] = "Účet s tímto e-mailem už existuje."
    if errors:
        return render(request, "account.html", status_code=422, mode="register", values=values, errors=errors)
    return redirect("/prihlaseni?registered=1")

@router.get("/prihlaseni")
def login_page(request: Request, next: str = "", registered: bool = False, user=Depends(get_user)):
    target = valid_return(next)
    if user:
        return redirect(target)
    return render(request, "account.html", mode="login", values={}, target=target, registered=registered)

@router.post("/prihlaseni")
def login(request: Request, fields=Depends(submitted), user=Depends(get_user)):
    target = valid_return(fields.get("next", ""))
    if user:
        return redirect(target)
    email = fields.get("email", "").strip().casefold()
    password = fields.get("password", "")
    with connection(request.app.state.db) as conn:
        account = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    encoded = account["password_hash"] if account else DUMMY_PASSWORD_HASH
    verified = verify_password(encoded, password)
    if not verified or not account or not account["active"]:
        return render(request, "account.html", status_code=401, mode="login", values={"email": email},
                      target=target, error="E-mail nebo heslo není správné, případně je účet neaktivní.")
    session_token = token()
    now = int(time.time())
    with connection(request.app.state.db, write=True) as conn:
        latest = conn.execute("SELECT active, password_hash FROM users WHERE id=?", (account["id"],)).fetchone()
        if not latest or not latest["active"] or latest["password_hash"] != encoded:
            return redirect("/prihlaseni")
        conn.execute("DELETE FROM sessions WHERE expires_at<=?", (now,))
        conn.execute("INSERT INTO sessions VALUES (?, ?, ?)",
                     (token_hash(session_token), account["id"], now + SESSION_SECONDS))
    response = redirect(target)
    cookie(request, response, SESSION, session_token)
    cookie(request, response, CSRF, token())
    return response

@router.post("/odhlaseni")
def logout(request: Request, fields=Depends(submitted)):
    current = request.cookies.get(SESSION, "")
    if valid_token(current):
        with connection(request.app.state.db, write=True) as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(current),))
    response = redirect("/")
    response.delete_cookie(SESSION, secure=request.app.state.secure, httponly=True, samesite="lax")
    cookie(request, response, CSRF, token())
    return response
