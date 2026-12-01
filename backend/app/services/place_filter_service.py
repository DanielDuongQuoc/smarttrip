"""Place filter service — lọc cứng địa điểm khả dụng theo từng (ngày, buổi).

Quy tắc (PROJECT_SPEC Mục 7):
  1. Loại địa điểm `is_closed = TRUE` vào thứ đó.
  2. Giờ mở cửa phải phủ ít nhất min(avg_duration_mins, 60) phút LIÊN TỤC trong buổi
     (xử lý khung qua đêm close_time < open_time, kể cả phần đuôi của ngày hôm trước).
  3. Buổi `prefer_indoor` -> chỉ `is_indoor = TRUE` hoặc `weather_tag = 'COVERED'`;
     sắp xếp ưu tiên điểm trong nhà hoàn toàn lên trước.
  4. `suitable_for` chứa `travel_group_type` hoặc `'ALL'`.

Nguồn sự thật là SQL (`PlaceRepository.fetch_available`). `filter_places_in_memory` là bản
sao thuần Python dùng cho hậu kiểm & unit test; test tích hợp đảm bảo 2 bản cho kết quả giống nhau.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import (
    MIN_SESSION_OVERLAP_MINS,
    SESSION_ORDER,
    SUITABLE_FOR_ALL,
    TRAVEL_GROUP_TYPES,
    SessionName,
)
from app.repositories.place_repo import PlaceRepository, row_to_place
from app.schemas.place import Place, SessionWindow
from app.schemas.weather import WeatherForecast
from app.utils.time_utils import session_overlap_minutes

WindowKey = tuple[date, SessionName]


class PlaceFilterError(ValueError):
    pass


def build_session_windows(forecast: WeatherForecast) -> list[SessionWindow]:
    """Mỗi ngày × 3 buổi, mang cờ prefer_indoor từ dự báo."""
    windows: list[SessionWindow] = []
    for day in forecast.days:
        flags = {s.session: s.prefer_indoor for s in day.sessions}
        for session in SESSION_ORDER:
            windows.append(SessionWindow.of(day.date, session, flags.get(session, False)))
    return windows


def _validate_group(travel_group_type: str) -> None:
    if travel_group_type not in TRAVEL_GROUP_TYPES:
        raise PlaceFilterError(f"travel_group_type không hợp lệ: {travel_group_type!r}")


def matches_group(place: Place, travel_group_type: str) -> bool:
    return travel_group_type in place.suitable_for or SUITABLE_FOR_ALL in place.suitable_for


def is_place_available(
    place: Place,
    window: SessionWindow,
    travel_group_type: str,
    min_overlap_mins: int = MIN_SESSION_OVERLAP_MINS,
) -> bool:
    if not matches_group(place, travel_group_type):
        return False
    if window.prefer_indoor and not place.is_rain_safe:
        return False
    overlap = session_overlap_minutes(
        place.opening_hours, window.trip_date, window.start_min, window.end_min
    )
    return overlap is not None and overlap >= min(place.avg_duration_mins, min_overlap_mins)


def _sort_key(place: Place, window: SessionWindow) -> tuple[int, float, str]:
    indoor_first = 1 if (window.prefer_indoor and place.is_indoor) else 0
    return (-indoor_first, -(place.rating if place.rating is not None else -1.0), place.name)


def filter_places_in_memory(
    places: Iterable[Place],
    windows: Sequence[SessionWindow],
    travel_group_type: str,
    *,
    min_overlap_mins: int = MIN_SESSION_OVERLAP_MINS,
) -> dict[WindowKey, list[Place]]:
    """Bản thuần Python của câu SQL lọc cứng (yêu cầu Place có opening_hours)."""
    _validate_group(travel_group_type)
    places = list(places)
    result: dict[WindowKey, list[Place]] = {}
    for w in windows:
        ok = [p for p in places if is_place_available(p, w, travel_group_type, min_overlap_mins)]
        result[w.key] = sorted(ok, key=lambda p: _sort_key(p, w))
    return result


class PlaceFilterService:
    def __init__(
        self, session: AsyncSession, *, min_overlap_mins: int = MIN_SESSION_OVERLAP_MINS
    ) -> None:
        self._repo = PlaceRepository(session)
        self._min_overlap = min_overlap_mins

    async def find_available(
        self,
        destination_slug: str,
        windows: Sequence[SessionWindow],
        travel_group_type: str,
    ) -> dict[WindowKey, list[Place]]:
        """{(ngày, buổi): [Place…]} theo thứ tự ưu tiên; buổi không có điểm -> list rỗng."""
        _validate_group(travel_group_type)
        keys = [w.key for w in windows]
        if len(set(keys)) != len(keys):
            raise PlaceFilterError("windows bị trùng (ngày, buổi)")

        rows = await self._repo.fetch_available(
            destination_slug, windows, travel_group_type, self._min_overlap
        )
        result: dict[WindowKey, list[Place]] = {k: [] for k in keys}
        for r in rows:
            result[(r["trip_date"], r["session"])].append(row_to_place(r))
        return result

    async def find_available_for_forecast(
        self, forecast: WeatherForecast, travel_group_type: str
    ) -> dict[WindowKey, list[Place]]:
        return await self.find_available(
            forecast.destination_slug, build_session_windows(forecast), travel_group_type
        )
