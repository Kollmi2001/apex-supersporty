"""Veřejný katalog a správa vozidel."""
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Request

from db import connection
from web import FLEET, ROOT, get_user, page_for, protect, redirect, render, required_row, submitted, write

router = APIRouter()


@router.get("/")
def catalogue(request: Request, user=Depends(get_user)):
    with connection(request.app.state.db) as conn:
        count = conn.execute("SELECT COUNT(*) FROM cars WHERE active=1").fetchone()[0]
        page, pages, offset = page_for(request, count, 18)
        cars = conn.execute(
            "SELECT * FROM cars WHERE active=1 ORDER BY id LIMIT 18 OFFSET ?", (offset,),
        ).fetchall()
    photos = [car for car in cars if car["photo_url"]]
    featured = next((car for car in photos if car["photo_url"] == "/static/cars/mclaren.webp"), None)
    if featured is None and photos:
        featured = photos[0]
    return render(request, "catalogue.html", user, cars=cars, featured=featured, count=count, page=page, pages=pages)

@router.get("/vozy/{car_id:int}")
def car_detail(request: Request, car_id: int, user=Depends(get_user)):
    with connection(request.app.state.db) as conn:
        car = required_row(conn.execute("SELECT * FROM cars WHERE id=? AND active=1", (car_id,)).fetchone())
    return render(request, "car.html", user, car=car)


@router.get("/sprava/vozy")
def fleet(request: Request, user=Depends(protect(*FLEET))):
    with connection(request.app.state.db) as conn:
        cars = conn.execute("SELECT * FROM cars ORDER BY active DESC, brand, model, id").fetchall()
    return render(request, "fleet.html", user, cars=cars, saved=request.query_params.get("ulozeno") == "1")

@router.get("/sprava/vozy/nove")
def new_car(request: Request, user=Depends(protect(*FLEET))):
    return render(request, "car_form.html", user, car=None, values={"active": True})

@router.get("/sprava/vozy/{car_id:int}")
def edit_car(request: Request, car_id: int, user=Depends(protect(*FLEET))):
    with connection(request.app.state.db) as conn:
        car = required_row(conn.execute("SELECT * FROM cars WHERE id=?", (car_id,)).fetchone())
    return render(request, "car_form.html", user, car=car, values=dict(car))

def valid_photo(photo):
    if not photo:
        return True
    filename = photo.removeprefix("/static/cars/")
    if filename != photo and filename.endswith(".webp") and filename[:-5].isalnum():
        return (ROOT / "static" / "cars" / filename).is_file()
    if len(photo) > 1000 or any(char.isspace() for char in photo):
        return False
    try:
        source = urlsplit(photo)
        return source.scheme == "https" and bool(source.hostname) and source.username is None
    except ValueError:
        return False


def save_car(request, fields, car_id=None):
    keys = ("brand", "model", "description", "photo_url", "daily_price")
    values = {key: fields.get(key, "").strip() for key in keys}
    values["active"] = fields.get("active") == "1"
    errors = {}
    for key, limit in (("brand", 60), ("model", 80), ("description", 2000)):
        if not 1 <= len(values[key]) <= limit:
            errors[key] = f"Zadejte hodnotu v rozsahu 1 až {limit} znaků."
    if not valid_photo(values["photo_url"]):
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

@router.post("/sprava/vozy/nove")
def create_car(request: Request, fields=Depends(submitted)):
    return save_car(request, fields)

@router.post("/sprava/vozy/{car_id:int}")
def update_car(request: Request, car_id: int, fields=Depends(submitted)):
    return save_car(request, fields, car_id)
