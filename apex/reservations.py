"""Ověřuje termíny a dostupnost aut, mění stav rezervací a počítá dny pronájmu a celkovou cenu."""
from datetime import date, datetime
from zoneinfo import ZoneInfo

PRAGUE = ZoneInfo("Europe/Prague")
RESERVATION_SELECT = """
    SELECT r.*, c.brand, c.model, u.name AS customer_name, u.email AS customer_email
    FROM reservations r JOIN cars c ON c.id=r.car_id JOIN users u ON u.id=r.customer_id
"""


def parse_term(start_value, end_value):
    try:
        start = date.fromisoformat(start_value)
        end = date.fromisoformat(end_value)
    except ValueError:
        raise ValueError("Vyplňte platné datum převzetí i vrácení.") from None
    if start.isoformat() != start_value or end.isoformat() != end_value:
        raise ValueError("Použijte datum ve formátu RRRR-MM-DD.")
    if start < today():
        raise ValueError("Datum převzetí nesmí být v minulosti.")
    if end <= start:
        raise ValueError("Vůz vraťte nejdříve den po převzetí.")
    return start.isoformat(), end.isoformat()


def today():
    return datetime.now(PRAGUE).date()


def check_availability(conn, car, start, end):
    if not car["active"]:
        raise ValueError("Tento vůz je vyřazený z nabídky.")
    conflict = conn.execute(
        """SELECT 1 FROM reservations WHERE car_id=? AND status='approved'
           AND start_date < ? AND end_date > ? LIMIT 1""",
        (car["id"], end, start),
    ).fetchone()
    if conflict:
        raise ValueError("Vůz už má v tomto termínu schválenou rezervaci. Vyberte jiný termín.")


def find_reservation(conn, reservation_id, customer_id=None):
    query = RESERVATION_SELECT + " WHERE r.id=?"
    if customer_id is None:
        return conn.execute(query, (reservation_id,)).fetchone()
    return conn.execute(query + " AND r.customer_id=?", (reservation_id, customer_id)).fetchone()


def transition(conn, reservation, action, actor_id=None, reason=""):
    """Run inside a write transaction so availability and decision are atomic."""
    if reservation["status"] != "pending":
        raise ValueError("Žádost už byla vyřízena nebo zrušena.")
    if action == "approved":
        start, end = parse_term(reservation["start_date"], reservation["end_date"])
        car = conn.execute("SELECT * FROM cars WHERE id=?", (reservation["car_id"],)).fetchone()
        check_availability(conn, car, start, end)
    if action == "rejected" and not 1 <= len(reason) <= 500:
        raise ValueError("Vyplňte důvod zamítnutí v rozsahu 1 až 500 znaků.")
    conn.execute(
        """UPDATE reservations SET status=?, decided_by=?, rejection_reason=?,
           closed_at=CURRENT_TIMESTAMP WHERE id=? AND status='pending'""",
        (action, actor_id, reason if action == "rejected" else None, reservation["id"]),
    )


def reservation_display(row):
    result = dict(row)
    result["days"] = (date.fromisoformat(row["end_date"]) - date.fromisoformat(row["start_date"])).days
    result["total"] = result["days"] * row["daily_price"]
    return result
