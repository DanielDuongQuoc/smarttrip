"""Weather service — Open-Meteo hourly forecast, gom theo buổi, cache Redis 6 giờ.

Luồng:
  1. Đọc cache `weather:{destination_slug}:{start_date}:{end_date}` (fail-open nếu Redis lỗi).
  2. Gọi Open-Meteo (hourly: temperature_2m, precipitation_probability, weather_code) cho phần
     ngày nằm trong tầm dự báo [hôm nay, hôm nay + 15].
  3. Gom từng ngày thành 3 buổi MORNING / AFTERNOON / EVENING;
     xác suất mưa TRUNG BÌNH của buổi >= 60% -> prefer_indoor = True.
  4. Ngày ngoài tầm dự báo hoặc API lỗi -> status UNAVAILABLE, prefer_indoor = False, kèm warning.
     Không bao giờ chặn việc tạo lịch trình chỉ vì thời tiết (PROJECT_SPEC Mục 8).
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import date, datetime, time, timedelta
from statistics import fmean
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import httpx

from app.core.constants import (
    FORECAST_HORIZON_DAYS,
    RAIN_PROBABILITY_THRESHOLD,
    SESSION_ORDER,
    SESSION_WINDOWS,
    TIMEZONE,
    WEATHER_CACHE_TTL_S,
    SessionName,
)
from app.schemas.weather import DailyWeather, SessionWeather, WeatherForecast

logger = logging.getLogger(__name__)

HOURLY_VARIABLES = ("temperature_2m", "precipitation_probability", "weather_code")
MAX_RANGE_DAYS = 16

WARN_API_ERROR = "WEATHER_API_ERROR"
WARN_UNAVAILABLE = "WEATHER_UNAVAILABLE"


class CacheBackend(Protocol):
    """Tập con API của redis.asyncio.Redis mà service cần (dễ thay bằng fake khi test)."""

    def get(self, name: str) -> Awaitable[Any]: ...
    def set(self, name: str, value: str, ex: int | None = None) -> Awaitable[Any]: ...


class WeatherServiceError(ValueError):
    pass


# =============================================================================
# Hàm thuần: gom dữ liệu theo buổi
# =============================================================================
def _round1(v: float | None) -> float | None:
    return None if v is None else round(v, 1)


def summarize_session(
    session: SessionName, samples: Sequence[tuple[time, float | None, float | None, int | None]]
) -> SessionWeather:
    """samples: (giờ, nhiệt độ, xác suất mưa, weather_code) của MỘT ngày."""
    start, end = SESSION_WINDOWS[session]
    picked = [s for s in samples if start <= s[0] < end]
    temps = [s[1] for s in picked if s[1] is not None]
    probs = [s[2] for s in picked if s[2] is not None]
    codes = [s[3] for s in picked if s[3] is not None]
    avg_prob = fmean(probs) if probs else None
    return SessionWeather(
        session=session,
        start=start,
        end=end,
        hours_count=len(picked),
        avg_temperature_c=_round1(fmean(temps)) if temps else None,
        min_temperature_c=_round1(min(temps)) if temps else None,
        max_temperature_c=_round1(max(temps)) if temps else None,
        avg_precipitation_probability=_round1(avg_prob),
        max_precipitation_probability=_round1(max(probs)) if probs else None,
        worst_weather_code=max(codes) if codes else None,
        # So sánh trên giá trị CHƯA làm tròn để biên 60% chính xác
        prefer_indoor=avg_prob is not None and avg_prob >= RAIN_PROBABILITY_THRESHOLD,
    )


def _unavailable_day(d: date) -> DailyWeather:
    return DailyWeather(
        date=d,
        status="UNAVAILABLE",
        sessions=[
            SessionWeather(session=s, start=SESSION_WINDOWS[s][0], end=SESSION_WINDOWS[s][1])
            for s in SESSION_ORDER
        ],
    )


def aggregate_hourly(
    hourly: Mapping[str, Sequence[Any]], start_date: date, end_date: date
) -> list[DailyWeather]:
    """Block `hourly` của Open-Meteo -> danh sách ngày × 3 buổi (đủ mọi ngày trong khoảng)."""
    times = hourly.get("time") or []
    temps = hourly.get("temperature_2m") or [None] * len(times)
    probs = hourly.get("precipitation_probability") or [None] * len(times)
    codes = hourly.get("weather_code") or [None] * len(times)

    by_date: dict[date, list[tuple[time, float | None, float | None, int | None]]] = defaultdict(
        list
    )
    for ts, t, p, c in zip(times, temps, probs, codes, strict=False):
        dt = datetime.fromisoformat(ts)  # "2026-12-20T13:00" (đã theo timezone yêu cầu)
        by_date[dt.date()].append(
            (
                dt.time(),
                None if t is None else float(t),
                None if p is None else float(p),
                None if c is None else int(c),
            )
        )

    days: list[DailyWeather] = []
    d = start_date
    while d <= end_date:
        samples = by_date.get(d)
        if not samples:
            days.append(_unavailable_day(d))
        else:
            days.append(
                DailyWeather(
                    date=d,
                    status="FORECAST",
                    sessions=[summarize_session(s, samples) for s in SESSION_ORDER],
                )
            )
        d += timedelta(days=1)
    return days


# =============================================================================
# Service
# =============================================================================
class WeatherService:
    def __init__(
        self,
        http_client: httpx.AsyncClient,
        cache: CacheBackend | None = None,
        *,
        base_url: str = "https://api.open-meteo.com/v1/forecast",
        timeout_s: float = 8.0,
        cache_ttl_s: int = WEATHER_CACHE_TTL_S,
        timezone: str = TIMEZONE,
        today_provider: Callable[[], date] | None = None,
    ) -> None:
        self._http = http_client
        self._cache = cache
        self._base_url = base_url
        self._timeout_s = timeout_s
        self._cache_ttl_s = cache_ttl_s
        self._timezone = timezone
        self._today = today_provider or (lambda: datetime.now(ZoneInfo(timezone)).date())

    @staticmethod
    def cache_key(destination_slug: str, start_date: date, end_date: date) -> str:
        return f"weather:{destination_slug}:{start_date.isoformat()}:{end_date.isoformat()}"

    async def get_forecast(
        self,
        *,
        destination_slug: str,
        lat: float,
        lng: float,
        start_date: date,
        end_date: date,
    ) -> WeatherForecast:
        if end_date < start_date:
            raise WeatherServiceError("end_date phải >= start_date")
        if (end_date - start_date).days + 1 > MAX_RANGE_DAYS:
            raise WeatherServiceError(f"Khoảng ngày tối đa {MAX_RANGE_DAYS} ngày")

        key = self.cache_key(destination_slug, start_date, end_date)
        cached = await self._cache_get(key)
        if cached is not None:
            return cached

        today = self._today()
        horizon_end = today + timedelta(days=FORECAST_HORIZON_DAYS - 1)
        fetch_start, fetch_end = max(start_date, today), min(end_date, horizon_end)

        hourly: Mapping[str, Sequence[Any]] = {}
        warnings: list[str] = []
        api_failed = False
        if fetch_start <= fetch_end:
            try:
                hourly = await self._fetch_hourly(lat, lng, fetch_start, fetch_end)
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                api_failed = True
                warnings.append(WARN_API_ERROR)
                logger.warning("Open-Meteo lỗi (%s): %s", destination_slug, exc)

        days = aggregate_hourly(hourly, start_date, end_date)
        if any(d.status == "UNAVAILABLE" for d in days):
            warnings.append(WARN_UNAVAILABLE)

        forecast = WeatherForecast(
            destination_slug=destination_slug,
            lat=lat,
            lng=lng,
            start_date=start_date,
            end_date=end_date,
            timezone=self._timezone,
            generated_at=datetime.now(ZoneInfo(self._timezone)),
            days=days,
            warnings=warnings,
        )
        if not api_failed:  # không cache kết quả lỗi để lần sau thử lại
            await self._cache_set(key, forecast)
        return forecast

    # ----------------------------------------------------------------- internals
    async def _fetch_hourly(
        self, lat: float, lng: float, start_date: date, end_date: date
    ) -> Mapping[str, Sequence[Any]]:
        params: dict[str, str | float] = {
            "latitude": round(lat, 4),
            "longitude": round(lng, 4),
            "hourly": ",".join(HOURLY_VARIABLES),
            "timezone": self._timezone,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        }
        resp = await self._http.get(self._base_url, params=params, timeout=self._timeout_s)
        resp.raise_for_status()
        payload = resp.json()
        hourly = payload["hourly"]
        n = len(hourly["time"])
        for var in HOURLY_VARIABLES:
            if len(hourly.get(var) or []) != n:
                raise ValueError(f"Open-Meteo trả thiếu/lệch biến {var}")
        return hourly  # type: ignore[no-any-return]

    async def _cache_get(self, key: str) -> WeatherForecast | None:
        if self._cache is None:
            return None
        try:
            raw = await self._cache.get(key)
        except Exception as exc:  # noqa: BLE001 - fail-open
            logger.warning("Redis GET lỗi (%s): %s", key, exc)
            return None
        if not raw:
            return None
        try:
            return WeatherForecast.model_validate_json(raw).model_copy(update={"from_cache": True})
        except ValueError:
            logger.warning("Cache thời tiết hỏng, bỏ qua: %s", key)
            return None

    async def _cache_set(self, key: str, forecast: WeatherForecast) -> None:
        if self._cache is None:
            return
        try:
            await self._cache.set(key, forecast.model_dump_json(), ex=self._cache_ttl_s)
        except Exception as exc:  # noqa: BLE001 - fail-open
            logger.warning("Redis SET lỗi (%s): %s", key, exc)
