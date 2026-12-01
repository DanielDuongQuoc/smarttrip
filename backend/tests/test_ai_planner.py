"""Unit test Giai đoạn 3 — AI planner + hậu kiểm + scheduler (Gemini giả lập, không DB/Internet)."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

from app.schemas.place import Place
from app.schemas.weather import WeatherForecast
from app.services.ai_planner_service import (
    AIPlannerService,
    LockedSlot,
    PlanningContext,
    build_response_schema,
    build_user_prompt,
    select_candidates,
)
from app.services.optimizer_service import compute_day_legs, compute_plan_cost
from app.services.place_filter_service import build_session_windows, filter_places_in_memory
from app.services.weather_service import aggregate_hourly
from app.utils.time_utils import opening_segments, to_minutes
from tests.factories import BASE_LAT, BASE_LNG, hours, make_place
from tests.test_optimizer import RAINY_AFTERNOON, hourly_payload

TUESDAY = date(2026, 12, 8)
MONDAY = date(2026, 12, 7)


# =============================================================================
# Fixtures
# =============================================================================
def _places() -> dict[str, Place]:
    p = [
        make_place("Hồ Xuân Hương", km_north=0.0, rating=4.6, weather_tag="OUTDOOR"),
        make_place(
            "Bảo tàng",
            km_north=0.5,
            cost=40_000,
            weather_tag="INDOOR",
            rating=4.3,
            opening=hours("07:30-11:30,13:30-16:30", closed_days=(1,)),
            duration=75,
        ),
        make_place("Chợ có mái", km_north=0.3, weather_tag="COVERED", rating=4.2),
        make_place(
            "Quán trưa",
            "RESTAURANT",
            km_north=0.4,
            cost=60_000,
            weather_tag="COVERED",
            opening=hours("10:00-21:00"),
        ),
        make_place(
            "Nhà hàng sang",
            "RESTAURANT",
            km_north=0.6,
            cost=450_000,
            weather_tag="INDOOR",
            opening=hours("10:00-22:00"),
            rating=4.8,
        ),
        make_place("Cafe đồi", "CAFE", km_north=0.7, cost=50_000, weather_tag="COVERED"),
        make_place(
            "Bar mê cung",
            "NIGHTLIFE",
            km_north=0.5,
            cost=80_000,
            weather_tag="INDOOR",
            opening=hours("17:00-00:00"),
            best_sessions=("EVENING", "NIGHT"),
        ),
        make_place(
            "Bánh mì sáng",
            "RESTAURANT",
            km_north=0.2,
            cost=25_000,
            weather_tag="COVERED",
            opening=hours("06:00-10:30"),
            duration=30,
        ),
        # Quán bình dân buổi tối, cách "Nhà hàng sang" 0.05 km -> ứng viên hạ bậc cấp 1
        make_place(
            "Quán tối bình dân",
            "RESTAURANT",
            km_north=0.65,
            cost=70_000,
            weather_tag="COVERED",
            opening=hours("16:00-22:00"),
            rating=4.0,
        ),
    ]
    return {x.name: x for x in p}


def make_ctx(
    d: date = TUESDAY,
    *,
    rainy_afternoon: bool = False,
    budget: int = 5_000_000,
    places: dict[str, Place] | None = None,
    locked: list[LockedSlot] | None = None,
    n: int = 2,
    group: str = "COUPLE",
) -> PlanningContext:
    places = places or _places()
    probs = RAINY_AFTERNOON if rainy_afternoon else {}
    days = aggregate_hourly(hourly_payload(d, probs), d, d)
    fc = WeatherForecast(
        destination_slug="da-lat",
        lat=BASE_LAT,
        lng=BASE_LNG,
        start_date=d,
        end_date=d,
        timezone="Asia/Ho_Chi_Minh",
        generated_at=datetime(2026, 12, 1),
        days=days,
    )
    windows = build_session_windows(fc)
    pools = filter_places_in_memory(places.values(), windows, group)
    return PlanningContext(
        destination_slug="da-lat",
        destination_name="Đà Lạt",
        start_date=d,
        end_date=d,
        num_travelers=n,
        travel_group_type=group,
        budget_target_vnd=budget,
        pace="balanced",
        accommodation_per_room_night_vnd=0,
        forecast=fc,
        windows=windows,
        pools=pools,
        locked=locked or [],
    )


def aliases_from_prompt(prompt: str) -> dict[str, str]:
    """name -> alias, đọc từ prompt mà service gửi cho AI."""
    return {c["name"]: c["place_id"] for c in json.loads(prompt)["candidates"]}


class FakeGenerator:
    model_name = "fake-gemini-2.5-flash"

    def __init__(self, *responses: str | Exception | Callable[[str], str]) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    async def generate(
        self, *, system_instruction: str, user_prompt: str, response_schema: Any
    ) -> str:
        self.calls.append(
            {"system": system_instruction, "prompt": user_prompt, "schema": response_schema}
        )
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r(user_prompt) if callable(r) else r


def plan_json(
    d: date, items: list[tuple[str, str]], *, use_names: bool = True, theme: str = "Một ngày Đà Lạt"
) -> Callable[[str], str]:
    """items: (session, tên địa điểm hoặc alias thô)."""

    def build(prompt: str) -> str:
        amap = aliases_from_prompt(prompt)
        acts = [
            {
                "session": s,
                "place_id": amap.get(n, n) if use_names else n,
                "reason_to_visit": f"Lý do đi {n}",
                "cost_vnd": 1,
            }  # trường lạ phải bị bỏ qua
            for s, n in items
        ]
        return json.dumps(
            {
                "days": [{"date": d.isoformat(), "theme": theme, "activities": acts}],
                "general_tips": ["Mang áo khoác"],
            },
            ensure_ascii=False,
        )

    return build


GOOD_DAY = [
    ("MORNING", "Bánh mì sáng"),
    ("MORNING", "Hồ Xuân Hương"),
    ("MORNING", "Quán trưa"),
    ("AFTERNOON", "Bảo tàng"),
    ("AFTERNOON", "Cafe đồi"),
    ("EVENING", "Nhà hàng sang"),
    ("EVENING", "Bar mê cung"),
]


def _names(outcome: Any) -> list[str]:
    return [a.place.name for d in outcome.plan.days for a in d.activities]


def _codes(outcome: Any) -> list[str]:
    return [w.code for w in outcome.warnings]


# =============================================================================
# Prompt & schema
# =============================================================================
class TestPromptAndSchema:
    def test_response_schema_forces_place_id_enum(self) -> None:
        schema = build_response_schema(["p01", "p02"], ["2026-12-08"])
        act = schema.properties["days"].items.properties["activities"].items
        assert act.properties["place_id"].enum == ["p01", "p02"]
        assert act.properties["session"].enum == ["MORNING", "AFTERNOON", "EVENING"]
        assert set(act.required) == {"session", "place_id", "reason_to_visit"}
        assert schema.properties["days"].items.properties["date"].enum == ["2026-12-08"]

    def test_candidates_capped_and_prompt_only_has_candidates(self) -> None:
        places = {
            f"Điểm {i}": make_place(f"Điểm {i}", km_north=i * 0.1, rating=4.0 + i / 100)
            for i in range(25)
        }
        places |= {
            f"Quán {i}": make_place(f"Quán {i}", "RESTAURANT", km_north=i * 0.1, cost=50_000)
            for i in range(25)
        }
        ctx = make_ctx(places=places)
        cands = select_candidates(ctx, max_candidates=30)
        assert len(cands.items) == 30
        assert [c.alias for c in cands.items] == [f"p{i:02d}" for i in range(1, 31)]
        payload = json.loads(build_user_prompt(ctx, cands))
        aliases = {c["place_id"] for c in payload["candidates"]}
        for s in payload["sessions"]:
            assert set(s["candidate_ids"]) <= aliases
        c0 = payload["candidates"][0]
        assert {
            "place_id",
            "name",
            "lat",
            "lng",
            "duration_mins",
            "cost_per_person_vnd",
        } <= c0.keys()
        assert "-" not in c0["place_id"]  # alias ngắn, không lộ UUID


# =============================================================================
# Post-validation
# =============================================================================
class TestPostValidation:
    async def test_valid_plan_mapped_from_db_and_costs_recomputed(self) -> None:
        gen = FakeGenerator(plan_json(TUESDAY, GOOD_DAY))
        out = await AIPlannerService(gen).plan(make_ctx())
        assert out.generated_by == "AI" and out.model_name == "fake-gemini-2.5-flash"
        assert _names(out) == [n for _, n in GOOD_DAY]
        assert out.cost.total_vnd == compute_plan_cost(out.plan).total_vnd
        # Giá lấy từ DB (×2 người), không lấy "cost_vnd": 1 của AI
        assert out.cost.activities_vnd == 2 * (
            25_000 + 0 + 60_000 + 40_000 + 50_000 + 450_000 + 80_000
        )
        assert out.themes[TUESDAY] == "Một ngày Đà Lạt" and out.general_tips == ["Mang áo khoác"]
        a0 = out.plan.days[0].activities[0]
        assert out.reasons[a0.slot_id] == (a0.place.id, "Lý do đi Bánh mì sáng")
        assert len(gen.calls) == 1

    async def test_hallucinated_place_removed(self) -> None:
        gen = FakeGenerator(plan_json(TUESDAY, [*GOOD_DAY[:5], ("EVENING", "p99")]))
        out = await AIPlannerService(gen).plan(make_ctx())
        assert "AI_INVALID_PLACE_REMOVED" in _codes(out)
        assert len(_names(out)) == 5

    async def test_unavailable_slot_removed_bar_in_morning_and_outdoor_in_rain(self) -> None:
        items = [
            ("MORNING", "Bar mê cung"),
            ("MORNING", "Quán trưa"),
            ("AFTERNOON", "Hồ Xuân Hương"),
            ("AFTERNOON", "Bảo tàng"),
            ("AFTERNOON", "Cafe đồi"),
            ("EVENING", "Nhà hàng sang"),
        ]
        out = await AIPlannerService(FakeGenerator(plan_json(TUESDAY, items))).plan(
            make_ctx(rainy_afternoon=True)
        )
        assert _codes(out).count("AI_SLOT_UNAVAILABLE_REMOVED") == 2
        assert "Bar mê cung" not in _names(out) and "Hồ Xuân Hương" not in _names(out)
        afternoon = [a for a in out.plan.days[0].activities if a.session == "AFTERNOON"]
        assert all(a.place.weather_tag != "OUTDOOR" for a in afternoon)

    async def test_monday_closed_museum_never_offered_to_ai(self) -> None:
        items = [
            ("MORNING", "Bảo tàng"),
            ("MORNING", "Hồ Xuân Hương"),
            ("MORNING", "Quán trưa"),
            ("AFTERNOON", "Chợ có mái"),
            ("AFTERNOON", "Cafe đồi"),
            ("EVENING", "Bar mê cung"),
        ]
        gen = FakeGenerator(plan_json(MONDAY, items))
        out = await AIPlannerService(gen).plan(make_ctx(MONDAY))
        # SQL/bộ lọc cứng đã loại bảo tàng đóng cửa T2 -> AI không hề thấy nó
        assert "Bảo tàng" not in aliases_from_prompt(gen.calls[0]["prompt"])
        assert "Bảo tàng" not in _names(out)
        assert "AI_INVALID_PLACE_REMOVED" in _codes(out)  # AI cố dùng tên ngoài danh sách

    async def test_duplicate_removed(self) -> None:
        items = [*GOOD_DAY, ("AFTERNOON", "Quán trưa")]
        out = await AIPlannerService(FakeGenerator(plan_json(TUESDAY, items))).plan(make_ctx())
        assert "DUPLICATE_PLACE_REMOVED" in _codes(out)
        assert _names(out).count("Quán trưa") == 1

    async def test_locked_activity_stays_in_its_slot(self) -> None:
        places = _places()
        locked = [
            LockedSlot(
                slot_id="s-locked1",
                trip_date=TUESDAY,
                session="EVENING",
                place=places["Nhà hàng sang"],
                order=0,
                reason="Kỷ niệm",
            )
        ]
        # AI cố tình đặt điểm khóa vào buổi sáng -> backend phải trả về đúng buổi tối
        items = [
            ("MORNING", "Nhà hàng sang"),
            ("MORNING", "Hồ Xuân Hương"),
            ("MORNING", "Quán trưa"),
            ("AFTERNOON", "Bảo tàng"),
            ("EVENING", "Bar mê cung"),
        ]
        out = await AIPlannerService(FakeGenerator(plan_json(TUESDAY, items))).plan(
            make_ctx(places=places, locked=locked)
        )
        acts = out.plan.days[0].activities
        lk = [a for a in acts if a.slot_id == "s-locked1"]
        assert len(lk) == 1 and lk[0].session == "EVENING" and lk[0].is_locked
        assert lk[0].place.name == "Nhà hàng sang"
        assert _names(out).count("Nhà hàng sang") == 1
        assert out.reasons["s-locked1"][1] == "Kỷ niệm"


# =============================================================================
# Ngân sách
# =============================================================================
class TestBudget:
    async def test_over_budget_triggers_rebalance(self) -> None:
        out = await AIPlannerService(FakeGenerator(plan_json(TUESDAY, GOOD_DAY))).plan(
            make_ctx(budget=700_000)
        )
        assert out.adjustments, "phải gọi rebalance_budget"
        assert out.adjustments[0].action == "SWAP_FOOD_TO_BUDGET"
        assert "Nhà hàng sang" not in _names(out)
        assert out.cost.total_vnd <= 700_000

    async def test_locked_expensive_restaurant_never_downgraded(self) -> None:
        places = _places()
        locked = [
            LockedSlot(
                slot_id="s-lux",
                trip_date=TUESDAY,
                session="EVENING",
                place=places["Nhà hàng sang"],
                order=0,
            )
        ]
        items = [x for x in GOOD_DAY if x[1] != "Nhà hàng sang"]
        out = await AIPlannerService(FakeGenerator(plan_json(TUESDAY, items))).plan(
            make_ctx(budget=300_000, places=places, locked=locked)
        )
        assert "Nhà hàng sang" in _names(out)
        assert "BUDGET_EXCEEDED" in _codes(out)


# =============================================================================
# Lỗi AI & fallback
# =============================================================================
class TestFailures:
    async def test_retry_then_fallback(self) -> None:
        gen = FakeGenerator(TimeoutError("timeout"), "không phải JSON")
        out = await AIPlannerService(gen, max_attempts=2).plan(make_ctx())
        assert len(gen.calls) == 2
        assert out.generated_by == "FALLBACK" and out.model_name is None
        assert _codes(out).count("AI_ATTEMPT_FAILED") == 2 and "AI_UNAVAILABLE_FALLBACK" in _codes(
            out
        )
        assert _names(out), "fallback vẫn phải có lịch trình"

    async def test_bad_plan_rejected_then_retry_succeeds(self) -> None:
        bad = plan_json(TUESDAY, [("MORNING", "p97"), ("AFTERNOON", "p98"), ("EVENING", "p99")])
        gen = FakeGenerator(bad, plan_json(TUESDAY, GOOD_DAY))
        out = await AIPlannerService(gen, max_attempts=2).plan(make_ctx())
        assert len(gen.calls) == 2 and out.generated_by == "AI"
        assert "AI_PLAN_REJECTED" in _codes(out)

    async def test_no_api_key_uses_fallback(self) -> None:
        out = await AIPlannerService(None).plan(make_ctx())
        assert out.generated_by == "FALLBACK" and "AI_DISABLED" in _codes(out)

    async def test_fast_mode_does_not_call_ai(self) -> None:
        gen = FakeGenerator()
        out = await AIPlannerService(gen).plan(make_ctx(), use_ai=False)
        assert gen.calls == [] and out.generated_by == "FALLBACK"


# =============================================================================
# Scheduler
# =============================================================================
class TestSchedule:
    async def test_times_respect_sessions_opening_hours_and_cost_matches(self) -> None:
        out = await AIPlannerService(FakeGenerator(plan_json(TUESDAY, GOOD_DAY))).plan(make_ctx())
        starts = {"MORNING": 7 * 60, "AFTERNOON": 13 * 60, "EVENING": 18 * 60}
        prev_end = -1
        for item in out.schedule.days[0].items:
            p = item.activity.place
            assert item.start_min >= starts[item.activity.session]
            assert item.start_min >= prev_end
            segs = opening_segments(p.opening_hours, TUESDAY)
            assert any(s <= item.start_min and item.end_min <= e for s, e in segs), p.name
            prev_end = item.end_min
        legs = compute_day_legs(out.plan.days[0], 2)
        assert [i.transit for i in out.schedule.days[0].items[1:]] == legs
        assert sum(x.cost_vnd for x in legs) == out.cost.transit_vnd

    async def test_breakfast_after_long_attraction_is_shortened_or_dropped(self) -> None:
        places = _places()
        long_lake = make_place("Hồ dài", km_north=0.1, duration=240)
        places["Hồ dài"] = long_lake
        items = [("MORNING", "Hồ dài"), ("MORNING", "Bánh mì sáng"), ("EVENING", "Bar mê cung")]
        out = await AIPlannerService(FakeGenerator(plan_json(TUESDAY, items))).plan(
            make_ctx(places=places)
        )
        # Hồ 07:00–11:00 -> bánh mì (đóng 10:30) không còn giờ
        assert "Bánh mì sáng" not in _names(out)
        assert "OPENING_HOURS_CONFLICT_REMOVED" in _codes(out)
        assert out.schedule.days[0].items[0].start_min == to_minutes(datetime(2026, 1, 1, 7).time())
