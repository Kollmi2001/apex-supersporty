"""Ověřuje přihlášení, oprávnění, rezervace, správu účtů a aut i načítání fotografií."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from html.parser import HTMLParser

import pytest
from fastapi.testclient import TestClient

from app import CSRF, create_app
from apex.db import connection
from manage import main
from apex.reservations import today
from apex.security import hasher

PASSWORD = "Testovaci-heslo-2026"


class FormToken(HTMLParser):
    token = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "input" and attrs.get("name") == "csrf":
            self.token = attrs["value"]


def post(client, route, fields, from_page=None):
    if from_page:
        form = FormToken()
        form.feed(client.get(from_page).text)
        assert form.token == client.cookies.get(CSRF)
    return client.post(route, data={"csrf": client.cookies.get(CSRF), **fields}, follow_redirects=False)


def login(client, email):
    response = post(client, "/prihlaseni", {"email": email, "password": PASSWORD}, "/prihlaseni")
    assert response.status_code == 303


def create_booking(client, start=4, end=6, price=25000):
    return post(client, "/vozy/1/rezervace", {
        "start_date": (today() + timedelta(days=start)).isoformat(),
        "end_date": (today() + timedelta(days=end)).isoformat(),
        "quoted_price": str(price),
    }, "/vozy/1/rezervace")


def decide(client, booking_id, action, reason=""):
    route = f"/sprava/rezervace/{booking_id}"
    return post(client, route + "/rozhodnout", {"action": action, "reason": reason}, route)


@pytest.fixture()
def environment(tmp_path):
    app = create_app(tmp_path / "test.sqlite3")
    with TestClient(app) as client:
        with connection(app.state.db, write=True) as conn:
            password = hasher.hash(PASSWORD)
            for role, name in (("admin", "admin"), ("fleet", "fleet"), ("booking", "staff"),
                               ("booking", "staff2"), ("customer", "first"), ("customer", "second")):
                conn.execute("INSERT INTO users (role, name, email, password_hash) VALUES (?, ?, ?, ?)",
                             (role, name, f"{name}@example.cz", password))
            conn.execute(
                """INSERT INTO cars (brand, model, description, photo_url, daily_price)
                   VALUES ('Ferrari', '488 Spider', 'Popis vozu', '/static/cars/ferrari.webp', 25000)"""
            )
        yield app, client


def test_registration_login_logout(environment):
    _, client = environment
    fields = {"name": "Jana Nová", "email": "Jana@EXAMPLE.CZ", "password": PASSWORD}
    assert client.get("/vozy/1").status_code == 200
    assert client.get("/moje-rezervace", follow_redirects=False).headers["location"] == "/prihlaseni"
    assert post(client, "/registrace", {**fields, "password": "abc"}, "/registrace").status_code == 422
    assert post(client, "/registrace", fields).status_code == 303
    assert post(client, "/registrace", fields).status_code == 422
    login(client, "jana@example.cz")
    assert "Zatím nemáte žádné rezervace" in client.get("/moje-rezervace").text
    assert client.post("/odhlaseni", data={"csrf": "wrong"}).status_code == 403
    assert post(client, "/odhlaseni", {}).status_code == 303
    assert client.get("/moje-rezervace", follow_redirects=False).status_code == 303


def test_permissions_and_booking_ownership(environment):
    app, first = environment
    login(first, "first@example.cz")
    created = create_booking(first)
    assert created.status_code == 303
    assert "Čeká na vyřízení" in first.get(created.headers["location"]).text
    for route in ("/sprava/vozy", "/sprava/rezervace", "/sprava/uzivatele"):
        assert first.get(route).status_code == 403
    with TestClient(app) as second, TestClient(app) as fleet:
        login(second, "second@example.cz")
        assert second.get(created.headers["location"]).status_code == 404
        assert post(second, created.headers["location"] + "/zrusit", {}).status_code == 404
        login(fleet, "fleet@example.cz")
        assert fleet.get("/sprava/vozy").status_code == 200
        assert fleet.get("/sprava/rezervace").status_code == 403


def test_cancel_reject_and_validate_dates(environment):
    app, customer = environment
    login(customer, "first@example.cz")
    assert create_booking(customer, -1, 2).status_code == 422
    assert create_booking(customer, 4, 4).status_code == 422
    path = create_booking(customer).headers["location"]
    assert post(customer, path + "/zrusit", {}).status_code == 303
    assert "Zrušená" in customer.get(path).text
    assert post(customer, path + "/zrusit", {}).status_code == 409
    path = create_booking(customer).headers["location"]
    booking_id = int(path.rsplit("/", 1)[1])
    with TestClient(app) as staff:
        login(staff, "staff@example.cz")
        assert decide(staff, booking_id, "rejected").status_code == 409
        assert decide(staff, booking_id, "rejected", "Vozidlo čeká plánovaný servis.").status_code == 303
    assert "Vozidlo čeká plánovaný servis." in customer.get(path).text


def test_concurrent_approval_and_adjacent_terms(environment):
    app, first = environment
    login(first, "first@example.cz")
    assert create_booking(first).status_code == 303
    with TestClient(app) as second, TestClient(app) as a, TestClient(app) as b:
        login(second, "second@example.cz")
        assert create_booking(second).status_code == 303
        login(a, "staff@example.cz")
        login(b, "staff2@example.cz")
        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(lambda item: decide(*item, "approved"), [(a, 1), (b, 2)]))
        assert sorted(res.status_code for res in result) == [303, 409]
        assert "schválenou rezervaci" in next(res.text for res in result if res.status_code == 409)
        assert create_booking(second, 5, 7).status_code == 422
        assert create_booking(second, 6, 8).status_code == 303
        assert decide(a, 3, "approved").status_code == 303
        assert post(second, "/moje-rezervace/3/zrusit", {}).status_code == 409


def test_fleet_deactivation_and_preserved_price(environment):
    app, customer = environment
    login(customer, "first@example.cz")
    assert create_booking(customer).status_code == 303
    new_fields = {"brand": "Porsche", "model": "911 GT3", "description": "Popis",
                  "photo_url": "", "daily_price": "16600", "active": "1"}
    with TestClient(app) as fleet, TestClient(app) as staff:
        login(fleet, "fleet@example.cz")
        assert post(fleet, "/sprava/vozy/nove", new_fields, "/sprava/vozy/nove").status_code == 303
        assert "Porsche" in customer.get("/").text
        login(staff, "staff@example.cz")
        assert decide(staff, 1, "approved").status_code == 303
        assert create_booking(customer, 6, 8).status_code == 303
        update = dict(brand="Ferrari", model="488 Spider", description="Popis",
                      photo_url="/static/cars/ferrari.webp", daily_price="30000")
        assert post(fleet, "/sprava/vozy/1", update).status_code == 303
        assert customer.get("/vozy/1").status_code == 404
        assert decide(staff, 2, "approved").status_code == 409
        assert "50 000 Kč" in customer.get("/moje-rezervace/1").text
        assert post(fleet, "/sprava/vozy/1", {**update, "active": "1"}).status_code == 303
        assert create_booking(customer, 9, 10).status_code == 409
        assert create_booking(customer, 9, 10, 30000).status_code == 303


def test_admin_role_changes_and_account_lifecycle(environment):
    app, admin = environment
    login(admin, "admin@example.cz")
    assert all(admin.get(path).status_code == 200 for path in
               ("/sprava/vozy", "/sprava/rezervace", "/sprava/uzivatele"))
    assert post(admin, "/sprava/uzivatele/1", {"name": "admin", "email": "admin@example.cz", "role": "admin"}).status_code == 422
    with TestClient(app) as account:
        login(account, "first@example.cz")
        values = {"name": "Správce", "email": "first@example.cz", "role": "fleet", "active": "1"}
        assert post(admin, "/sprava/uzivatele/5", values).status_code == 303
        assert account.get("/sprava/vozy").status_code == 200
        assert account.get("/moje-rezervace").status_code == 403
        assert post(admin, "/sprava/uzivatele/5", {**values, "active": ""}).status_code == 303
        assert account.get("/sprava/vozy", follow_redirects=False).status_code == 303
        assert post(admin, "/sprava/uzivatele/5", values).status_code == 303
        login(account, "first@example.cz")
        assert account.get("/sprava/vozy").status_code == 200

        new_password = "Jiné-heslo-2026"
        assert post(admin, "/sprava/uzivatele/5", {**values, "new_password": new_password}).status_code == 303
        assert account.get("/sprava/vozy", follow_redirects=False).status_code == 303
        credentials = {"email": "first@example.cz", "password": PASSWORD}
        assert post(account, "/prihlaseni", credentials, "/prihlaseni").status_code == 401
        assert post(account, "/prihlaseni", {**credentials, "password": new_password}).status_code == 303
        assert account.get("/sprava/vozy").status_code == 200

        assert post(admin, "/sprava/uzivatele/1/smazat", {}).status_code == 409
        assert post(admin, "/sprava/uzivatele/5/smazat", {}).status_code == 303
        assert admin.get("/sprava/uzivatele/5").status_code == 404
        assert account.get("/sprava/vozy", follow_redirects=False).status_code == 303

    with TestClient(app) as customer:
        login(customer, "second@example.cz")
        assert create_booking(customer).status_code == 303
        assert post(admin, "/sprava/uzivatele/6/smazat", {}).status_code == 409
        assert admin.get("/sprava/uzivatele/6").status_code == 200


def test_errors_and_photo_assets(environment):
    _, client = environment
    assert client.get("/chybi").status_code == 404
    assert client.get("/static/cars/ferrari.webp").headers["content-type"] == "image/webp"
    assert client.post("/registrace", json={}).status_code == 415
    response = client.get("/vozy/1")
    assert "form-action 'self'" in response.headers["Content-Security-Policy"]
    assert response.headers["cache-control"] == "no-store"


def test_reservations_pagination(environment):
    app, customer = environment
    login(customer, "first@example.cz")
    with connection(app.state.db, write=True) as conn:
        conn.executemany(
            """INSERT INTO reservations (id, customer_id, car_id, start_date, end_date, daily_price)
               VALUES (?, 5, 1, '2027-01-01', '2027-01-02', 25000)""",
            [(i,) for i in range(1, 23)],
        )
    first_page = customer.get("/moje-rezervace")
    second_page = customer.get("/moje-rezervace?strana=2")
    assert "Strana 1 z 2" in first_page.text
    assert "Strana 2 z 2" in second_page.text
    assert first_page.text.count('class="record"') == 20
    assert second_page.text.count('class="record"') == 2


def test_seed_adds_catalogue_cars_without_overwriting_existing_data(environment, monkeypatch):
    app, client = environment
    monkeypatch.setenv("SUPERSPORTY_DB", str(app.state.db))
    monkeypatch.setattr("sys.argv", ["manage.py", "seed"])
    main()
    main()

    with connection(app.state.db) as conn:
        cars = conn.execute("SELECT id, model, daily_price, photo_url FROM cars ORDER BY id").fetchall()
    assert len(cars) == 9
    assert (cars[0]["id"], cars[0]["daily_price"]) == (1, 25000)
    assert all(client.get(car["photo_url"]).status_code == 200 for car in cars)
    page = client.get("/")
    assert page.text.count('class="car-card"') == 9
    assert "9 vozů" in page.text

    login(client, "fleet@example.cz")
    car = next(car for car in cars if car["model"] == "720S")
    url = f"/sprava/vozy/{car['id']}"
    fields = {"brand": "McLaren", "model": "720S", "description": "Ukázkový vůz",
              "photo_url": car["photo_url"], "daily_price": "36900", "active": "1"}
    assert post(client, url, fields, url).status_code == 303
    missing_photo = {**fields, "photo_url": "/static/cars/chybi.webp"}
    assert post(client, url, missing_photo, url).status_code == 422
