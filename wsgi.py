"""Production WSGI entrypoint used by Gunicorn and other process managers."""

from app import create_app

app = create_app()
