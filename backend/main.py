"""ASGI entrypoint.

    uvicorn main:app --host 127.0.0.1 --port 8000

Environment is read from ``backend/.env`` (see ``.env.example``).
"""
from __future__ import annotations

from nexus.api import create_app

app = create_app()

if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
