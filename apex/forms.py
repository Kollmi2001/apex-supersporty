"""Ořezává mezery u jména a e-mailu, sjednocuje zápis e-mailu a ověřuje údaje účtu i délku hesla."""
import re


EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


def valid_email(email):
    return len(email) <= 254 and EMAIL.fullmatch(email) is not None


def valid_password(password):
    return 4 <= len(password) <= 128


def account_fields(fields):
    values = {key: fields.get(key, "").strip() for key in ("name", "email")}
    values["email"] = values["email"].casefold()
    errors = {}
    if not 1 <= len(values["name"]) <= 100:
        errors["name"] = "Zadejte jméno dlouhé 1 až 100 znaků."
    if not valid_email(values["email"]):
        errors["email"] = "Zadejte platný e-mail."
    return values, errors
