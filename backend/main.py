"""Entrypoint tương thích ở thư mục gốc `backend/`.

Cho phép khởi chạy bằng cả hai cách:
  * `uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}`
  * `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}`
"""

from __future__ import annotations

from app.main import app, create_app, lifespan, resolve_allowed_origins

__all__ = ["app", "create_app", "lifespan", "resolve_allowed_origins"]
