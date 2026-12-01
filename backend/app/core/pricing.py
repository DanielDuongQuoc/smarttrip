"""Bảng giá & quy tắc di chuyển (VND, giá tham chiếu, cấu hình được).

Quy tắc chọn phương tiện (PROJECT_SPEC Mục 10.4):
  * distance ≤ 0.8 km                          -> WALK
  * distance ≤ 3.0 km và nhóm ≤ 2 người         -> MOTORBIKE (xe ôm công nghệ, mỗi người 1 xe)
  * còn lại                                     -> TAXI (xe 4/7 chỗ, ghép đội xe)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

PRICING_VERSION: Final = "2026.12-v2"

WALK_MAX_KM: Final = 0.8
MOTORBIKE_MAX_KM: Final = 3.0
MOTORBIKE_MAX_TRAVELERS: Final = 2


@dataclass(frozen=True, slots=True)
class Fare:
    name: str
    seats: int
    base_fare_vnd: int  # đã gồm `base_km` đầu tiên
    base_km: float
    per_km_vnd: int

    def price(self, distance_km: float) -> float:
        return self.base_fare_vnd + max(0.0, distance_km - self.base_km) * self.per_km_vnd


MOTORBIKE_FARE: Final = Fare(
    "MOTORBIKE", seats=1, base_fare_vnd=13_000, base_km=2.0, per_km_vnd=4_800
)
TAXI_4_FARE: Final = Fare("TAXI_4", seats=4, base_fare_vnd=29_000, base_km=2.0, per_km_vnd=10_500)
TAXI_7_FARE: Final = Fare("TAXI_7", seats=7, base_fare_vnd=34_000, base_km=2.0, per_km_vnd=13_000)

SPEED_KMH: Final[dict[str, float]] = {"WALK": 4.5, "MOTORBIKE": 25.0, "TAXI": 20.0}
PICKUP_BUFFER_MIN: Final[dict[str, int]] = {"WALK": 0, "MOTORBIKE": 5, "TAXI": 7}


def taxi_fleet(num_travelers: int) -> tuple[Fare, ...]:
    """Đội xe taxi tối thiểu: 7 chỗ khi còn > 4 người, xe cuối ≤ 4 người dùng 4 chỗ.

    1–4 người: 1×4 chỗ · 5–7: 1×7 chỗ · 8–11: 7+4 · 12–14: 7+7 · …
    """
    if num_travelers < 1:
        raise ValueError("num_travelers phải ≥ 1")
    fleet: list[Fare] = []
    remaining = num_travelers
    while remaining > 4:
        fleet.append(TAXI_7_FARE)
        remaining -= TAXI_7_FARE.seats
    if remaining > 0:
        fleet.append(TAXI_4_FARE)
    return tuple(fleet)
