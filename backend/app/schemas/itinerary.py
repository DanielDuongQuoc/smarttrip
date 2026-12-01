"""Hợp đồng REST API cho lịch trình (Pydantic v2).

Mọi con số tiền/khoảng cách trong response đều do backend tính (hậu kiểm), KHÔNG lấy từ AI.
"""

from __future__ import annotations

import datetime as dt
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.constants import (
    TIMEZONE,
    CostTier,
    PlaceCategory,
    SessionName,
    TravelGroupType,
    WeatherTag,
)
from app.schemas.weather import DailyWeather

Pace = Literal["relaxed", "balanced", "packed"]
TransitModeName = Literal["WALK", "MOTORBIKE", "TAXI"]
BudgetStatus = Literal["WITHIN", "TIGHT", "OVER"]
GeneratedBy = Literal["AI", "FALLBACK"]
RecalcMode = Literal["ai", "fast"]

MAX_TRIP_DAYS = 7
MAX_TRAVELERS = 20
MIN_BUDGET_VND = 100_000
MAX_BUDGET_VND = 1_000_000_000
SHARE_CODE_PATTERN = r"^dl-[a-z0-9]{5,9}$"


def _today_vn() -> dt.date:
    return dt.datetime.now(ZoneInfo(TIMEZONE)).date()


def _check_group(group: str, n: int) -> None:
    if group == "SOLO" and n != 1:
        raise ValueError("travel_group_type SOLO yêu cầu num_travelers = 1")
    if group == "COUPLE" and n != 2:
        raise ValueError("travel_group_type COUPLE yêu cầu num_travelers = 2")
    if group in ("FAMILY", "FRIENDS") and n < 2:
        raise ValueError(f"travel_group_type {group} yêu cầu num_travelers ≥ 2")


# =============================================================================
# REQUEST
# =============================================================================
class ItineraryGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    destination_slug: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", examples=["da-lat"])
    start_date: dt.date
    end_date: dt.date
    num_travelers: int = Field(ge=1, le=MAX_TRAVELERS)
    travel_group_type: TravelGroupType
    budget_target_vnd: int = Field(
        ge=MIN_BUDGET_VND, le=MAX_BUDGET_VND, description="Ngân sách cả nhóm (VND)"
    )
    accommodation_per_room_night_vnd: int = Field(
        default=0,
        ge=0,
        le=50_000_000,
        description="Giá phòng/đêm (phòng 2 người). 0 = không tính lưu trú",
    )
    pace: Pace = "balanced"

    @model_validator(mode="after")
    def _validate(self) -> ItineraryGenerateRequest:
        if self.end_date < self.start_date:
            raise ValueError("end_date phải ≥ start_date")
        if (self.end_date - self.start_date).days + 1 > MAX_TRIP_DAYS:
            raise ValueError(f"Chuyến đi tối đa {MAX_TRIP_DAYS} ngày")
        today = _today_vn()
        if self.start_date < today:
            raise ValueError("start_date không được ở quá khứ")
        if self.start_date > today + dt.timedelta(days=365):
            raise ValueError("start_date tối đa 365 ngày tới")
        _check_group(self.travel_group_type, self.num_travelers)
        return self


class SlotReplacement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slot_id: str
    place_id: str  # UUID địa điểm thay thế (lấy từ /api/places/alternatives)


class RecalculateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budget_target_vnd: int | None = Field(default=None, ge=MIN_BUDGET_VND, le=MAX_BUDGET_VND)
    # Nếu gửi: ghi đè toàn bộ cờ khóa (slot không có trong list -> mở khóa).
    # Nếu None: giữ cờ hiện tại.
    locked_slot_ids: list[str] | None = None
    # Đổi nhanh 1 điểm lẻ: slot được thay địa điểm và TỰ ĐỘNG khóa
    replacements: list[SlotReplacement] = Field(default_factory=list, max_length=21)
    # "ai": gọi Gemini xếp lại phần chưa khóa (tính vào quota 10/giờ)
    # "fast": thuật toán deterministic, không gọi AI (dùng cho thanh trượt ngân sách)
    mode: RecalcMode = "ai"
    # True: giữ nguyên MỌI ô hiện có (kể cả chưa khóa), chỉ áp `replacements` rồi tính lại
    # giờ giấc / di chuyển / chi phí. Luôn chạy deterministic (không gọi AI).
    keep_unlocked: bool = False


