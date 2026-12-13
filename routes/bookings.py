"""Žádosti zákazníků a jejich vyřízení správcem."""
from fastapi import APIRouter, Depends, HTTPException, Request

from db import connection
from reservations import check_availability, find_reservation, parse_term, reservation_display, today, transition
from web import BOOKING, page_for, protect, redirect, render, required_row, submitted, write

router = APIRouter()


def reservation_form(request, user, car, **values):
    return render(request, "reservation_form.html", user, car=car, minimum_date=today().isoformat(), **values)

@router.get("/vozy/{car_id:int}/rezervace")
def reservation_page(request: Request, car_id: int, user=Depends(protect("customer"))):
    with connection(request.app.state.db) as conn:
        car = required_row(conn.execute("SELECT * FROM cars WHERE id=? AND active=1", (car_id,)).fetchone())
    return reservation_form(request, user, car, values={})

@router.post("/vozy/{car_id:int}/rezervace")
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
    with connection(request.app.state.db) as conn:
        count = conn.execute("SELECT COUNT(*) FROM reservations r" + where, parameters).fetchone()[0]
        page, pages, offset = page_for(request, count, 20)
        rows = conn.execute(
            query + where + " ORDER BY (r.status='pending') DESC, r.id DESC LIMIT 20 OFFSET ?",
            (*parameters, offset),
        ).fetchall()
    return render(request, "reservations.html", user, staff=staff,
                  reservations=map(reservation_display, rows), page=page, pages=pages)

@router.get("/moje-rezervace")
def my_reservations(request: Request, user=Depends(protect("customer"))):
    return reservation_list(request, user, staff=False)

@router.get("/sprava/rezervace")
def staff_reservations(request: Request, user=Depends(protect(*BOOKING))):
    return reservation_list(request, user, staff=True)

@router.get("/moje-rezervace/{reservation_id:int}")
def my_reservation(request: Request, reservation_id: int, user=Depends(protect("customer"))):
    with connection(request.app.state.db) as conn:
        row = required_row(find_reservation(conn, reservation_id, user["id"]))
    return render(request, "reservation.html", user, reservation=reservation_display(row), staff=False)

@router.get("/sprava/rezervace/{reservation_id:int}")
def staff_reservation(request: Request, reservation_id: int, user=Depends(protect(*BOOKING))):
    with connection(request.app.state.db) as conn:
        row = required_row(find_reservation(conn, reservation_id))
    return render(request, "reservation.html", user, reservation=reservation_display(row), staff=True)

@router.post("/moje-rezervace/{reservation_id:int}/zrusit")
def cancel(request: Request, reservation_id: int, fields=Depends(submitted)):
    with write(request, "customer") as (conn, user):
        row = required_row(find_reservation(conn, reservation_id, user["id"]))
        try:
            transition(conn, row, "cancelled")
        except ValueError as exc:
            return render(request, "reservation.html", user, status_code=409, staff=False,
                          reservation=reservation_display(row), error=str(exc))
    return redirect(f"/moje-rezervace/{reservation_id}")

@router.post("/sprava/rezervace/{reservation_id:int}/rozhodnout")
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
