"""Scheduler — gán giờ bắt đầu/kết thúc cho từng hoạt động (thuần, deterministic).

Quy tắc (PROJECT_SPEC Mục 10.3):
  * Hoạt động đầu tiên của mỗi buổi không bắt đầu trước giờ mở đầu buổi
    (MORNING 07:00 · AFTERNOON 13:00 · EVENING 18:00).
  * start = max(kết thúc hoạt động trước + thời gian di chuyển, đầu buổi, giờ mở cửa).
  * Thời lượng = avg_duration_mins; nếu vượt giờ đóng cửa -> rút ngắn
    (≥ 30′ hoặc toàn bộ nếu ngắn hơn),
    nếu không đủ -> loại (trừ hoạt động is_locked: giữ nguyên + cảnh báo).
  * Không bắt đầu hoạt động mới sau 23:30.
  * Chặng di chuyển tính bằng đúng hàm của optimizer -> chi phí luôn khớp compute_plan_cost.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date

from app.core import pricing
from app.core.constants import SESSION_WINDOWS
from app.services.optimizer_service import (
    Activity,
    DayPlan,
    TransitEstimate,
    TransitMode,
    TripPlan,
    estimate_transit,
    place_distance_km,
)
from app.utils.time_utils import opening_segments, to_minutes

LATEST_START_MIN = 23 * 60 + 30
MIN_SHORTENED_MINS = 30


@dataclass(frozen=True, slots=True)
class ScheduleIssue:
    code: str
    message: str
    trip_date: date
    slot_id: str = ""


@dataclass(frozen=True, slots=True)
class ScheduledActivity:
    activity: Activity
    start_min: int
    end_min: int
    transit: TransitEstimate | None

    @property
    def duration_mins(self) -> int:
        return self.end_min - self.start_min


@dataclass(slots=True)
class ScheduledDay:
    trip_date: date
    items: list[ScheduledActivity] = field(default_factory=list)


@dataclass(slots=True)
class ScheduleResult:
    plan: TripPlan  # plan sau khi loại hoạt động không xếp được
    days: list[ScheduledDay]
    issues: list[ScheduleIssue]


def _leg(prev: Activity, cur: Activity, n: int) -> TransitEstimate:
    mode = cur.arrive_mode
    if mode is TransitMode.MOTORBIKE and n > pricing.MOTORBIKE_MAX_TRAVELERS:
        mode = None
    return estimate_transit(place_distance_km(prev.place, cur.place), n, mode)


def _pick_segment(segs: list[tuple[int, int]], earliest: int, need: int) -> tuple[int, int] | None:
    """Khoảng mở cửa đầu tiên còn chứa được `need` phút kể từ `earliest`; nếu không có, khoảng
    còn lại dài nhất (để rút ngắn)."""
    best: tuple[int, int] | None = None
    best_len = -1
    for s, e in segs:
        start = max(s, earliest)
        length = e - start
        if length >= need:
            return (s, e)
        if length > best_len:
            best, best_len = (s, e), length
    return best


def schedule_day(day: DayPlan, n: int) -> tuple[DayPlan, ScheduledDay, list[ScheduleIssue]]:
    issues: list[ScheduleIssue] = []
    kept: list[Activity] = []
    items: list[ScheduledActivity] = []
    cursor: int | None = None
    last_kept_idx = -1  # chỉ số (trong day.activities gốc) của hoạt động được giữ gần nhất

    for idx, original in enumerate(day.activities):
        act = original
        prev = kept[-1] if kept else None
        # Nếu hoạt động liền trước đã bị loại, phương tiện ép cũ không còn ý nghĩa
        if act.arrive_mode is not None and last_kept_idx != idx - 1:
            act = replace(act, arrive_mode=None)

        win_start, _win_end = (to_minutes(t) for t in SESSION_WINDOWS[act.session])
        leg = _leg(prev, act, n) if prev is not None else None
        travel = leg.duration_min if leg else 0
        earliest = win_start if cursor is None else max(cursor + travel, win_start)

        need = act.place.avg_duration_mins
        segs = opening_segments(act.place.opening_hours, day.trip_date)
        seg = _pick_segment(segs, earliest, need) if segs else None

        if seg is None:
            if act.is_locked:
                start, end = earliest, earliest + need
                issues.append(
                    ScheduleIssue(
                        "LOCKED_HOURS_CONFLICT",
                        f"{act.place.name} có thể đóng cửa vào ngày này",
                        day.trip_date,
                        act.slot_id,
                    )
                )
            else:
                issues.append(
                    ScheduleIssue(
                        "OPENING_HOURS_CONFLICT_REMOVED",
                        f"Đã bỏ {act.place.name}: đóng cửa vào ngày này",
                        day.trip_date,
                        act.slot_id,
                    )
                )
                continue
        else:
            start = max(earliest, seg[0])
            end = start + need
            if end > seg[1]:
                available = seg[1] - start
                if available >= min(need, MIN_SHORTENED_MINS):
                    end = seg[1]
                    issues.append(
                        ScheduleIssue(
                            "DURATION_SHORTENED",
                            f"Rút ngắn {act.place.name} còn {available} phút do giờ đóng cửa",
                            day.trip_date,
                            act.slot_id,
                        )
                    )
                elif act.is_locked:
                    issues.append(
                        ScheduleIssue(
                            "LOCKED_HOURS_CONFLICT",
                            f"{act.place.name} sẽ đóng cửa trước khi kết thúc",
                            day.trip_date,
                            act.slot_id,
                        )
                    )
                else:
                    issues.append(
                        ScheduleIssue(
                            "OPENING_HOURS_CONFLICT_REMOVED",
                            f"Đã bỏ {act.place.name}: không còn đủ giờ mở cửa",
                            day.trip_date,
                            act.slot_id,
                        )
                    )
                    continue

        if start >= LATEST_START_MIN and not act.is_locked:
            issues.append(
                ScheduleIssue(
                    "DAY_OVERFLOW_TRIMMED",
                    f"Đã bỏ {act.place.name}: quá muộn trong ngày",
                    day.trip_date,
                    act.slot_id,
                )
            )
            continue

        kept.append(act)
        items.append(ScheduledActivity(act, start, end, leg))
        cursor = end
        last_kept_idx = idx

    return DayPlan(day.trip_date, kept), ScheduledDay(day.trip_date, items), issues


def schedule_plan(plan: TripPlan) -> ScheduleResult:
    new_days: list[DayPlan] = []
    sched: list[ScheduledDay] = []
    issues: list[ScheduleIssue] = []
    for day in plan.days:
        d, s, i = schedule_day(day, plan.num_travelers)
        new_days.append(d)
        sched.append(s)
        issues.extend(i)
    new_plan = TripPlan(
        num_travelers=plan.num_travelers, days=new_days, fixed_costs_vnd=plan.fixed_costs_vnd
    )
    return ScheduleResult(plan=new_plan, days=sched, issues=issues)