# =============================================================================
# RESPONSE
# =============================================================================
class TransitFromPrev(BaseModel):
    mode: TransitModeName
    distance_km: float
    duration_mins: int
    vehicles: int
    cost_vnd: int  # cho cả nhóm


class ActivityOut(BaseModel):
    slot_id: str
    order: int  # thứ tự trong ngày, bắt đầu từ 1
    session: SessionName
    start_time: str  # "HH:MM"
    end_time: str
    duration_mins: int
    place_id: str
    name: str
    category: PlaceCategory
    weather_tag: WeatherTag
    is_indoor: bool
    lat: float
    lng: float
    address: str | None = None
    rating: float | None = None
    cost_tier: CostTier
    cost_per_person_vnd: int
    cost_total_vnd: int
    reason_to_visit: str
    is_locked: bool = False
    maps_url: str
    transit_from_prev: TransitFromPrev | None = None


class DayOut(BaseModel):
    day_index: int
    date: dt.date
    weekday: str
    theme: str = ""
    weather_forecast: DailyWeather
    activities: list[ActivityOut]
    activities_total_vnd: int
    transit_total_vnd: int
    day_total_vnd: int


class DestinationRef(BaseModel):
    slug: str
    name: str


class CostBreakdownOut(BaseModel):
    activities_vnd: int  # = food_vnd + tickets_vnd
    food_vnd: int = 0  # RESTAURANT + CAFE
    tickets_vnd: int = 0  # ATTRACTION + NIGHTLIFE
    transit_vnd: int
    accommodation_vnd: int
    total_vnd: int


class TripSummary(BaseModel):
    destination: DestinationRef
    start_date: dt.date
    end_date: dt.date
    num_days: int
    num_travelers: int
    travel_group_type: TravelGroupType
    pace: Pace
    accommodation_per_room_night_vnd: int
    budget_target_vnd: int
    estimated_total_vnd: int
    per_person_vnd: int
    remaining_vnd: int  # âm nếu vượt ngân sách
    budget_status: BudgetStatus
    cost_breakdown: CostBreakdownOut
    generated_by: GeneratedBy
    model_name: str | None = None
    prompt_version: str
    pricing_version: str
    general_tips: list[str] = Field(default_factory=list)


class PlanWarning(BaseModel):
    code: str
    message: str
    date: dt.date | None = None
    slot_id: str | None = None


class BudgetAdjustment(BaseModel):
    level: int
    action: str
    date: dt.date
    session: SessionName
    before: str
    after: str
    saving_vnd: int


class ItineraryResponse(BaseModel):
    share_code: str
    share_url: str
    owner_token: str | None = Field(
        default=None,
        description="Chỉ trả về khi tạo mới/fork. Lưu ở client để recalculate tại chỗ.",
    )
    forked_from: str | None = None
    trip_summary: TripSummary
    days: list[DayOut]
    budget_adjustments: list[BudgetAdjustment] = Field(default_factory=list)
    warnings: list[PlanWarning] = Field(default_factory=list)
    created_at: dt.datetime
    updated_at: dt.datetime | None = None


class DestinationOut(BaseModel):
    slug: str
    name: str
    center_lat: float
    center_lng: float
    default_daily_transit_vnd: int
    place_count: int


class AlternativeOut(BaseModel):
    place_id: str
    name: str
    category: PlaceCategory
    weather_tag: WeatherTag
    is_indoor: bool
    lat: float
    lng: float
    address: str | None = None
    rating: float | None = None
    cost_tier: CostTier
    cost_per_person_vnd: int
    cost_delta_total_vnd: int  # so với địa điểm hiện tại, cho cả nhóm (âm = rẻ hơn)
    distance_km: float  # đường bộ từ địa điểm hiện tại
    avg_duration_mins: int
    short_description: str | None = None
    maps_url: str


class AlternativesResponse(BaseModel):
    share_code: str
    slot_id: str
    date: dt.date
    session: SessionName
    current_place_id: str
    radius_km: float
    alternatives: list[AlternativeOut]


def maps_url(lat: float, lng: float) -> str:
    return f"https://www.google.com/maps/search/?api=1&query={lat:.6f},{lng:.6f}"


VI_WEEKDAYS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật")


def weekday_vi(d: dt.date) -> str:
    return VI_WEEKDAYS[d.weekday()]
