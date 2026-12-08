"""Argon2id passwords and opaque session and CSRF tokens."""
import hashlib
import re
import secrets
from hmac import compare_digest

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

hasher = PasswordHasher()
EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")


def valid_email(email):
    return len(email) <= 254 and EMAIL.fullmatch(email) is not None


def token():
    return secrets.token_urlsafe(32)


def token_hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def valid_token(value):
    return TOKEN.fullmatch(value) is not None


def same_token(left, right):
    return valid_token(left) and valid_token(right) and compare_digest(left, right)


def valid_password(password):
    return 4 <= len(password) <= 128


def verify_password(encoded, password):
    if not valid_password(password):
        return False
    try:
        return hasher.verify(encoded, password)
    except VerificationError:
        return False
