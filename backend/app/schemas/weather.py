"""Schema thời tiết đã chuẩn hóa theo buổi."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field

from app.core.constants import SessionName

DayStatus = Literal["FORECAST", "UNAVAILABLE"]


class SessionWeather(BaseModel):
    session: SessionName
    start: dt.time
    end: dt.time
    hours_count: int = 0  # số mẫu giờ rơi vào buổi
    avg_temperature_c: float | None = None
    min_temperature_c: float | None = None
    max_temperature_c: float | None = None
    avg_precipitation_probability: float | None = None
    max_precipitation_probability: float | None = None
    worst_weather_code: int | None = None  # mã WMO lớn nhất (≈ xấu nhất) trong buổi
    prefer_indoor: bool = False


class DailyWeather(BaseModel):
    date: dt.date
    status: DayStatus
    sessions: list[SessionWeather]

    def session(self, name: SessionName) -> SessionWeather:
        return next(s for s in self.sessions if s.session == name)


class WeatherForecast(BaseModel):
    destination_slug: str
    lat: float
    lng: float
    start_date: dt.date
    end_date: dt.date
    timezone: str
    source: Literal["open-meteo"] = "open-meteo"
    generated_at: dt.datetime
    from_cache: bool = False
    days: list[DailyWeather]
    warnings: list[str] = Field(default_factory=list)
