"""Kept so `uvicorn main:app` from before v1.0 still works. The app lives in harbor/api.py."""

from harbor.api import app  # noqa: F401
