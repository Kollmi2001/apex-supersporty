"""Příkazy pro vytvoření databáze, doplnění ukázkových vozů a založení administrátora."""
import argparse
import getpass

from apex.db import configured_path, connection, initialize
from apex.forms import valid_email, valid_password
from apex.security import hasher
from apex.seed import seed_cars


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
            seed_cars(conn)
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
