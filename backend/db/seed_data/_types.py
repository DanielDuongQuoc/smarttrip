"""Kiểu dữ liệu & hằng số dùng chung cho seed data.

Định dạng giờ mở cửa (`hours`):
  * Chuỗi áp dụng cho cả 7 ngày:          "07:00-17:00"
  * Nhiều khung giờ trong ngày:            "07:30-11:30,13:30-17:00"
  * Mở 24h:                                OPEN_24H  ("00:00-23:59")
  * Qua đêm (close < open):                "18:00-02:00"
  * Dict ghi đè theo ngày (key "*" = mặc định):
        {"*": "08:00-17:00", MON: CLOSED, SAT: "08:00-21:00"}

day_of_week: 0 = Chủ Nhật, 1 = Thứ Hai, …, 6 = Thứ Bảy (khớp EXTRACT(DOW) của PostgreSQL).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Union

SUN, MON, TUE, WED, THU, FRI, SAT = range(7)
CLOSED = "CLOSED"
OPEN_24H = "00:00-23:59"

# Nhóm du khách (khớp ENUM travel_group_type)
SOLO, COUPLE, FAMILY, FRIENDS = "SOLO", "COUPLE", "FAMILY", "FRIENDS"
ALL_GROUPS: tuple[str, ...] = (SOLO, COUPLE, FAMILY, FRIENDS)

# Buổi trong ngày
MORNING, NOON, AFTERNOON, EVENING, NIGHT = "MORNING", "NOON", "AFTERNOON", "EVENING", "NIGHT"

# Category / weather tag
ATTRACTION, RESTAURANT, CAFE, NIGHTLIFE = "ATTRACTION", "RESTAURANT", "CAFE", "NIGHTLIFE"
INDOOR, OUTDOOR, COVERED = "INDOOR", "OUTDOOR", "COVERED"

HoursSpec = Union[str, Mapping[Union[int, str], str]]


@dataclass(frozen=True, slots=True)
class PlaceSeed:
    key: str                      # khóa ổn định -> sinh UUID v5 (không đổi khi sửa tên)
    name: str
    category: str
    weather_tag: str
    lat: float
    lng: float
    address: str
    cost: int                     # avg_cost_per_person_vnd
    duration: int                 # avg_duration_mins
    suitable_for: tuple[str, ...]
    sessions: tuple[str, ...]     # best_sessions
    rating: float
    description: str
    hours: HoursSpec


@dataclass(frozen=True, slots=True)
class DestinationSeed:
    slug: str
    name: str
    center_lat: float
    center_lng: float
    default_daily_transit_vnd: int
    places: tuple[PlaceSeed, ...]
