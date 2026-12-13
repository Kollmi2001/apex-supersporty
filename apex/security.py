"""Hashuje a ověřuje hesla pomocí Argon2id a vytváří, hashuje a kontroluje bezpečnostní tokeny."""
import hashlib
import re
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

from .forms import valid_password


hasher = PasswordHasher()
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")


def token():
    return secrets.token_urlsafe(32)


def token_hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def valid_token(value):
    return TOKEN.fullmatch(value) is not None


def same_token(left, right):
    return valid_token(left) and valid_token(right) and secrets.compare_digest(left, right)


def verify_password(encoded, password):
    if not valid_password(password):
        return False
    try:
        return hasher.verify(encoded, password)
    except VerificationError:
        return False
