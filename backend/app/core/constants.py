"""Hằng số nghiệp vụ dùng chung (bất biến theo PROJECT_SPEC)."""

from __future__ import annotations

from datetime import time
from typing import Final, Literal

TIMEZONE: Final = "Asia/Ho_Chi_Minh"

# --- Hình học -----------------------------------------------------------------
EARTH_RADIUS_KM: Final = 6371.0088
ROUTE_FACTOR: Final = 1.3  # Bất biến (PROJECT_SPEC Mục 2.2)

# --- Kiểu liệt kê (khớp ENUM trong schema.sql) ---------------------------------
PlaceCategory = Literal["ATTRACTION", "RESTAURANT", "CAFE", "NIGHTLIFE"]
WeatherTag = Literal["INDOOR", "OUTDOOR", "COVERED"]
CostTier = Literal["FREE", "BUDGET", "MODERATE", "LUXURY"]
TravelGroupType = Literal["SOLO", "COUPLE", "FAMILY", "FRIENDS"]
SessionName = Literal["MORNING", "AFTERNOON", "EVENING"]

TRAVEL_GROUP_TYPES: Final[frozenset[str]] = frozenset({"SOLO", "COUPLE", "FAMILY", "FRIENDS"})
SUITABLE_FOR_ALL: Final = "ALL"

# --- Buổi trong ngày -------------------------------------------------------------
SESSION_ORDER: Final[tuple[SessionName, ...]] = ("MORNING", "AFTERNOON", "EVENING")
SESSION_WINDOWS: Final[dict[SessionName, tuple[time, time]]] = {
    "MORNING": (time(7, 0), time(11, 30)),
    "AFTERNOON": (time(13, 0), time(17, 30)),
    "EVENING": (time(18, 0), time(22, 30)),
}
# best_sessions trong DB có 5 giá trị; ánh xạ về 3 buổi lập lịch
SESSION_AFFINITY: Final[dict[SessionName, frozenset[str]]] = {
    "MORNING": frozenset({"MORNING"}),
    "AFTERNOON": frozenset({"NOON", "AFTERNOON"}),
    "EVENING": frozenset({"EVENING", "NIGHT"}),
}

# --- Thời tiết -------------------------------------------------------------------
RAIN_PROBABILITY_THRESHOLD: Final = 60.0  # % trung bình của buổi -> prefer_indoor
WEATHER_CACHE_TTL_S: Final = 6 * 3600
FORECAST_HORIZON_DAYS: Final = 16  # Open-Meteo: hôm nay + 15 ngày

# --- Lọc địa điểm ------------------------------------------------------------------
# Địa điểm phải mở cửa ít nhất min(avg_duration_mins, 60) phút trong buổi
MIN_SESSION_OVERLAP_MINS: Final = 60

# --- Gom cụm -------------------------------------------------------------------------
CLUSTER_RADIUS_KM: Final = 3.5
CLUSTER_EXPANDED_RADIUS_KM: Final = 6.0
CLUSTER_MIN_SATELLITES: Final = 3

# --- Hạ bậc ngân sách ------------------------------------------------------------------
REBALANCE_FOOD_SWAP_RADIUS_KM: Final = 1.5
REBALANCE_TAXI_TO_MOTORBIKE_MAX_KM: Final = 3.5
REBALANCE_ATTRACTION_SWAP_RADIUS_KM: Final = CLUSTER_RADIUS_KM
