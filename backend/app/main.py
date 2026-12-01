"""SmartTrip AI — FastAPI entrypoint (Production Ready).

Chạy dev:   cd backend && uv run uvicorn app.main:app --reload --port 8000
Chạy prod:  uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import Settings, get_settings
from app.core.database import dispose_engine, init_engine, ping_database
from app.core.errors import install_exception_handlers, request_id_middleware
from app.core.redis import close_redis, get_redis, init_redis, ping_redis
from app.routers import itinerary_router
from app.services.ai_planner_service import AIPlannerService, GeminiPlanGenerator, PlanGenerator
from app.services.weather_service import WeatherService

logger = logging.getLogger("smarttrip")


def resolve_allowed_origins(settings: Settings) -> list[str]:
    """Đọc danh sách domain Frontend được phép gọi API từ biến ALLOWED_ORIGINS (ưu tiên prod).

    * Production: đọc `ALLOWED_ORIGINS` (VD: `https://smarttrip-ai.vercel.app`), tự cắt dấu `/`
      thừa cuối URL và chặn wildcard `*` để bảo mật.
    * Development: fallback sang `CORS_ORIGINS` (mặc định `http://localhost:3000`).
    """
    is_prod = settings.app_env.lower() == "production"
    env_allowed = os.getenv("ALLOWED_ORIGINS", "").strip() or settings.allowed_origins.strip()
    raw_origins = env_allowed or settings.cors_origins

    origins: list[str] = []
    seen: set[str] = set()
    for item in raw_origins.split(","):
        origin = item.strip().rstrip("/")
        if not origin or origin in seen:
            continue
        if origin == "*" and is_prod:
            logger.warning("Bỏ qua wildcard '*' trong ALLOWED_ORIGINS ở môi trường production")
            continue
        seen.add(origin)
        origins.append(origin)

    if is_prod and not env_allowed:
        logger.warning(
            "ALLOWED_ORIGINS chưa được thiết lập trên production; đang dùng giá trị dự phòng: %s",
            origins,
        )
    return origins


def build_plan_generator() -> PlanGenerator | None:
    settings = get_settings()
    if not settings.gemini_api_key:
        logger.warning("GEMINI_API_KEY trống — mọi lịch trình sẽ dùng planner deterministic")
        return None
    from google import genai

    client = genai.Client(api_key=settings.gemini_api_key)
    return GeminiPlanGenerator(
        client,
        model=settings.gemini_model,
        temperature=settings.gemini_temperature,
        thinking_budget=settings.gemini_thinking_budget,
        timeout_s=settings.gemini_timeout_s,
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    init_engine()
    init_redis()
    http = httpx.AsyncClient(headers={"User-Agent": "SmartTripAI/1.0"})
    app.state.http = http
    app.state.weather_service = WeatherService(
        http,
        get_redis(),
        base_url=settings.open_meteo_base_url,
        timeout_s=settings.open_meteo_timeout_s,
        cache_ttl_s=settings.weather_cache_ttl_s,
        timezone=settings.timezone,
    )
    app.state.ai_planner = AIPlannerService(
        build_plan_generator(),
        max_attempts=settings.gemini_max_attempts,
        max_candidates=settings.ai_max_candidates,
    )
    logger.info(
        "SmartTrip AI khởi động (env=%s, allowed_origins=%s)",
        settings.app_env,
        resolve_allowed_origins(settings),
    )
    try:
        yield
    finally:
        await http.aclose()
        await close_redis()
        await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    is_prod = settings.app_env.lower() == "production"
    allowed_origins = resolve_allowed_origins(settings)
    origin_regex = settings.allowed_origin_regex.strip() or None

    app = FastAPI(
        title="SmartTrip AI API",
        version="1.0.0",
        description="Lịch trình du lịch tự túc cân đối ngân sách, thời tiết & giờ mở cửa.",
        lifespan=lifespan,
        docs_url=None if is_prod else "/docs",
        redoc_url=None,
        openapi_url=None if is_prod else "/openapi.json",
    )

    app.middleware("http")(request_id_middleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_origin_regex=origin_regex,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Accept", "Content-Type", "X-Owner-Token", "X-Request-ID"],
        expose_headers=[
            "X-Request-ID",
            "X-RateLimit-Limit",
            "X-RateLimit-Remaining",
            "X-RateLimit-Reset",
            "Retry-After",
        ],
        max_age=600,
    )

    # Global exception handlers trả thông báo tiếng Việt thân thiện cho Frontend
    install_exception_handlers(
        app,
        allowed_origins=allowed_origins,
        allowed_origin_regex=origin_regex,
    )
    app.include_router(itinerary_router.router)

    @app.get("/health", tags=["system"])
    @app.get("/api/health", tags=["system"])
    async def health() -> JSONResponse:
        """Kiểm tra kết nối trực tiếp tới PostgreSQL & Redis (Render / Docker HEALTHCHECK)."""
        db_ok, redis_ok = await asyncio.gather(ping_database(), ping_redis())
        healthy = db_ok and redis_ok
        if healthy:
            status_label = "ok"
        elif db_ok:
            status_label = "degraded"
        else:
            status_label = "unhealthy"

        planner = getattr(app.state, "ai_planner", None)
        payload: dict[str, object] = {
            "status": status_label,
            "environment": settings.app_env,
            "services": {
                "postgresql": "up" if db_ok else "down",
                "redis": "up" if redis_ok else "down",
            },
            "database": db_ok,
            "redis": redis_ok,
            "ai_enabled": bool(planner and planner.ai_enabled),
        }
        return JSONResponse(payload, status_code=200 if healthy else 503)

    return app


app = create_app()
