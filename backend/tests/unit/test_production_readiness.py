"""Unit test cho Giai đoạn 5 (Production Readiness):
- Cấu hình CORS `ALLOWED_ORIGINS` (chuẩn hóa dấu `/`, chặn `*` ở production).
- Endpoint `GET /health` & `GET /api/health` kiểm tra PostgreSQL + Redis (`200` / `503`).
- Global exception handlers trả thông báo tiếng Việt thân thiện và giữ CORS header trên lỗi 500.
- Chuẩn hóa URL kết nối Supabase PostgreSQL (`sslmode`, `pgbouncer`, cổng `6543`).
"""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel, Field
from sqlalchemy.exc import OperationalError

from app.core.config import Settings
from app.core.database import _normalize_asyncpg_url
from app.core.errors import install_exception_handlers, request_id_middleware
from app.main import create_app, resolve_allowed_origins


def test_resolve_allowed_origins_production_strips_slash_and_blocks_wildcard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "ALLOWED_ORIGINS",
        "*, https://smarttrip-ai.vercel.app/ , https://smarttrip.vn, https://smarttrip-ai.vercel.app",
    )
    settings = Settings(app_env="production", cors_origins="http://localhost:3000")
    origins = resolve_allowed_origins(settings)
    assert origins == ["https://smarttrip-ai.vercel.app", "https://smarttrip.vn"]


def test_normalize_asyncpg_url_supabase_pooler() -> None:
    raw = (
        "postgresql+asyncpg://postgres.abc123:secret@"
        "aws-0-ap-southeast-1.pooler.supabase.com:6543/postgres?sslmode=require&pgbouncer=true"
    )
    url, connect_args = _normalize_asyncpg_url(raw, statement_cache_size=None)
    assert "sslmode" not in url.query
    assert "pgbouncer" not in url.query
    assert connect_args["ssl"] == "require"
    assert connect_args["statement_cache_size"] == 0


async def test_health_endpoint_ok_and_unhealthy(monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app()

    async def ok() -> bool:
        return True

    async def fail() -> bool:
        return False

    monkeypatch.setattr("app.main.ping_database", ok)
    monkeypatch.setattr("app.main.ping_redis", ok)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        r = await c.get("/health")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "ok"
        assert body["services"] == {"postgresql": "up", "redis": "up"}
        assert body["database"] is True and body["redis"] is True

        # Redis down -> 503 degraded
        monkeypatch.setattr("app.main.ping_redis", fail)
        r_deg = await c.get("/health")
        assert r_deg.status_code == 503
        assert r_deg.json()["status"] == "degraded"
        assert r_deg.json()["services"] == {"postgresql": "up", "redis": "down"}

        # PostgreSQL down -> 503 unhealthy
        monkeypatch.setattr("app.main.ping_database", fail)
        r_down = await c.get("/api/health")
        assert r_down.status_code == 503
        assert r_down.json()["status"] == "unhealthy"


class _SamplePayload(BaseModel):
    num_travelers: int = Field(ge=1, le=20)


async def test_vietnamese_global_exception_handlers_and_cors_on_500() -> None:
    app = FastAPI()
    app.middleware("http")(request_id_middleware)
    install_exception_handlers(app, allowed_origins=["https://smarttrip-ai.vercel.app"])

    @app.post("/validate")
    async def _val(body: _SamplePayload) -> dict[str, int]:
        return {"n": body.num_travelers}

    @app.get("/db-down")
    async def _db_down() -> None:
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    @app.get("/boom")
    async def _boom() -> None:
        raise RuntimeError("secret stack info")

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        # 404 tiếng Việt
        r404 = await c.get("/khong-ton-tai")
        assert r404.status_code == 404
        assert r404.json()["error"]["code"] == "NOT_FOUND"
        assert "Không tìm thấy" in r404.json()["error"]["message"]

        # 422 Pydantic dịch sang tiếng Việt
        r422 = await c.post("/validate", json={})
        assert r422.status_code == 422
        assert "số lượng du khách" in r422.json()["error"]["message"].lower()

        # 503 SQLAlchemyError tiếng Việt, không lộ chi tiết nội bộ
        r503 = await c.get("/db-down")
        assert r503.status_code == 503
        assert r503.json()["error"]["code"] == "DATABASE_UNAVAILABLE"
        assert "cơ sở dữ liệu" in r503.json()["error"]["message"].lower()
        assert "connection refused" not in r503.text

        # 500 không lộ stack trace + vẫn trả CORS header cho domain Vercel được phép
        r500 = await c.get("/boom", headers={"Origin": "https://smarttrip-ai.vercel.app"})
        assert r500.status_code == 500
        assert r500.headers.get("Access-Control-Allow-Origin") == "https://smarttrip-ai.vercel.app"
        assert r500.json()["error"]["code"] == "INTERNAL_ERROR"
        assert "tạm thời" in r500.json()["error"]["message"].lower()
        assert "secret stack info" not in r500.text
