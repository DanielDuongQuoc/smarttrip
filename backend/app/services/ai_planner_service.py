"""AI Planner — Gemini 2.5 Flash sắp xếp lịch trình từ ứng viên đã lọc + HẬU KIỂM toán học.

Nguyên tắc (PROJECT_SPEC Mục 2):
  * AI chỉ nhận ứng viên đã lọc cứng từ PostgreSQL, định danh bằng alias ngắn `p01…pNN`;
    `response_schema` ép `place_id` thuộc enum alias -> không thể bịa địa điểm.
  * AI chỉ CHỌN + SẮP XẾP + viết `reason_to_visit`. Mọi thông tin địa điểm được map lại từ DB;
    giờ giấc, chặng di chuyển, tổng tiền do `scheduler` + `optimizer_service` tính.
  * Vượt ngân sách -> `rebalance_budget` (giữ nguyên hoạt động `is_locked`).
  * Gemini lỗi / timeout / trả rác -> thử lại (tối đa `max_attempts` lần) rồi fallback
    deterministic.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, Field, ValidationError, field_validator

from app.core.constants import SESSION_ORDER, SessionName
from app.schemas.itinerary import BudgetAdjustment, Pace, PlanWarning
from app.schemas.place import Place, SessionWindow
from app.schemas.weather import WeatherForecast
from app.services.optimizer_service import (
    ANCHOR_CATEGORIES,
    FOOD_CATEGORIES,
    Activity,
    CostBreakdown,
    DayPlan,
    TripPlan,
    build_session_clusters,
    compute_plan_cost,
    draft_plan_from_clusters,
    place_distance_km,
    rebalance_budget,
)
from app.services.scheduler import ScheduleResult, schedule_plan
from app.services.share_code import new_slot_id
from app.utils.time_utils import minutes_to_hhmm, opening_segments

logger = logging.getLogger(__name__)

PROMPT_VERSION = "v1"
SYSTEM_PROMPT = (
    Path(__file__).resolve().parents[1] / "prompts" / "itinerary_system_v1.md"
).read_text(encoding="utf-8")
MAX_ACTIVITIES_PER_SESSION: dict[str, int] = {"relaxed": 2, "balanced": 3, "packed": 4}
BAD_PLAN_DROP_RATIO = 0.4  # > 40% hoạt động AI bị loại -> coi là hỏng, thử lại / fallback
REASON_MAX_CHARS = 200
CONTINUITY_KM = 12.0  # điểm neo các buổi trong cùng ngày nên cách nhau ≤ 12 km đường bộ

WindowKey = tuple[date, SessionName]


# =============================================================================
# Ngữ cảnh lập kế hoạch
# =============================================================================
@dataclass(frozen=True, slots=True)
class LockedSlot:
    slot_id: str
    trip_date: date
    session: SessionName
    place: Place
    order: int  # vị trí trong buổi (0-based) để chèn lại
    reason: str = ""
    # False = ô KHÔNG do người dùng khóa, chỉ được giữ nguyên tạm thời (recalculate keep_unlocked)
    user_locked: bool = True

    @property
    def key(self) -> WindowKey:
        return (self.trip_date, self.session)


@dataclass(slots=True)
class PlanningContext:
    destination_slug: str
    destination_name: str
    start_date: date
    end_date: date
    num_travelers: int
    travel_group_type: str
    budget_target_vnd: int
    pace: Pace
    accommodation_per_room_night_vnd: int
    forecast: WeatherForecast
    windows: list[SessionWindow]
    pools: dict[WindowKey, list[Place]]  # Place đầy đủ (có giờ mở cửa), đã lọc cứng từ DB
    locked: list[LockedSlot] = field(default_factory=list)
    # False = không thêm hoạt động mới ngoài các ô được giữ (đổi nhanh 1 điểm)
    fill_unlocked: bool = True

    @property
    def dates(self) -> list[date]:
        n = (self.end_date - self.start_date).days + 1
        return [self.start_date + timedelta(days=i) for i in range(n)]

    @property
    def num_days(self) -> int:
        return len(self.dates)

    @property
    def fixed_costs_vnd(self) -> int:
        nights = max(self.num_days - 1, 0)
        return math.ceil(self.num_travelers / 2) * nights * self.accommodation_per_room_night_vnd

    @property
    def max_per_session(self) -> int:
        return MAX_ACTIVITIES_PER_SESSION[self.pace]

    @property
    def window_by_key(self) -> dict[WindowKey, SessionWindow]:
        return {w.key: w for w in self.windows}

    @property
    def anchor_cost_cap_vnd(self) -> int:
        """Trần giá/người cho điểm neo: 50% ngân sách hoạt động/người/ngày (PROJECT_SPEC 6.3)."""
        activity_budget = max(self.budget_target_vnd - self.fixed_costs_vnd, 0)
        return int(activity_budget / max(self.num_travelers * self.num_days, 1) * 0.5)

    def cluster_kwargs(self) -> dict[str, Any]:
        return {
            "max_anchor_cost_per_person": self.anchor_cost_cap_vnd,
            "continuity_km": CONTINUITY_KM,
        }


# =============================================================================
# Ứng viên gửi cho AI (≤ 30, alias ngắn)
# =============================================================================
@dataclass(frozen=True, slots=True)
class Candidate:
    alias: str
    place: Place
    windows: tuple[WindowKey, ...]


@dataclass(slots=True)
class CandidateSet:
    items: list[Candidate]

    @property
    def by_alias(self) -> dict[str, Candidate]:
        return {c.alias: c for c in self.items}

    @property
    def alias_of(self) -> dict[str, str]:
        return {c.place.id: c.alias for c in self.items}


def select_candidates(ctx: PlanningContext, max_candidates: int = 30) -> CandidateSet:
    """Chọn tối đa `max_candidates` địa điểm: điểm khóa trước, rồi lấy luân phiên theo từng buổi
    (điểm neo của cụm → quán gần nhất → điểm tham quan dự phòng → quán khác)."""
    locked_ids = {ls.place.id for ls in ctx.locked}
    pools_wo_locked = {k: [p for p in v if p.id not in locked_ids] for k, v in ctx.pools.items()}
    clusters = {c.key: c for c in build_session_clusters(pools_wo_locked, **ctx.cluster_kwargs())}

    priority: dict[WindowKey, list[Place]] = {}
    for key in sorted(ctx.pools, key=lambda k: (k[0], SESSION_ORDER.index(k[1]))):
        pool = pools_wo_locked.get(key, [])
        c = clusters.get(key)
        ordered: list[Place] = []
        if c is not None and c.anchor is not None:
            ordered.append(c.anchor)
            ordered.extend(s.place for s in c.satellites[:3])
        anchors = sorted(
            (p for p in pool if p.category in ANCHOR_CATEGORIES[key[1]]),
            key=lambda p: -(p.rating or 0.0),
        )
        food = sorted(
            (p for p in pool if p.category in FOOD_CATEGORIES), key=lambda p: -(p.rating or 0.0)
        )
        ordered.extend(anchors[:3])
        ordered.extend(food[:4])
        # Phần còn lại của pool (chuyến ngắn vẫn đủ ~30 ứng viên): tham quan rồi ăn uống
        ordered.extend(anchors[3:])
        ordered.extend(food[4:])
        ordered.extend(
            p
            for p in pool
            if p.category not in ANCHOR_CATEGORIES[key[1]] and p.category not in FOOD_CATEGORIES
        )
        unique: list[Place] = []
        seen: set[str] = set()
        for p in ordered:
            if p.id not in seen:
                seen.add(p.id)
                unique.append(p)
        priority[key] = unique

    chosen: dict[str, Place] = {ls.place.id: ls.place for ls in ctx.locked}
    depth = 0
    while len(chosen) < max_candidates and any(depth < len(v) for v in priority.values()):
        for lst in priority.values():
            if depth < len(lst) and lst[depth].id not in chosen:
                chosen[lst[depth].id] = lst[depth]
                if len(chosen) >= max_candidates:
                    break
        depth += 1

    items: list[Candidate] = []
    for i, place in enumerate(chosen.values(), start=1):
        wins = tuple(k for k, pool in ctx.pools.items() if any(p.id == place.id for p in pool))
        items.append(Candidate(alias=f"p{i:02d}", place=place, windows=wins))
    return CandidateSet(items)


# =============================================================================
# Prompt & response_schema
# =============================================================================
def build_response_schema(aliases: Sequence[str], dates: Sequence[str]) -> Any:
    """`types.Schema` động: place_id ∈ enum(alias), date ∈ enum(ngày của chuyến)."""
    from google.genai import types

    s, t = types.Schema, types.Type
    activity = s(
        type=t.OBJECT,
        properties={
            "session": s(type=t.STRING, enum=list(SESSION_ORDER)),
            "place_id": s(
                type=t.STRING,
                enum=list(aliases),
                description="Alias ứng viên, VD p07. Chỉ dùng alias trong candidates.",
            ),
            "reason_to_visit": s(
                type=t.STRING, description="Tối đa 200 ký tự, giọng người địa phương."
            ),
        },
        required=["session", "place_id", "reason_to_visit"],
        property_ordering=["session", "place_id", "reason_to_visit"],
    )
    day = s(
        type=t.OBJECT,
        properties={
            "date": s(type=t.STRING, enum=list(dates)),
            "theme": s(type=t.STRING),
            "activities": s(type=t.ARRAY, items=activity),
        },
        required=["date", "theme", "activities"],
        property_ordering=["date", "theme", "activities"],
    )
    return s(
        type=t.OBJECT,
        properties={
            "days": s(type=t.ARRAY, items=day),
            "general_tips": s(type=t.ARRAY, items=s(type=t.STRING)),
        },
        required=["days", "general_tips"],
        property_ordering=["days", "general_tips"],
    )


def _open_label(place: Place, d: date) -> str:
    segs = opening_segments(place.opening_hours, d)
    if not segs:
        return "đóng cửa"
    return ",".join(f"{minutes_to_hhmm(s)}-{minutes_to_hhmm(min(e, 1439))}" for s, e in segs)


def build_user_prompt(ctx: PlanningContext, cands: CandidateSet) -> str:
    alias_of = cands.alias_of
    wx = {d.date: d for d in ctx.forecast.days}
    sessions = []
    for w in ctx.windows:
        day_wx = wx.get(w.trip_date)
        sw = day_wx.session(w.session) if day_wx else None
        ids = [alias_of[p.id] for p in ctx.pools.get(w.key, []) if p.id in alias_of]
        sessions.append(
            {
                "date": w.trip_date.isoformat(),
                "session": w.session,
                "time": f"{w.start:%H:%M}-{w.end:%H:%M}",
                "prefer_indoor": w.prefer_indoor,
                "rain_probability_pct": sw.avg_precipitation_probability if sw else None,
                "temperature_c": sw.avg_temperature_c if sw else None,
                "candidate_ids": ids,
            }
        )
    candidates = []
    for c in cands.items:
        p = c.place
        candidates.append(
            {
                "place_id": c.alias,
                "name": p.name,
                "category": p.category,
                "weather_tag": p.weather_tag,
                "lat": round(p.lat, 5),
                "lng": round(p.lng, 5),
                "duration_mins": p.avg_duration_mins,
                "cost_per_person_vnd": p.avg_cost_per_person_vnd,
                "cost_tier": p.cost_tier,
                "rating": p.rating,
                "best_sessions": list(p.best_sessions),
                "open": {d.isoformat(): _open_label(p, d) for d in ctx.dates},
                "note": (p.short_description or "")[:140],
            }
        )
    locked = [
        {
            "place_id": alias_of.get(ls.place.id),
            "name": ls.place.name,
            "date": ls.trip_date.isoformat(),
            "session": ls.session,
        }
        for ls in ctx.locked
    ]
    activity_budget = max(ctx.budget_target_vnd - ctx.fixed_costs_vnd, 0)
    payload = {
        "trip": {
            "destination": ctx.destination_name,
            "dates": [d.isoformat() for d in ctx.dates],
            "num_travelers": ctx.num_travelers,
            "travel_group_type": ctx.travel_group_type,
            "pace": ctx.pace,
            "max_activities_per_session": ctx.max_per_session,
            "budget_per_person_per_day_vnd": activity_budget
            // max(ctx.num_travelers * ctx.num_days, 1),
        },
        "sessions": sessions,
        "candidates": candidates,
        "locked_activities": locked,
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


# =============================================================================
# Đầu ra AI (parse chặt, cắt bớt chuỗi dài thay vì làm hỏng cả kế hoạch)
# =============================================================================
class AIActivity(BaseModel):
    session: SessionName
    place_id: str
    reason_to_visit: str = ""

    @field_validator("reason_to_visit")
    @classmethod
    def _trim(cls, v: str) -> str:
        v = " ".join(v.split())
        return v if len(v) <= REASON_MAX_CHARS else v[: REASON_MAX_CHARS - 1].rstrip() + "…"


class AIDay(BaseModel):
    date: date
    theme: str = ""
    activities: list[AIActivity] = Field(default_factory=list)

    @field_validator("theme")
    @classmethod
    def _trim(cls, v: str) -> str:
        return " ".join(v.split())[:80]


class AIPlan(BaseModel):
    days: list[AIDay] = Field(default_factory=list)
    general_tips: list[str] = Field(default_factory=list)

    @field_validator("general_tips")
    @classmethod
    def _tips(cls, v: list[str]) -> list[str]:
        return [" ".join(t.split())[:200] for t in v if t.strip()][:5]


class AIPlanError(RuntimeError):
    pass


def parse_ai_plan(raw: str) -> AIPlan:
    try:
        return AIPlan.model_validate_json(raw)
    except (ValidationError, ValueError) as exc:
        raise AIPlanError(f"JSON AI không hợp lệ: {exc}") from exc


# =============================================================================
# Generator (Gemini thật hoặc fake khi test)
# =============================================================================
class PlanGenerator(Protocol):
    model_name: str

    async def generate(
        self, *, system_instruction: str, user_prompt: str, response_schema: Any
    ) -> str: ...


class GeminiPlanGenerator:
    def __init__(
        self,
        client: Any,
        *,
        model: str = "gemini-2.5-flash",
        temperature: float = 0.4,
        thinking_budget: int = 0,
        timeout_s: float = 45.0,
    ) -> None:
        self._client = client
        self.model_name = model
        self._temperature = temperature
        self._thinking_budget = thinking_budget
        self._timeout_s = timeout_s

    async def generate(
        self, *, system_instruction: str, user_prompt: str, response_schema: Any
    ) -> str:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            response_schema=response_schema,
            temperature=self._temperature,
            max_output_tokens=8192,
            thinking_config=types.ThinkingConfig(thinking_budget=self._thinking_budget),
        )
        resp = await asyncio.wait_for(
            self._client.aio.models.generate_content(
                model=self.model_name, contents=user_prompt, config=config
            ),
            timeout=self._timeout_s,
        )
        text = getattr(resp, "text", None)
        if not text:
            raise AIPlanError("Gemini trả về rỗng")
        return str(text)


# =============================================================================
# Kết quả
# =============================================================================
@dataclass(slots=True)
class PlanOutcome:
    plan: TripPlan
    schedule: ScheduleResult
    cost: CostBreakdown
    reasons: dict[str, tuple[str, str]]  # slot_id -> (place_id, reason) — chỉ dùng nếu place khớp
    themes: dict[date, str]
    general_tips: list[str]
    warnings: list[PlanWarning]
    adjustments: list[BudgetAdjustment]
    generated_by: str  # "AI" | "FALLBACK"
    model_name: str | None
    ai_attempts: int = 0


@dataclass(slots=True)
class _Draft:
    plan: TripPlan
    reasons: dict[str, tuple[str, str]]
    themes: dict[date, str]
    tips: list[str]
    warnings: list[PlanWarning]
    drop_ratio: float = 0.0


def fallback_reason(place: Place) -> str:
    text = (place.short_description or place.name).strip()
    return text if len(text) <= REASON_MAX_CHARS else text[: REASON_MAX_CHARS - 1] + "…"


def _insert_locked(acts: list[Activity], locked: Iterable[LockedSlot]) -> list[Activity]:
    out = list(acts)
    for ls in sorted(locked, key=lambda x: x.order):
        out.insert(
            min(max(ls.order, 0), len(out)),
            Activity(ls.place, ls.trip_date, ls.session, is_locked=True, slot_id=ls.slot_id),
        )
    return out


def _locked_by_window(ctx: PlanningContext) -> dict[WindowKey, list[LockedSlot]]:
    out: dict[WindowKey, list[LockedSlot]] = defaultdict(list)
    for ls in ctx.locked:
        out[ls.key].append(ls)
    return out


def deterministic_draft(ctx: PlanningContext, only_dates: set[date] | None = None) -> _Draft:
    """Lịch nháp không cần AI: cụm theo buổi + giữ điểm khóa (vai trò bị điểm khóa phủ thì bỏ)."""
    locked_ids = {ls.place.id for ls in ctx.locked}
    pools = {
        k: [p for p in v if p.id not in locked_ids]
        for k, v in ctx.pools.items()
        if only_dates is None or k[0] in only_dates
    }
    clusters = build_session_clusters(pools, exclude_place_ids=locked_ids, **ctx.cluster_kwargs())
    draft = draft_plan_from_clusters(
        clusters, ctx.num_travelers, fixed_costs_vnd=ctx.fixed_costs_vnd
    )
    by_window: dict[WindowKey, list[Activity]] = defaultdict(list)
    for day_plan in draft.days if ctx.fill_unlocked else []:
        for a in day_plan.activities:
            by_window[(a.trip_date, a.session)].append(a)

    lbw = _locked_by_window(ctx)
    reasons: dict[str, tuple[str, str]] = {}
    days: list[DayPlan] = []
    for d in ctx.dates:
        if only_dates is not None and d not in only_dates:
            continue
        acts: list[Activity] = []
        for s in SESSION_ORDER:
            locked = lbw.get((d, s), [])
            anchor_covered = any(ls.place.category in ANCHOR_CATEGORIES[s] for ls in locked)
            food_covered = any(ls.place.category in FOOD_CATEGORIES for ls in locked)
            session_acts = []
            for a in by_window.get((d, s), []):
                is_food = a.place.category in FOOD_CATEGORIES
                if (food_covered and is_food) or (anchor_covered and not is_food):
                    continue
                a.slot_id = new_slot_id()
                reasons[a.slot_id] = (a.place.id, fallback_reason(a.place))
                session_acts.append(a)
            for ls in locked:
                reasons[ls.slot_id] = (ls.place.id, ls.reason or fallback_reason(ls.place))
            acts.extend(_insert_locked(session_acts, locked))
        days.append(DayPlan(d, acts))
    plan = TripPlan(ctx.num_travelers, days, ctx.fixed_costs_vnd)
    return _Draft(plan, reasons, {}, [], [])


def post_validate(ai: AIPlan, ctx: PlanningContext, cands: CandidateSet) -> _Draft:
    """Hậu kiểm đầu ra AI (PROJECT_SPEC Mục 10.1 V1–V8) và dựng TripPlan."""
    warnings: list[PlanWarning] = []
    by_alias = cands.by_alias
    trip_dates = set(ctx.dates)
    pool_ids = {k: {p.id for p in v} for k, v in ctx.pools.items()}
    lbw = _locked_by_window(ctx)
    locked_by_place = {ls.place.id: ls for ls in ctx.locked}
    seen: set[str] = set(locked_by_place)
    picked: dict[WindowKey, list[tuple[Place, str]]] = defaultdict(list)
    locked_reasons: dict[str, str] = {}
    total = dropped = 0

    def warn(code: str, msg: str, d: date | None = None) -> None:
        warnings.append(PlanWarning(code=code, message=msg, date=d))

    for day in ai.days:
        for a in day.activities:
            total += 1
            if day.date not in trip_dates:
                dropped += 1
                warn("AI_INVALID_DATE_REMOVED", f"AI trả ngày ngoài chuyến đi: {day.date}")
                continue
            cand = by_alias.get(a.place_id)
            if cand is None:
                dropped += 1
                warn(
                    "AI_INVALID_PLACE_REMOVED",
                    f"Đã loại địa điểm không hợp lệ ({a.place_id})",
                    day.date,
                )
                continue
            place = cand.place
            key: WindowKey = (day.date, a.session)
            if place.id in locked_by_place:
                ls = locked_by_place[place.id]
                if ls.key == key and a.reason_to_visit:
                    locked_reasons[ls.slot_id] = a.reason_to_visit
                continue  # điểm khóa luôn do backend đặt lại đúng ô
            if place.id not in pool_ids.get(key, set()):
                dropped += 1
                warn(
                    "AI_SLOT_UNAVAILABLE_REMOVED",
                    f"Đã bỏ {place.name}: không khả dụng buổi {a.session} (giờ mở cửa/thời tiết)",
                    day.date,
                )
                continue
            if place.id in seen:
                dropped += 1
                warn("DUPLICATE_PLACE_REMOVED", f"Đã bỏ {place.name} bị lặp", day.date)
                continue
            if len(picked[key]) + len(lbw.get(key, [])) >= ctx.max_per_session:
                dropped += 1
                warn("SESSION_TRIMMED", f"Buổi {a.session} quá dày, đã bỏ {place.name}", day.date)
                continue
            seen.add(place.id)
            picked[key].append((place, a.reason_to_visit or fallback_reason(place)))

    reasons: dict[str, tuple[str, str]] = {}
    days: list[DayPlan] = []
    empty_days: set[date] = set()
    for d in ctx.dates:
        acts: list[Activity] = []
        for s in SESSION_ORDER:
            session_acts = []
            for place, reason in picked.get((d, s), []):
                sid = new_slot_id()
                reasons[sid] = (place.id, reason)
                session_acts.append(Activity(place, d, s, slot_id=sid))
            locked = lbw.get((d, s), [])
            for ls in locked:
                reasons[ls.slot_id] = (
                    ls.place.id,
                    locked_reasons.get(ls.slot_id) or ls.reason or fallback_reason(ls.place),
                )
            acts.extend(_insert_locked(session_acts, locked))
        if not any(not a.is_locked for a in acts):
            empty_days.add(d)
        days.append(DayPlan(d, acts))

    # Ngày AI bỏ trống (chỉ còn điểm khóa hoặc rỗng) -> lấp bằng lịch nháp deterministic
    if empty_days:
        used = {a.place.id for day in days for a in day.activities}
        sub = replace(
            ctx, pools={k: [p for p in v if p.id not in used] for k, v in ctx.pools.items()}
        )
        filler = deterministic_draft(sub, only_dates=empty_days)
        fill_by_date = {fd.trip_date: fd for fd in filler.plan.days}
        days = [
            fill_by_date.get(dp.trip_date, dp) if dp.trip_date in empty_days else dp for dp in days
        ]
        reasons.update(filler.reasons)
        for d in sorted(empty_days):
            warn(
                "DAY_FILLED_BY_FALLBACK",
                "AI không xếp được ngày này, đã dùng lịch gợi ý tự động",
                d,
            )

    plan = TripPlan(ctx.num_travelers, days, ctx.fixed_costs_vnd)
    themes = {d.date: d.theme for d in ai.days if d.date in trip_dates and d.theme}
    ratio = (dropped / total) if total else 1.0
    return _Draft(plan, reasons, themes, ai.general_tips, warnings, ratio)


# =============================================================================
# Service
# =============================================================================
class AIPlannerService:
    def __init__(
        self, generator: PlanGenerator | None, *, max_attempts: int = 2, max_candidates: int = 30
    ) -> None:
        self._generator = generator
        self._max_attempts = max(1, max_attempts)
        self._max_candidates = max_candidates

    @property
    def ai_enabled(self) -> bool:
        return self._generator is not None

    async def _ask_ai(
        self, ctx: PlanningContext, cands: CandidateSet, warnings: list[PlanWarning]
    ) -> tuple[_Draft | None, int]:
        assert self._generator is not None
        schema = build_response_schema(
            [c.alias for c in cands.items], [d.isoformat() for d in ctx.dates]
        )
        prompt = build_user_prompt(ctx, cands)
        attempts = 0
        for attempt in range(1, self._max_attempts + 1):
            attempts = attempt
            try:
                raw = await self._generator.generate(
                    system_instruction=SYSTEM_PROMPT, user_prompt=prompt, response_schema=schema
                )
                ai_plan = parse_ai_plan(raw)
            except Exception as exc:  # noqa: BLE001 - ranh giới dịch vụ ngoài
                logger.warning("Gemini lần %d lỗi: %s: %s", attempt, type(exc).__name__, exc)
                warnings.append(
                    PlanWarning(
                        code="AI_ATTEMPT_FAILED", message=f"Lần gọi AI thứ {attempt} thất bại"
                    )
                )
                if attempt < self._max_attempts:
                    await asyncio.sleep(1.0)
                continue
            draft = post_validate(ai_plan, ctx, cands)
            if draft.drop_ratio > BAD_PLAN_DROP_RATIO and attempt < self._max_attempts:
                warnings.append(
                    PlanWarning(
                        code="AI_PLAN_REJECTED",
                        message=f"Kế hoạch AI lần {attempt} có {draft.drop_ratio:.0%} hoạt động "
                        "không hợp lệ, thử lại",
                    )
                )
                continue
            if draft.drop_ratio > BAD_PLAN_DROP_RATIO:
                warnings.append(
                    PlanWarning(
                        code="AI_PLAN_REJECTED",
                        message="Kế hoạch AI không đạt chuẩn, dùng lịch gợi ý tự động",
                    )
                )
                return None, attempts
            return draft, attempts
        return None, attempts

    async def plan(self, ctx: PlanningContext, *, use_ai: bool = True) -> PlanOutcome:
        warnings: list[PlanWarning] = []
        cands = select_candidates(ctx, self._max_candidates)
        draft: _Draft | None = None
        attempts = 0
        if use_ai and self._generator is not None and cands.items:
            draft, attempts = await self._ask_ai(ctx, cands, warnings)
            if draft is None:
                warnings.append(
                    PlanWarning(
                        code="AI_UNAVAILABLE_FALLBACK",
                        message="AI tạm thời không phản hồi, đã dùng lịch gợi ý tự động",
                    )
                )
        elif use_ai and self._generator is None:
            warnings.append(
                PlanWarning(
                    code="AI_DISABLED",
                    message="Chưa cấu hình GEMINI_API_KEY, dùng lịch gợi ý tự động",
                )
            )

        generated_by = "AI" if draft is not None else "FALLBACK"
        if draft is None:
            draft = deterministic_draft(ctx)
        warnings.extend(draft.warnings)

        plan = draft.plan
        adjustments: list[BudgetAdjustment] = []
        if compute_plan_cost(plan).total_vnd > ctx.budget_target_vnd:
            res = rebalance_budget(plan, ctx.budget_target_vnd, ctx.pools)
            plan = res.plan
            adjustments = [
                BudgetAdjustment(
                    level=s.level,
                    action=s.action,
                    date=s.trip_date,
                    session=s.session,
                    before=s.before,
                    after=s.after,
                    saving_vnd=s.saving_vnd,
                )
                for s in res.steps
            ]

        schedule = schedule_plan(plan)
        warnings.extend(
            PlanWarning(code=i.code, message=i.message, date=i.trip_date, slot_id=i.slot_id or None)
            for i in schedule.issues
        )
        cost = compute_plan_cost(schedule.plan)
        if cost.total_vnd > ctx.budget_target_vnd:
            warnings.append(
                PlanWarning(
                    code="BUDGET_EXCEEDED",
                    message=f"Dù đã tối ưu, chi phí vẫn vượt ngân sách "
                    f"{cost.total_vnd - ctx.budget_target_vnd:,}đ".replace(",", "."),
                )
            )

        return PlanOutcome(
            plan=schedule.plan,
            schedule=schedule,
            cost=cost,
            reasons=draft.reasons,
            themes=draft.themes,
            general_tips=draft.tips,
            warnings=warnings,
            adjustments=adjustments,
            generated_by=generated_by,
            model_name=self._generator.model_name
            if (generated_by == "AI" and self._generator)
            else None,
            ai_attempts=attempts,
        )


def nearest_unused(
    places: Sequence[Place], origin: Place, used: set[str]
) -> list[tuple[float, Place]]:
    """Tiện ích cho API thay thế: địa điểm chưa dùng, sắp theo khoảng cách đường bộ."""
    return sorted(
        ((place_distance_km(origin, p), p) for p in places if p.id not in used),
        key=lambda t: (t[0], -(t[1].rating or 0.0)),
    )
