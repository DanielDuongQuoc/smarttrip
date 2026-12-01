"""Kết nối Redis 7 bằng `redis.asyncio` (client toàn cục, tạo lười).

Redis chỉ dùng cho cache & rate limit, nên mọi lỗi Redis phải được nơi gọi xử lý theo kiểu
fail-open (PROJECT_SPEC Mục 13.2).
"""

from __future__ import annotations

from redis.asyncio import Redis

from app.core.config import get_settings

_client: Redis | None = None


def init_redis(url: str | None = None) -> Redis:
    global _client
    settings = get_settings()
    # Hỗ trợ cả redis:// (local) và rediss:// (Upstash Redis TLS trên production)
    _client = Redis.from_url(
        url or settings.redis_url,
        decode_responses=True,
        socket_timeout=settings.redis_socket_timeout_s,
        socket_connect_timeout=settings.redis_socket_timeout_s,
        retry_on_timeout=True,
        health_check_interval=30,
    )
    return _client


def get_redis() -> Redis:
    """FastAPI dependency / service helper."""
    return _client if _client is not None else init_redis()


async def ping_redis() -> bool:
    try:
        return bool(await get_redis().ping())
    except Exception:  # noqa: BLE001
        return False


async def close_redis() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
    _client = None
