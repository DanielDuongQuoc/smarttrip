"""Cấu hình ứng dụng (pydantic-settings).

Thứ tự ưu tiên: biến môi trường > backend/.env > .env (thư mục gốc) > giá trị mặc định.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # File sau ghi đè file trước -> backend/.env thắng .env gốc
        env_file=(ROOT_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    log_level: str = "INFO"
    timezone: str = "Asia/Ho_Chi_Minh"

    # PostgreSQL
    database_url: str = (
        "postgresql+asyncpg://smarttrip:smarttrip_dev_password@localhost:5432/smarttrip"
    )
    db_pool_size: int = 10
    db_max_overflow: int = 10
    db_echo: bool = False
    # None = tự động đặt 0 khi dùng Supabase Transaction Pooler (:6543 / pgbouncer=true)
    db_statement_cache_size: int | None = None

    # Redis
    redis_url: str = "redis://localhost:6379/0"
    redis_socket_timeout_s: float = 2.0

    # Open-Meteo
    open_meteo_base_url: str = "https://api.open-meteo.com/v1/forecast"
    open_meteo_timeout_s: float = 8.0
    weather_cache_ttl_s: int = 6 * 3600

    # HTTP / Web / CORS
    public_web_base_url: str = "http://localhost:3000"
    # Ưu tiên ALLOWED_ORIGINS ở production; giữ CORS_ORIGINS tương thích ngược cho local dev
    allowed_origins: str = ""
    cors_origins: str = "http://localhost:3000"
    allowed_origin_regex: str = ""
    trust_proxy_headers: bool = False

    # Gemini
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_timeout_s: float = 45.0
    gemini_temperature: float = 0.4
    gemini_thinking_budget: int = 0  # 0 = tắt "thinking" để giảm độ trễ
    gemini_max_attempts: int = 2  # tổng số lần gọi / request (PROJECT_SPEC 6.2)
    ai_max_candidates: int = 30

    # Rate limit (sliding window, Redis)
    rate_limit_generate_per_hour: int = 10  # tạo mới + recalculate mode=ai
    rate_limit_recalc_fast_per_hour: int = 120

    # Lịch trình
    trip_ttl_days: int = 180
    itinerary_cache_ttl_s: int = 3600

    @property
    def cors_origin_list(self) -> list[str]:
        raw = self.allowed_origins.strip() or self.cors_origins
        seen: set[str] = set()
        origins: list[str] = []
        for item in raw.split(","):
            origin = item.strip().rstrip("/")
            if not origin or origin in seen:
                continue
            if self.app_env == "production" and origin == "*":
                continue
            seen.add(origin)
            origins.append(origin)
        return origins

    @field_validator("database_url")
    @classmethod
    def _force_asyncpg_driver(cls, v: str) -> str:
        """Chấp nhận `postgresql://` và tự chuyển sang driver async."""
        if v.startswith("postgres://"):
            v = "postgresql://" + v[len("postgres://") :]
        if v.startswith("postgresql://"):
            v = "postgresql+asyncpg://" + v[len("postgresql://") :]
        return v


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
