"""Schema địa điểm & khung buổi dùng cho lọc/tối ưu (Pydantic v2, bất biến)."""

from __future__ import annotations

from datetime import date, time

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.core.constants import (
    SESSION_WINDOWS,
    CostTier,
    PlaceCategory,
    SessionName,
    WeatherTag,
)
from app.utils.time_utils import to_minutes


class OpeningHour(BaseModel):
    model_config = ConfigDict(frozen=True)

    day_of_week: int = Field(ge=0, le=6)  # 0 = Chủ Nhật
    open_time: time | None = None
    close_time: time | None = None
    is_closed: bool = False


class Place(BaseModel):
    """Địa điểm đã kiểm duyệt từ DB — nguồn sự thật duy nhất cho lịch trình."""

    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    category: PlaceCategory
    weather_tag: WeatherTag
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    avg_cost_per_person_vnd: int = Field(ge=0)
    cost_tier: CostTier
    avg_duration_mins: int = Field(ge=15, le=600)
    suitable_for: tuple[str, ...] = ()
    best_sessions: tuple[str, ...] = ()
    rating: float | None = None
    address: str | None = None
    short_description: str | None = None
    opening_hours: tuple[OpeningHour, ...] = ()

    @computed_field  # type: ignore[prop-decorator]
    @property
    def is_indoor(self) -> bool:
        """Khớp cột GENERATED trong DB: is_indoor = (weather_tag = 'INDOOR')."""
        return self.weather_tag == "INDOOR"

    @property
    def is_rain_safe(self) -> bool:
        return self.weather_tag in ("INDOOR", "COVERED")


class SessionWindow(BaseModel):
    """Một buổi cụ thể trong chuyến đi (ngày + buổi + cờ thời tiết)."""

    model_config = ConfigDict(frozen=True)

    trip_date: date
    session: SessionName
    start: time
    end: time
    prefer_indoor: bool = False

    @classmethod
    def of(
        cls, trip_date: date, session: SessionName, prefer_indoor: bool = False
    ) -> SessionWindow:
        start, end = SESSION_WINDOWS[session]
        return cls(
            trip_date=trip_date, session=session, start=start, end=end, prefer_indoor=prefer_indoor
        )

    @property
    def key(self) -> tuple[date, SessionName]:
        return (self.trip_date, self.session)

    @property
    def start_min(self) -> int:
        return to_minutes(self.start)

    @property
    def end_min(self) -> int:
        return to_minutes(self.end)
