"""Factory dựng dữ liệu test (không cần DB)."""

from __future__ import annotations

import math
from datetime import time
from itertools import count

from app.core.constants import EARTH_RADIUS_KM, ROUTE_FACTOR
from app.schemas.place import OpeningHour, Place
from app.utils.money import cost_tier_for

BASE_LAT, BASE_LNG = 11.9404, 108.4420  # trung tâm Đà Lạt
_KM_PER_DEG_LAT = 2 * math.pi * EARTH_RADIUS_KM / 360  # ≈ 111.195 km
ALL_GROUPS = ("SOLO", "COUPLE", "FAMILY", "FRIENDS")
_ids = count(1)


def lat_north(road_km: float) -> float:
    """Vĩ độ cách BASE `road_km` km ĐƯỜNG BỘ về phía bắc (đã chia hệ số 1.3)."""
    return BASE_LAT + (road_km / ROUTE_FACTOR) / _KM_PER_DEG_LAT


def _t(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


def hours(spec: str = "06:00-23:00", closed_days: tuple[int, ...] = ()) -> tuple[OpeningHour, ...]:
    """Giờ mở cửa 7 ngày giống nhau (spec có thể nhiều khung "07:30-11:30,13:30-16:30")."""
    rows: list[OpeningHour] = []
    for dow in range(7):
        if dow in closed_days:
            rows.append(OpeningHour(day_of_week=dow, is_closed=True))
            continue
        for part in spec.split(","):
            o, c = part.split("-")
            rows.append(OpeningHour(day_of_week=dow, open_time=_t(o), close_time=_t(c)))
    return tuple(rows)


def make_place(
    name: str,
    category: str = "ATTRACTION",
    *,
    km_north: float = 0.0,
    cost: int = 0,
    weather_tag: str = "OUTDOOR",
    opening: tuple[OpeningHour, ...] | None = None,
    suitable_for: tuple[str, ...] = ALL_GROUPS,
    best_sessions: tuple[str, ...] = ("MORNING", "AFTERNOON", "EVENING"),
    rating: float = 4.5,
    duration: int = 60,
) -> Place:
    return Place(
        id=f"p-{next(_ids):04d}",
        name=name,
        category=category,  # type: ignore[arg-type]
        weather_tag=weather_tag,  # type: ignore[arg-type]
        lat=lat_north(km_north),
        lng=BASE_LNG,
        avg_cost_per_person_vnd=cost,
        cost_tier=cost_tier_for(cost),
        avg_duration_mins=duration,
        suitable_for=suitable_for,
        best_sessions=best_sessions,
        rating=rating,
        opening_hours=opening if opening is not None else hours(),
    )
