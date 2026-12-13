"""Otevírá SQLite databázi, načítá její schéma, doplňuje role a řídí potvrzení zápisů."""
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

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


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
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    with connection(path, write=True) as conn:
        conn.executemany("INSERT OR IGNORE INTO roles VALUES (?)", [(code,) for code in ROLES])


def configured_path():
    return Path(os.getenv("SUPERSPORTY_DB", "data/supersporty.sqlite3"))
