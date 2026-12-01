"""Rate limiting bằng Redis — sliding window (sorted set), dùng làm FastAPI dependency.

    @router.post("/itineraries/generate", dependencies=[Depends(generate_limiter)])

* Key: `rl:{scope}:{ip}`; mỗi lượt là 1 member (score = epoch ms).
* Lượt bị từ chối KHÔNG được tính (bị xóa ngay) để người dùng không bị khóa lâu hơn.
* Redis lỗi -> fail-open (cho qua, ghi log) theo PROJECT_SPEC 13.2.
* Header: X-RateLimit-Limit / X-RateLimit-Remaining / X-RateLimit-Reset; 429 kèm Retry-After.
"""

from __future__ import annotations

import logging
import math
import time
import uuid
from dataclasses import dataclass

from fastapi import Request, Response

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.redis import get_redis

logger = logging.getLogger(__name__)


def client_ip(request: Request) -> str:
    if get_settings().trust_proxy_headers:
        fwd = request.headers.get("X-Forwarded-For")
        if fwd:
            return fwd.split(",")[0].strip()
        real = request.headers.get("X-Real-IP")
        if real:
            return real.strip()
    return request.client.host if request.client else "unknown"


@dataclass(frozen=True, slots=True)
class RateLimitResult:
    allowed: bool
    limit: int
    remaining: int
    reset_after_s: int


class RedisRateLimiter:
    def __init__(self, scope: str, limit: int, window_s: int) -> None:
        if limit < 1 or window_s < 1:
            raise ValueError("limit và window_s phải ≥ 1")
        self.scope = scope
        self.limit = limit
        self.window_s = window_s

    def key_for(self, ip: str) -> str:
        return f"rl:{self.scope}:{ip}"

    async def hit(self, request: Request, response: Response | None = None) -> RateLimitResult:
        ip = client_ip(request)
        key = self.key_for(ip)
        now_ms = int(time.time() * 1000)
        window_ms = self.window_s * 1000
        member = f"{now_ms}-{uuid.uuid4().hex[:8]}"
        redis = get_redis()
        try:
            async with redis.pipeline(transaction=True) as pipe:
                pipe.zremrangebyscore(key, 0, now_ms - window_ms)
                pipe.zadd(key, {member: now_ms})
                pipe.zcard(key)
                pipe.zrange(key, 0, 0, withscores=True)
                pipe.expire(key, self.window_s + 60)
                _, _, count, oldest, _ = await pipe.execute()
        except Exception as exc:  # noqa: BLE001 - fail-open
            logger.warning("Rate limiter Redis lỗi (%s): %s — cho qua", key, exc)
            return RateLimitResult(True, self.limit, self.limit, self.window_s)

        oldest_ms = int(oldest[0][1]) if oldest else now_ms
        reset_after_s = max(1, math.ceil((oldest_ms + window_ms - now_ms) / 1000))
        allowed = int(count) <= self.limit
        remaining = max(0, self.limit - int(count)) if allowed else 0
        headers = {
            "X-RateLimit-Limit": str(self.limit),
            "X-RateLimit-Remaining": str(remaining),
            "X-RateLimit-Reset": str(reset_after_s),
        }
        if not allowed:
            try:
                await redis.zrem(key, member)  # không tính lượt bị từ chối
            except Exception:  # noqa: BLE001
                pass
            raise AppError(
                "RATE_LIMITED",
                f"Bạn đã dùng hết {self.limit} lượt tạo lịch trình trong "
                f"{self.window_s // 3600 or 1} giờ. Thử lại sau {reset_after_s // 60 + 1} phút.",
                429,
                details={
                    "limit": self.limit,
                    "window_s": self.window_s,
                    "retry_after_s": reset_after_s,
                },
                headers={**headers, "Retry-After": str(reset_after_s)},
            )
        if response is not None:
            response.headers.update(headers)
        return RateLimitResult(True, self.limit, remaining, reset_after_s)

    async def __call__(self, request: Request, response: Response) -> None:
        await self.hit(request, response)


def generate_limiter() -> RedisRateLimiter:
    """10 lượt gọi AI / giờ / IP (tạo mới + recalculate mode=ai) — bảo vệ quota Gemini."""
    return RedisRateLimiter("ai_generate", get_settings().rate_limit_generate_per_hour, 3600)


def recalc_fast_limiter() -> RedisRateLimiter:
    return RedisRateLimiter("recalc_fast", get_settings().rate_limit_recalc_fast_per_hour, 3600)
