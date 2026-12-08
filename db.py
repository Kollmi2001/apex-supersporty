"""SQLite schema and transaction helpers."""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

ROLES = {
    "customer": "Zákazník",
    "fleet": "Správce vozidel",
    "booking": "Správce rezervací",
    "admin": "Administrátor",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS roles (
    code TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    role TEXT NOT NULL REFERENCES roles(code),
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);
CREATE TABLE IF NOT EXISTS cars (
    id INTEGER PRIMARY KEY,
    brand TEXT NOT NULL,
    model TEXT NOT NULL,
    description TEXT NOT NULL,
    photo_url TEXT NOT NULL,
    daily_price INTEGER NOT NULL CHECK (daily_price > 0),
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);
CREATE TABLE IF NOT EXISTS reservations (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES users(id),
    car_id INTEGER NOT NULL REFERENCES cars(id),
    decided_by INTEGER REFERENCES users(id),
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL CHECK (end_date > start_date),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected', 'cancelled')),
    daily_price INTEGER NOT NULL CHECK (daily_price > 0),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    closed_at TEXT,
    rejection_reason TEXT,
    CHECK (
        (status = 'pending' AND closed_at IS NULL AND decided_by IS NULL AND rejection_reason IS NULL)
        OR (status = 'cancelled' AND closed_at IS NOT NULL AND decided_by IS NULL AND rejection_reason IS NULL)
        OR (status = 'approved' AND closed_at IS NOT NULL AND decided_by IS NOT NULL AND rejection_reason IS NULL)
        OR (status = 'rejected' AND closed_at IS NOT NULL AND decided_by IS NOT NULL
            AND rejection_reason IS NOT NULL AND length(trim(rejection_reason)) > 0)
    )
);
CREATE INDEX IF NOT EXISTS reservation_conflicts
    ON reservations(car_id, status, start_date, end_date);
CREATE INDEX IF NOT EXISTS reservation_customer ON reservations(customer_id, id);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    expires_at INTEGER NOT NULL
);
"""

@contextmanager
def connection(path, *, write=False):
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        if write:
            conn.execute("BEGIN IMMEDIATE")
        yield conn
        if write:
            conn.commit()
    finally:
        conn.close()


def initialize(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with connection(path) as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
    with connection(path, write=True) as conn:
        conn.executemany("INSERT OR IGNORE INTO roles VALUES (?)", [(code,) for code in ROLES])


def configured_path():
    return Path(os.getenv("SUPERSPORTY_DB", "data/supersporty.sqlite3"))
