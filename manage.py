"""Local commands for database initialization and administrator setup."""
import argparse
import getpass

from db import configured_path, connection, initialize
from security import hasher, valid_email, valid_password

DEMO_CARS = [
    ("Ferrari", "488 Spider", "Otevřený supersport s osmiválcem a dvouspojkovou převodovkou.",
     "/static/cars/ferrari.webp", 27900),
    ("Lamborghini", "Huracán EVO", "Atmosférický desetiválec a výrazný design kupé.",
     "/static/cars/huracan.webp", 34900),
    ("Porsche", "911 GT3", "Silniční sportovní vůz s atmosférickým šestiválcem a podvozkem naladěným na okruh.",
     "/static/cars/gt3.webp", 18900),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="Vytvoří schéma databáze.")
    commands.add_parser("seed", help="Přidá tři ukázková vozidla.")
    admin = commands.add_parser("admin", help="Vytvoří nový účet administrátora.")
    admin.add_argument("email")
    admin.add_argument("--name", default="Administrátor")
    args = parser.parse_args()
    path = configured_path()
    initialize(path)
    if args.command == "init":
        print(f"Databáze je připravena: {path}")
    if args.command == "seed":
        with connection(path, write=True) as conn:
            for car in DEMO_CARS:
                match = conn.execute("SELECT id FROM cars WHERE brand=? AND model=?", car[:2]).fetchone()
                if not match:
                    conn.execute(
                        "INSERT INTO cars (brand, model, description, photo_url, daily_price) VALUES (?, ?, ?, ?, ?)",
                        car,
                    )
        print("Ukázková vozidla jsou připravena.")
    if args.command == "admin":
        email = args.email.strip().casefold()
        name = args.name.strip()
        if not valid_email(email) or not 1 <= len(name) <= 100:
            parser.error("Zadejte platné jméno a e-mail.")
        password = getpass.getpass("Heslo administrátora: ")
        if password != getpass.getpass("Heslo znovu: ") or not valid_password(password):
            parser.error("Hesla se musí shodovat a mít 12 až 128 znaků.")
        encoded = hasher.hash(password)
        with connection(path, write=True) as conn:
            if conn.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
                parser.error("Účet s tímto e-mailem už existuje.")
            conn.execute("INSERT INTO users (role, name, email, password_hash) VALUES ('admin', ?, ?, ?)",
                         (name, email, encoded))
        print(f"Vytvořen aktivní účet administrátora: {email}")


if __name__ == "__main__":
    main()
