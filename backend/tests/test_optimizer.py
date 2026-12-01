"""Bộ kiểm thử Giai đoạn 2 — weather, lọc địa điểm, optimizer (không cần DB/Internet).

Chạy:  cd backend && uv run pytest -v
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any

import httpx
import pytest

from app.core import pricing
from app.schemas.place import SessionWindow
from app.schemas.weather import WeatherForecast
from app.services.optimizer_service import (
    Activity,
    DayPlan,
    TransitMode,
    TripPlan,
    build_session_clusters,
    compute_day_legs,
    compute_plan_cost,
    draft_plan_from_clusters,
    estimate_transit,
    rebalance_budget,
    road_distance_km,
)
from app.services.place_filter_service import (
    PlaceFilterError,
    build_session_windows,
    filter_places_in_memory,
)
from app.services.weather_service import WeatherService, aggregate_hourly
from app.utils.geo import haversine_km
from tests.factories import BASE_LAT, BASE_LNG, hours, lat_north, make_place

MONDAY = date(2026, 12, 7)
TUESDAY = date(2026, 12, 8)
TODAY = date(2026, 12, 1)  # Thứ Ba


# =============================================================================
# Helpers
# =============================================================================
def hourly_payload(
    day: date, probs_by_hour: dict[int, float], default_prob: float = 10.0
) -> dict[str, Any]:
    """Block `hourly` giả lập Open-Meteo cho 1 ngày (24 mẫu)."""
    return {
        "time": [f"{day.isoformat()}T{h:02d}:00" for h in range(24)],
        "temperature_2m": [20.0 + h * 0.2 for h in range(24)],
        "precipitation_probability": [probs_by_hour.get(h, default_prob) for h in range(24)],
        "weather_code": [61 if probs_by_hour.get(h, default_prob) >= 60 else 2 for h in range(24)],
    }


class FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.ttl: dict[str, int | None] = {}

    async def get(self, name: str) -> str | None:
        return self.store.get(name)

    async def set(self, name: str, value: str, ex: int | None = None) -> bool:
        self.store[name] = value
        self.ttl[name] = ex
        return True


RAINY_AFTERNOON = {13: 70, 14: 80, 15: 65, 16: 90, 17: 60, 12: 100}  # 12:00 nằm NGOÀI mọi buổi


# =============================================================================
# 1. TRỜI MƯA BUỔI CHIỀU
# =============================================================================
class TestRainyAfternoon:
    def test_only_afternoon_flagged_prefer_indoor(self) -> None:
        days = aggregate_hourly(hourly_payload(TUESDAY, RAINY_AFTERNOON), TUESDAY, TUESDAY)
        day = days[0]
        assert day.status == "FORECAST"
        assert day.session("MORNING").prefer_indoor is False
        assert day.session("EVENING").prefer_indoor is False
        afternoon = day.session("AFTERNOON")
        assert afternoon.prefer_indoor is True
        # Chỉ lấy 13:00..17:00 (5 mẫu); 12:00 = 100% không bị tính
        assert afternoon.hours_count == 5
        assert afternoon.avg_precipitation_probability == pytest.approx(73.0)
        assert afternoon.worst_weather_code == 61

    @pytest.mark.parametrize(("prob", "expected"), [(60.0, True), (59.9, False), (85.0, True)])
    def test_threshold_is_average_gte_60(self, prob: float, expected: bool) -> None:
        payload = hourly_payload(TUESDAY, {h: prob for h in range(13, 18)})
        afternoon = aggregate_hourly(payload, TUESDAY, TUESDAY)[0].session("AFTERNOON")
        assert afternoon.prefer_indoor is expected

    def test_session_windows_boundaries(self) -> None:
        """MORNING 07:00–11:30 gồm 07..11h; 06h và 12h không thuộc buổi nào."""
        payload = hourly_payload(TUESDAY, {6: 100, 7: 60, 8: 60, 9: 60, 10: 60, 11: 60, 12: 100})
        morning = aggregate_hourly(payload, TUESDAY, TUESDAY)[0].session("MORNING")
        assert morning.hours_count == 5
        assert morning.avg_precipitation_probability == pytest.approx(60.0)

    def test_outdoor_places_removed_and_indoor_first_in_rainy_afternoon(self) -> None:
        days = aggregate_hourly(hourly_payload(TUESDAY, RAINY_AFTERNOON), TUESDAY, TUESDAY)
        forecast = WeatherForecast(
            destination_slug="da-lat",
            lat=BASE_LAT,
            lng=BASE_LNG,
            start_date=TUESDAY,
            end_date=TUESDAY,
            timezone="Asia/Ho_Chi_Minh",
            generated_at=datetime(2026, 12, 1),
            days=days,
        )
        windows = build_session_windows(forecast)
        assert [(w.session, w.prefer_indoor) for w in windows] == [
            ("MORNING", False),
            ("AFTERNOON", True),
            ("EVENING", False),
        ]

        lake = make_place("Hồ ngoài trời", weather_tag="OUTDOOR", rating=4.9)
        market = make_place("Chợ có mái", weather_tag="COVERED", rating=4.8)
        museum = make_place("Bảo tàng", weather_tag="INDOOR", rating=4.0)
        result = filter_places_in_memory([lake, market, museum], windows, "COUPLE")

        afternoon = [p.name for p in result[(TUESDAY, "AFTERNOON")]]
        assert afternoon == ["Bảo tàng", "Chợ có mái"]  # trong nhà lên trước, bỏ ngoài trời
        morning = {p.name for p in result[(TUESDAY, "MORNING")]}
        assert morning == {"Hồ ngoài trời", "Chợ có mái", "Bảo tàng"}

        # Cụm buổi chiều mưa phải neo vào điểm trong nhà
        clusters = {c.session: c for c in build_session_clusters(result)}
        assert clusters["AFTERNOON"].anchor is not None
        assert clusters["AFTERNOON"].anchor.weather_tag in ("INDOOR", "COVERED")

    async def test_weather_service_caches_6h_with_spec_key(self) -> None:
        calls: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(request)
            day1 = hourly_payload(TUESDAY, RAINY_AFTERNOON)
            day2 = hourly_payload(TUESDAY + timedelta(days=1), {})
            merged = {k: day1[k] + day2[k] for k in day1}
            return httpx.Response(200, json={"hourly": merged})

        cache = FakeRedis()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            svc = WeatherService(http, cache, today_provider=lambda: TODAY)
            kwargs = dict(
                destination_slug="da-lat",
                lat=BASE_LAT,
                lng=BASE_LNG,
                start_date=TUESDAY,
                end_date=TUESDAY + timedelta(days=1),
            )
            first = await svc.get_forecast(**kwargs)  # type: ignore[arg-type]
            second = await svc.get_forecast(**kwargs)  # type: ignore[arg-type]

        assert len(calls) == 1, "lần gọi thứ 2 phải lấy từ cache"
        q = calls[0].url.params
        assert q["hourly"] == "temperature_2m,precipitation_probability,weather_code"
        assert q["start_date"] == "2026-12-08" and q["end_date"] == "2026-12-09"
        key = "weather:da-lat:2026-12-08:2026-12-09"
        assert key in cache.store and cache.ttl[key] == 6 * 3600
        assert first.from_cache is False and second.from_cache is True
        assert second.days[0].session("AFTERNOON").prefer_indoor is True
        assert json.loads(cache.store[key])["destination_slug"] == "da-lat"

    async def test_beyond_forecast_horizon_is_unavailable_without_api_call(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
            raise AssertionError("Không được gọi API cho ngày ngoài tầm dự báo")

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            svc = WeatherService(http, FakeRedis(), today_provider=lambda: TODAY)
            fc = await svc.get_forecast(
                destination_slug="da-lat",
                lat=BASE_LAT,
                lng=BASE_LNG,
                start_date=date(2026, 12, 30),
                end_date=date(2026, 12, 31),
            )
        assert all(d.status == "UNAVAILABLE" for d in fc.days)
        assert not any(s.prefer_indoor for d in fc.days for s in d.sessions)
        assert "WEATHER_UNAVAILABLE" in fc.warnings

    async def test_api_error_does_not_block_and_is_not_cached(self) -> None:
        cache = FakeRedis()
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda r: httpx.Response(503))
        ) as http:
            svc = WeatherService(http, cache, today_provider=lambda: TODAY)
            fc = await svc.get_forecast(
                destination_slug="da-lat",
                lat=BASE_LAT,
                lng=BASE_LNG,
                start_date=TUESDAY,
                end_date=TUESDAY,
            )
        assert fc.days[0].status == "UNAVAILABLE"
        assert "WEATHER_API_ERROR" in fc.warnings
        assert cache.store == {}


# =============================================================================
# 2. QUÁN ĐÓNG CỬA THỨ HAI & GIỜ MỞ CỬA
# =============================================================================
class TestOpeningHours:
    def test_closed_on_monday_excluded_but_available_on_tuesday(self) -> None:
        assert MONDAY.weekday() == 0 and TUESDAY.weekday() == 1
        museum = make_place(
            "Bảo tàng Lâm Đồng",
            weather_tag="INDOOR",
            duration=75,
            opening=hours("07:30-11:30,13:30-16:30", closed_days=(1,)),
        )
        windows = [
            SessionWindow.of(d, s) for d in (MONDAY, TUESDAY) for s in ("MORNING", "AFTERNOON")
        ]
        result = filter_places_in_memory([museum], windows, "FAMILY")
        assert result[(MONDAY, "MORNING")] == [] and result[(MONDAY, "AFTERNOON")] == []
        assert result[(TUESDAY, "MORNING")] == [museum]
        assert result[(TUESDAY, "AFTERNOON")] == [museum]  # khung 13:30–16:30 = 180′ ≥ 60′

    def test_overnight_bar_close_before_open_matches_evening(self) -> None:
        bar = make_place("Bar 17h–2h", "NIGHTLIFE", opening=hours("17:00-02:00"), duration=120)
        windows = [SessionWindow.of(TUESDAY, s) for s in ("MORNING", "AFTERNOON", "EVENING")]
        result = filter_places_in_memory([bar], windows, "FRIENDS")
        assert result[(TUESDAY, "EVENING")] == [bar]
        assert result[(TUESDAY, "MORNING")] == []
        # Chiều 13:00–17:30 chỉ giao 30′ < 60′ -> loại
        assert result[(TUESDAY, "AFTERNOON")] == []

    def test_late_night_venue_not_in_evening(self) -> None:
        club = make_place("Club 23h–4h", "NIGHTLIFE", opening=hours("23:00-04:00"))
        result = filter_places_in_memory([club], [SessionWindow.of(TUESDAY, "EVENING")], "FRIENDS")
        assert result[(TUESDAY, "EVENING")] == []

    def test_previous_day_overnight_tail_counts_for_morning(self) -> None:
        """Khung 22:00–09:00 của Chủ Nhật phủ 07:00–09:00 sáng Thứ Hai."""
        shop = make_place("Tiệm 22h–9h", "CAFE", opening=hours("22:00-09:00"))
        result = filter_places_in_memory([shop], [SessionWindow.of(MONDAY, "MORNING")], "SOLO")
        assert result[(MONDAY, "MORNING")] == [shop]

    def test_closed_today_beats_previous_day_tail(self) -> None:
        shop = make_place("Tiệm nghỉ T2", "CAFE", opening=hours("22:00-09:00", closed_days=(1,)))
        result = filter_places_in_memory([shop], [SessionWindow.of(MONDAY, "MORNING")], "SOLO")
        assert result[(MONDAY, "MORNING")] == []

    def test_suitable_for_group_or_all(self) -> None:
        couple_only = make_place("Chỉ cặp đôi", suitable_for=("COUPLE",))
        everyone = make_place("Mọi nhóm", suitable_for=("ALL",))
        result = filter_places_in_memory(
            [couple_only, everyone], [SessionWindow.of(TUESDAY, "MORNING")], "FAMILY"
        )
        assert result[(TUESDAY, "MORNING")] == [everyone]

    def test_invalid_group_type_rejected(self) -> None:
        with pytest.raises(PlaceFilterError):
            filter_places_in_memory([], [SessionWindow.of(TUESDAY, "MORNING")], "ALIENS")


# =============================================================================
# 3. KHOẢNG CÁCH & DI CHUYỂN
# =============================================================================
class TestTransit:
    def test_road_distance_is_haversine_times_1_3(self) -> None:
        # Hồ Xuân Hương -> Ga Đà Lạt
        h = haversine_km(11.9408, 108.4450, 11.9417, 108.4552)
        assert road_distance_km(11.9408, 108.4450, 11.9417, 108.4552) == pytest.approx(
            round(h * 1.3, 2)
        )
        assert road_distance_km(BASE_LAT, BASE_LNG, lat_north(2.0), BASE_LNG) == pytest.approx(
            2.0, abs=0.01
        )

    @pytest.mark.parametrize(
        ("km", "n", "mode"),
        [
            (0.5, 2, TransitMode.WALK),
            (0.8, 6, TransitMode.WALK),
            (0.81, 1, TransitMode.MOTORBIKE),
            (3.0, 2, TransitMode.MOTORBIKE),
            (3.01, 2, TransitMode.TAXI),
            (1.5, 3, TransitMode.TAXI),
        ],
    )
    def test_mode_selection(self, km: float, n: int, mode: TransitMode) -> None:
        assert estimate_transit(km, n).mode is mode

    def test_group_costs(self) -> None:
        walk = estimate_transit(0.5, 4)
        assert (walk.cost_vnd, walk.duration_min, walk.vehicles) == (0, 7, 0)
        bike = estimate_transit(3.0, 2)  # 2 xe × (13.000 + 1 km × 4.800) = 35.600 -> 36.000
        assert (bike.cost_vnd, bike.vehicles, bike.duration_min) == (36_000, 2, 8 + 5)
        taxi5 = estimate_transit(4.0, 5)  # 1 xe 7 chỗ: 34.000 + 2 × 13.000
        assert (taxi5.cost_vnd, taxi5.vehicles) == (60_000, 1)
        taxi8 = estimate_transit(4.0, 8)  # 7 chỗ + 4 chỗ: 60.000 + 50.000
        assert (taxi8.cost_vnd, taxi8.vehicles) == (110_000, 2)
        assert [f.name for f in pricing.taxi_fleet(12)] == ["TAXI_7", "TAXI_7"]

    def test_forced_motorbike_rejected_for_three(self) -> None:
        with pytest.raises(ValueError):
            estimate_transit(2.0, 3, TransitMode.MOTORBIKE)


# =============================================================================
# 4. GOM CỤM BÁN KÍNH
# =============================================================================
class TestClustering:
    def _pool(self, food_km: list[float]) -> dict[tuple[date, str], list[Any]]:
        anchor = make_place("Điểm neo", km_north=0.0, rating=4.8)
        food = [
            make_place(f"Quán {km}km", "RESTAURANT", km_north=km, cost=50_000) for km in food_km
        ]
        return {(TUESDAY, "MORNING"): [anchor, *food]}

    def test_collects_food_within_3_5km_sorted_by_distance(self) -> None:
        [c] = build_session_clusters(self._pool([3.0, 1.0, 5.0, 2.0]))
        assert c.anchor is not None and c.anchor.name == "Điểm neo"
        assert c.radius_km == 3.5 and c.expanded is False
        assert [s.place.name for s in c.satellites] == ["Quán 1.0km", "Quán 2.0km", "Quán 3.0km"]
        assert all(s.distance_km <= 3.5 for s in c.satellites)

    def test_expands_to_6km_when_fewer_than_3(self) -> None:
        [c] = build_session_clusters(self._pool([2.0, 5.0, 5.8, 7.0]))
        assert c.expanded is True and c.radius_km == 6.0
        assert [s.place.name for s in c.satellites] == ["Quán 2.0km", "Quán 5.0km", "Quán 5.8km"]

    def test_anchor_not_reused_and_prefers_session_affinity(self) -> None:
        a_morning = make_place("Đồi sáng", best_sessions=("MORNING",), rating=4.6)
        a_star = make_place("Điểm 5 sao chiều", best_sessions=("AFTERNOON",), rating=4.9)
        pool = {
            (TUESDAY, "MORNING"): [a_morning, a_star],
            (TUESDAY, "AFTERNOON"): [a_morning, a_star],
        }
        clusters = {c.session: c for c in build_session_clusters(pool)}
        assert clusters["MORNING"].anchor == a_morning  # hợp buổi thắng rating
        assert clusters["AFTERNOON"].anchor == a_star  # và không lặp điểm neo

    def test_draft_plan_has_anchor_then_meal(self) -> None:
        clusters = build_session_clusters(self._pool([1.0, 2.0, 3.0]))
        plan = draft_plan_from_clusters(clusters, num_travelers=2)
        names = [a.place.name for a in plan.days[0].activities]
        assert names == ["Điểm neo", "Quán 1.0km"]


# =============================================================================
# 5. HẠ BẬC NGÂN SÁCH
# =============================================================================
@pytest.fixture
def budget_scenario() -> dict[str, Any]:
    """Cặp đôi, 1 ngày. Vị trí trên trục bắc–nam (km đường bộ):
         F(-0.3, free)  A(0.0, 300k)  R_bud(0.4, 60k)  R_lux(0.5, 450k)     C(3.8, cafe 200k)
         R_far(-1.8, 40k – rẻ hơn nhưng cách R_lux 2.3 km > 1.5 km)
    Chi phí gốc: 600k + 900k + 400k + taxi R_lux→C 3.3 km (43k) = 1.943.000
    """
    a_paid = make_place("Tham quan thu phí", km_north=0.0, cost=300_000)
    free = make_place("Tham quan miễn phí", km_north=-0.3, cost=0)
    r_lux = make_place("Nhà hàng sang", "RESTAURANT", km_north=0.5, cost=450_000)
    r_bud = make_place("Quán bình dân", "RESTAURANT", km_north=0.4, cost=60_000)
    r_far = make_place("Quán rẻ ở xa", "RESTAURANT", km_north=-1.8, cost=40_000)
    cafe = make_place("Cafe view đẹp", "CAFE", km_north=3.8, cost=200_000)
    pool = {
        (TUESDAY, "MORNING"): [a_paid, free, r_lux, r_bud, r_far],
        (TUESDAY, "AFTERNOON"): [cafe],
    }

    def plan(num_travelers: int = 2, lock: tuple[str, ...] = ()) -> TripPlan:
        acts = [
            Activity(a_paid, TUESDAY, "MORNING"),
            Activity(r_lux, TUESDAY, "MORNING"),
            Activity(cafe, TUESDAY, "AFTERNOON"),
        ]
        for a in acts:
            a.is_locked = a.place.name in lock
        return TripPlan(num_travelers=num_travelers, days=[DayPlan(TUESDAY, acts)])

    return {"plan": plan, "pool": pool}


def _names(plan: TripPlan) -> list[str]:
    return [a.place.name for a in plan.days[0].activities]


class TestRebalanceBudget:
    def test_baseline_cost(self, budget_scenario: dict[str, Any]) -> None:
        plan = budget_scenario["plan"]()
        legs = compute_day_legs(plan.days[0], 2)
        assert [leg.mode for leg in legs] == [TransitMode.WALK, TransitMode.TAXI]
        assert compute_plan_cost(plan).total_vnd == 1_943_000

    def test_within_budget_no_changes(self, budget_scenario: dict[str, Any]) -> None:
        res = rebalance_budget(budget_scenario["plan"](), 2_000_000, budget_scenario["pool"])
        assert res.steps == () and res.within_budget and res.total_after_vnd == 1_943_000

    def test_level1_swaps_expensive_restaurant_within_1_5km_and_stops(
        self, budget_scenario: dict[str, Any]
    ) -> None:
        res = rebalance_budget(budget_scenario["plan"](), 1_200_000, budget_scenario["pool"])
        assert [s.level for s in res.steps] == [1]
        step = res.steps[0]
        assert (step.before, step.after) == (
            "Nhà hàng sang",
            "Quán bình dân",
        )  # không chọn "Quán rẻ ở xa"
        assert res.total_after_vnd == 1_164_000 and res.within_budget
        # Dừng ngay khi đạt ngân sách: chặng taxi vẫn giữ nguyên
        assert compute_day_legs(res.plan.days[0], 2)[1].mode is TransitMode.TAXI

    def test_escalates_through_all_three_levels(self, budget_scenario: dict[str, Any]) -> None:
        res = rebalance_budget(budget_scenario["plan"](), 600_000, budget_scenario["pool"])
        assert [s.level for s in res.steps] == [1, 2, 3]
        assert [s.action for s in res.steps] == [
            "SWAP_FOOD_TO_BUDGET",
            "TAXI_TO_MOTORBIKE",
            "SWAP_ATTRACTION_TO_FREE",
        ]
        assert _names(res.plan) == ["Tham quan miễn phí", "Quán bình dân", "Cafe view đẹp"]
        assert compute_day_legs(res.plan.days[0], 2)[-1].mode is TransitMode.MOTORBIKE
        assert res.total_after_vnd == 560_000 and res.within_budget
        assert sum(s.saving_vnd for s in res.steps) == res.total_before_vnd - res.total_after_vnd

    def test_locked_activities_never_replaced(self, budget_scenario: dict[str, Any]) -> None:
        plan = budget_scenario["plan"](lock=("Nhà hàng sang", "Tham quan thu phí"))
        res = rebalance_budget(plan, 600_000, budget_scenario["pool"])
        assert _names(res.plan) == ["Tham quan thu phí", "Nhà hàng sang", "Cafe view đẹp"]
        assert all(a.is_locked for a in res.plan.days[0].activities[:2])
        assert [s.level for s in res.steps] == [2]  # chỉ đổi được taxi -> xe máy
        assert res.total_after_vnd == 1_939_000 and not res.within_budget

    def test_no_motorbike_downgrade_for_group_of_three(
        self, budget_scenario: dict[str, Any]
    ) -> None:
        plan = budget_scenario["plan"](num_travelers=3, lock=("Nhà hàng sang", "Tham quan thu phí"))
        res = rebalance_budget(plan, 100_000, budget_scenario["pool"])
        assert res.steps == () and not res.within_budget

    def test_food_swap_respects_1_5km_radius(self, budget_scenario: dict[str, Any]) -> None:
        pool = dict(budget_scenario["pool"])
        pool[(TUESDAY, "MORNING")] = [
            p for p in pool[(TUESDAY, "MORNING")] if p.name != "Quán bình dân"
        ]
        res = rebalance_budget(budget_scenario["plan"](), 1_200_000, pool)
        assert all(s.level != 1 for s in res.steps)  # chỉ còn quán rẻ ở xa 2.3 km -> không đổi
        assert "Nhà hàng sang" in _names(res.plan)

    def test_input_plan_not_mutated(self, budget_scenario: dict[str, Any]) -> None:
        plan = budget_scenario["plan"]()
        rebalance_budget(plan, 600_000, budget_scenario["pool"])
        assert _names(plan) == ["Tham quan thu phí", "Nhà hàng sang", "Cafe view đẹp"]
        assert all(a.arrive_mode is None for a in plan.days[0].activities)


class TestClusteringBudgetAndContinuity:
    def test_expensive_anchor_skipped_when_cap_given(self) -> None:
        lux = make_place("Công viên đắt", km_north=0.0, cost=900_000, rating=4.9)
        cheap = make_place("Đồi miễn phí", km_north=0.5, cost=0, rating=4.2)
        pool = {(TUESDAY, "MORNING"): [lux, cheap]}
        [c] = build_session_clusters(pool, max_anchor_cost_per_person=150_000)
        assert c.anchor == cheap
        [c2] = build_session_clusters(pool)  # không có trần -> giữ hành vi cũ
        assert c2.anchor == lux

    def test_continuity_prefers_nearby_anchor_same_day(self) -> None:
        a = make_place("Sáng trung tâm", km_north=0.0, rating=4.5, best_sessions=("MORNING",))
        far = make_place("Chiều xa 40km", km_north=40.0, rating=4.9, best_sessions=("AFTERNOON",))
        near = make_place("Chiều gần", km_north=3.0, rating=4.1, best_sessions=("AFTERNOON",))
        pool = {(TUESDAY, "MORNING"): [a], (TUESDAY, "AFTERNOON"): [far, near]}
        clusters = {c.session: c for c in build_session_clusters(pool, continuity_km=12.0)}
        assert clusters["AFTERNOON"].anchor == near
