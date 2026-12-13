"""Umožňuje administrátorovi měnit údaje, role a hesla účtů, deaktivovat je a případně je smazat."""
from fastapi import APIRouter, Depends, Request

from ..db import ROLES, connection
from ..forms import account_fields, valid_password
from ..security import hasher
from ..views import redirect, render
from ..web import protect, required_row, submitted, write

router = APIRouter()


def get_account(conn, account_id):
    return required_row(conn.execute(
        "SELECT id, name, email, role, active FROM users WHERE id=?", (account_id,),
    ).fetchone())


@router.get("/sprava/uzivatele")
def users(request: Request, user=Depends(protect("admin"))):
    with connection(request.app.state.db) as conn:
        accounts = conn.execute("SELECT id, name, email, role, active FROM users ORDER BY name, id").fetchall()
    return render(request, "users.html", user, accounts=accounts, saved=request.query_params.get("ulozeno") == "1")

@router.get("/sprava/uzivatele/{account_id:int}")
def edit_user(request: Request, account_id: int, user=Depends(protect("admin"))):
    with connection(request.app.state.db) as conn:
        row = get_account(conn, account_id)
    return render(request, "user_form.html", user, account_id=account_id, values=dict(row))

@router.post("/sprava/uzivatele/{account_id:int}")
def save_user(request: Request, account_id: int, fields=Depends(submitted)):
    values, errors = account_fields(fields)
    values.update(role=fields.get("role"), active=fields.get("active") == "1")
    new_password = fields.get("new_password", "")
    if values["role"] not in ROLES:
        errors["role"] = "Vyberte platnou roli."
    if new_password and not valid_password(new_password):
        errors["new_password"] = "Heslo musí mít 4 až 128 znaků."

    with write(request, "admin") as (conn, user):
        account = get_account(conn, account_id)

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

        values["password_hash"] = hasher.hash(new_password) if new_password else None
        conn.execute(
            """UPDATE users SET name=:name, email=:email, role=:role, active=:active,
               password_hash=COALESCE(:password_hash, password_hash) WHERE id=:id""",
            {**values, "id": account_id},
        )
        if new_password or not values["active"]:
            conn.execute("DELETE FROM sessions WHERE user_id=?", (account_id,))

    if account_id == user["id"] and (loses_admin_access or new_password):
        return redirect("/")
    return redirect("/sprava/uzivatele?ulozeno=1")

@router.post("/sprava/uzivatele/{account_id:int}/smazat")
def delete_user(request: Request, account_id: int, fields=Depends(submitted)):
    with write(request, "admin") as (conn, user):
        account = get_account(conn, account_id)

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
