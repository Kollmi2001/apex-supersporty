"""Local commands for database initialization and administrator setup."""
import argparse
import getpass

from db import configured_path, connection, initialize
from forms import valid_email, valid_password
from security import hasher

DEMO_CARS = [
    ("Ferrari", "488 Spider", "Otevřený supersport s osmiválcem a dvouspojkovou převodovkou.",
     "/static/cars/ferrari.webp", 27900),
    ("Lamborghini", "Huracán EVO", "Atmosférický desetiválec a výrazný design kupé.",
     "/static/cars/huracan.webp", 34900),
    ("Porsche", "911 GT3", "Silniční sportovní vůz s atmosférickým šestiválcem a podvozkem naladěným na okruh.",
     "/static/cars/gt3.webp", 18900),
    ("McLaren", "720S", "Lehký britský supersport s osmiválcem a dvěma turbodmychadly.",
     "/static/cars/mclaren.webp", 36900),
    ("Audi", "R8 V10 plus", "Kupé s atmosférickým desetiválcem a pohonem všech kol.",
     "/static/cars/audi.webp", 22900),
    ("Chevrolet", "Corvette Stingray", "Americké kupé generace C8 s osmiválcem za sedadly.",
     "/static/cars/corvette.webp", 19900),
    ("BMW", "M4 Competition", "Sportovní kupé s přeplňovaným řadovým šestiválcem.",
     "/static/cars/bmw.webp", 14900),
    ("Nissan", "GT-R", "Japonské kupé generace R35 s pohonem všech kol.",
     "/static/cars/nissan.webp", 17900),
    ("Toyota", "GR Supra", "Sportovní kupé s třílitrovým řadovým šestiválcem.",
     "/static/cars/supra.webp", 11900),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="Vytvoří schéma databáze.")
    commands.add_parser("seed", help="Doplní ukázková vozidla do databáze.")
    admin = commands.add_parser("admin", help="Vytvoří nový účet administrátora.")
    admin.add_argument("email")
    admin.add_argument("--name", default="Administrátor")
    args = parser.parse_args()
    path = configured_path()
    initialize(path)
    if args.command == "init":
        print(f"Databáze je připravena: {path}")
    elif args.command == "seed":
        with connection(path, write=True) as conn:
            # Doplň jen chybějící vozy, aby seed nepřepsal úpravy správce.
            conn.executemany(
                """INSERT INTO cars (brand, model, description, photo_url, daily_price)
                   SELECT ?, ?, ?, ?, ?
                   WHERE NOT EXISTS (SELECT 1 FROM cars WHERE brand=? AND model=?)""",
                [(*car, *car[:2]) for car in DEMO_CARS],
            )
        print("Ukázková vozidla jsou připravena.")
    else:
        email = args.email.strip().casefold()
        name = args.name.strip()
        if not valid_email(email) or not 1 <= len(name) <= 100:
            parser.error("Zadejte platné jméno a e-mail.")
        password = getpass.getpass("Heslo administrátora: ")
        if password != getpass.getpass("Heslo znovu: ") or not valid_password(password):
            parser.error("Hesla se musí shodovat a mít 4 až 128 znaků.")
        encoded = hasher.hash(password)
        with connection(path, write=True) as conn:
            if conn.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
                parser.error("Účet s tímto e-mailem už existuje.")
            conn.execute("INSERT INTO users (role, name, email, password_hash) VALUES ('admin', ?, ?, ?)",
                         (name, email, encoded))
        print(f"Vytvořen aktivní účet administrátora: {email}")


if __name__ == "__main__":
    main()
