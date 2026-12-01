"""Kết nối PostgreSQL bằng SQLAlchemy 2.0 Async (driver asyncpg).

* Engine/sessionmaker được tạo LƯỜI (lazy) để import module không mở kết nối.
* `get_session()`: FastAPI dependency.
* `session_scope()`: script/service tự quản transaction (commit/rollback).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def _normalize_asyncpg_url(
    raw_url: str, statement_cache_size: int | None
) -> tuple[URL, dict[str, Any]]:
    """Chuẩn hóa URL PostgreSQL cho asyncpg (Supabase TLS & Transaction Pooler :6543)."""
    url = make_url(raw_url)
    extra_connect_args: dict[str, Any] = {}
    query = dict(url.query)

    sslmode = str(query.pop("sslmode", "")).lower()
    pgbouncer = str(query.pop("pgbouncer", "")).lower()
    url = url.set(query=query)

    host = (url.host or "").lower()
    is_supabase = host.endswith(".supabase.co") or host.endswith(".supabase.com")

    if sslmode == "disable":
        extra_connect_args["ssl"] = False
    elif sslmode in {"require", "verify-ca", "verify-full", "prefer"} or (
        is_supabase and "ssl" not in query
    ):
        extra_connect_args["ssl"] = "require"

    if statement_cache_size is not None:
        extra_connect_args["statement_cache_size"] = statement_cache_size
    elif url.port == 6543 or pgbouncer in {"1", "true", "yes"}:
        extra_connect_args["statement_cache_size"] = 0

    return url, extra_connect_args


def init_engine(database_url: str | None = None, **engine_kwargs: Any) -> AsyncEngine:
    """Khởi tạo (hoặc khởi tạo lại) engine toàn cục. Gọi trong lifespan của FastAPI hoặc test."""
    global _engine, _sessionmaker
    settings = get_settings()
    raw_url = database_url or settings.database_url
    url, cloud_connect_args = _normalize_asyncpg_url(raw_url, settings.db_statement_cache_size)

    connect_args: dict[str, Any] = {
        "command_timeout": 30,
        **cloud_connect_args,
    }
    # Supabase Transaction Pooler (:6543) có thể bỏ qua server_settings tùy chỉnh,
    # nhưng truyền application_name/timezone vẫn an toàn trên PostgreSQL 16 & Supavisor.
    if connect_args.get("statement_cache_size") != 0:
        connect_args["server_settings"] = {
            "application_name": "smarttrip-backend",
            "timezone": settings.timezone,
        }

    if "connect_args" in engine_kwargs:
        connect_args.update(engine_kwargs.pop("connect_args"))

    kwargs: dict[str, Any] = {
        "pool_size": settings.db_pool_size,
        "max_overflow": settings.db_max_overflow,
        "pool_pre_ping": True,
        "pool_recycle": 1800,
        "echo": settings.db_echo,
        "connect_args": connect_args,
    }
    kwargs.update(engine_kwargs)
    if "poolclass" in engine_kwargs:  # VD NullPool khi test: không nhận tham số pool
        for k in ("pool_size", "max_overflow", "pool_recycle"):
            kwargs.pop(k, None)
    _engine = create_async_engine(url, **kwargs)
    _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False, autoflush=False)
    return _engine


def get_engine() -> AsyncEngine:
    return _engine if _engine is not None else init_engine()


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    if _sessionmaker is None:
        init_engine()
    assert _sessionmaker is not None
    return _sessionmaker


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: 1 session / request, tự đóng khi xong."""
    async with get_sessionmaker()() as session:
        yield session


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """Transaction scope: commit khi thành công, rollback khi lỗi."""
    async with get_sessionmaker()() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def ping_database() -> bool:
    try:
        async with get_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 - health check không được ném lỗi
        return False


async def dispose_engine() -> None:
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _sessionmaker = None
