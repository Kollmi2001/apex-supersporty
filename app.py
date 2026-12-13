"""Předává hotovou aplikaci z apex/main.py Uvicornu při spuštění příkazem uvicorn app:app."""
from apex.main import app as app, create_app as create_app
from apex.web import CSRF as CSRF
