"""Optimizer service — toán học thuần (KHÔNG I/O, KHÔNG gọi AI), deterministic.

Gồm:
  * road_distance_km      : Haversine × 1.3 (hệ số đường bộ, bất biến PROJECT_SPEC 2.2).
  * estimate_transit      : chọn phương tiện, thời gian, cước cho CẢ NHÓM.
  * build_session_clusters: mỗi buổi 1 điểm tham quan neo + quán ăn/cafe trong bán kính 3.5 km
                            (tự nới 6.0 km nếu < 3 ứng viên).
  * draft_plan_from_clusters / compute_plan_cost: dựng lịch trình nháp & tính chi phí.
  * rebalance_budget      : vòng lặp hạ bậc chi phí 3 cấp, không bao giờ đụng hoạt động is_locked.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from enum import StrEnum

from app.core import pricing
from app.core.constants import (
    CLUSTER_EXPANDED_RADIUS_KM,
    CLUSTER_MIN_SATELLITES,
    CLUSTER_RADIUS_KM,
    REBALANCE_ATTRACTION_SWAP_RADIUS_KM,
    REBALANCE_FOOD_SWAP_RADIUS_KM,
    REBALANCE_TAXI_TO_MOTORBIKE_MAX_KM,
    ROUTE_FACTOR,
    SESSION_AFFINITY,
    SESSION_ORDER,
    SessionName,
)
from app.schemas.place import Place
from app.utils.geo import haversine_km
from app.utils.money import round_up_to_1000

WindowKey = tuple[date, SessionName]
CandidatePool = Mapping[WindowKey, Sequence[Place]]

FOOD_CATEGORIES = frozenset({"RESTAURANT", "CAFE"})
EXPENSIVE_TIERS = frozenset({"MODERATE", "LUXURY"})
ANCHOR_CATEGORIES: dict[SessionName, frozenset[str]] = {
    "MORNING": frozenset({"ATTRACTION"}),
    "AFTERNOON": frozenset({"ATTRACTION"}),
    "EVENING": frozenset({"ATTRACTION", "NIGHTLIFE"}),
}
# Loại quán ưu tiên gắn sau điểm neo: sáng -> ăn trưa, chiều -> cafe, tối -> ăn tối
SATELLITE_PREFERENCE: dict[SessionName, str] = {
    "MORNING": "RESTAURANT",
    "AFTERNOON": "CAFE",
    "EVENING": "RESTAURANT",
}


def _session_index(session: SessionName) -> int:
    return SESSION_ORDER.index(session)


# =============================================================================
# 1. Khoảng cách & di chuyển
# =============================================================================
def road_distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Khoảng cách đường bộ ước tính = Haversine × 1.3, làm tròn 2 chữ số."""
    return round(haversine_km(lat1, lng1, lat2, lng2) * ROUTE_FACTOR, 2)


def place_distance_km(a: Place, b: Place) -> float:
    return road_distance_km(a.lat, a.lng, b.lat, b.lng)


class TransitMode(StrEnum):
    WALK = "WALK"
    MOTORBIKE = "MOTORBIKE"
    TAXI = "TAXI"


@dataclass(frozen=True, slots=True)
class TransitEstimate:
    mode: TransitMode
    distance_km: float
    duration_min: int
    vehicles: int
    cost_vnd: int  # tổng cho CẢ NHÓM, làm tròn lên 1.000đ


def _travel_minutes(mode: TransitMode, distance_km: float) -> int:
    if distance_km <= 0:
        return 0
    ride = math.ceil(distance_km / pricing.SPEED_KMH[mode.value] * 60)
    return ride + pricing.PICKUP_BUFFER_MIN[mode.value]


def auto_transit_mode(distance_km: float, num_travelers: int) -> TransitMode:
    if distance_km <= pricing.WALK_MAX_KM:
        return TransitMode.WALK
    if distance_km <= pricing.MOTORBIKE_MAX_KM and num_travelers <= pricing.MOTORBIKE_MAX_TRAVELERS:
        return TransitMode.MOTORBIKE
    return TransitMode.TAXI


def estimate_transit(
    distance_km: float,
    num_travelers: int,
    mode: TransitMode | str | None = None,
) -> TransitEstimate:
    """Ước tính phương tiện, thời gian (phút) và cước (VND) cho cả nhóm.

    Tự chọn (mode=None):  ≤ 0.8 km WALK · ≤ 3 km & nhóm ≤ 2 MOTORBIKE · còn lại TAXI.
    Có thể ép `mode` (dùng khi hạ bậc ngân sách); MOTORBIKE chỉ hợp lệ cho nhóm ≤ 2 người.
    """
    if distance_km < 0:
        raise ValueError("distance_km phải ≥ 0")
    if num_travelers < 1:
        raise ValueError("num_travelers phải ≥ 1")

    chosen = (
        TransitMode(mode) if mode is not None else auto_transit_mode(distance_km, num_travelers)
    )
    d = round(distance_km, 2)

    if chosen is TransitMode.WALK:
        vehicles, cost = 0, 0
    elif chosen is TransitMode.MOTORBIKE:
        if num_travelers > pricing.MOTORBIKE_MAX_TRAVELERS:
            raise ValueError(
                f"MOTORBIKE chỉ áp dụng cho nhóm ≤ {pricing.MOTORBIKE_MAX_TRAVELERS} người"
            )
        vehicles = num_travelers  # xe ôm công nghệ: 1 khách / xe
        cost = round_up_to_1000(vehicles * pricing.MOTORBIKE_FARE.price(d))
    else:
        fleet = pricing.taxi_fleet(num_travelers)
        vehicles = len(fleet)
        cost = round_up_to_1000(sum(f.price(d) for f in fleet))

    return TransitEstimate(
        mode=chosen,
        distance_km=d,
        duration_min=_travel_minutes(chosen, d),
        vehicles=vehicles,
        cost_vnd=cost,
    )


# =============================================================================
# 2. Gom cụm theo buổi
# =============================================================================
@dataclass(frozen=True, slots=True)
class Satellite:
    place: Place
    distance_km: float  # tới điểm neo


@dataclass(frozen=True, slots=True)
class SessionCluster:
    trip_date: date
    session: SessionName
    anchor: Place | None
    satellites: tuple[Satellite, ...]
    radius_km: float
    expanded: bool

    @property
    def key(self) -> WindowKey:
        return (self.trip_date, self.session)


def _anchor_rank(place: Place, session: SessionName) -> tuple[int, float, str]:
    affinity = 1 if SESSION_AFFINITY[session].intersection(place.best_sessions) else 0
    rating = place.rating if place.rating is not None else 0.0
    return (-affinity, -rating, place.name)


def build_session_clusters(
    candidates: CandidatePool,
    *,
    base_radius_km: float = CLUSTER_RADIUS_KM,
    expanded_radius_km: float = CLUSTER_EXPANDED_RADIUS_KM,
    min_satellites: int = CLUSTER_MIN_SATELLITES,
    exclude_place_ids: Iterable[str] = (),
    max_anchor_cost_per_person: int | None = None,
    continuity_km: float | None = None,
) -> list[SessionCluster]:
    """Mỗi (ngày, buổi): chọn 1 điểm neo + gom quán ăn/cafe quanh nó.

    * Điểm neo: ATTRACTION (buổi tối nhận thêm NIGHTLIFE), ưu tiên hợp buổi (`best_sessions`)
      rồi rating; KHÔNG dùng lại điểm neo trong cả chuyến.
    * `max_anchor_cost_per_person` (tùy chọn): bỏ điểm neo đắt hơn mức trần nếu còn lựa chọn khác.
    * `continuity_km` (tùy chọn): trong cùng ngày, ưu tiên điểm neo cách điểm neo buổi trước
      ≤ `continuity_km` (tránh chạy qua lại xa).
    * Vệ tinh: RESTAURANT/CAFE khả dụng trong cùng buổi, khoảng cách đường bộ ≤ 3.5 km;
      nếu < `min_satellites` ứng viên thì nới bán kính lên 6.0 km.
    """
    used: set[str] = set(exclude_place_ids)
    clusters: list[SessionCluster] = []
    prev_anchor: dict[date, Place] = {}
    for key in sorted(candidates, key=lambda k: (k[0], _session_index(k[1]))):
        trip_date, session = key
        pool = candidates[key]

        options = [p for p in pool if p.category in ANCHOR_CATEGORIES[session] and p.id not in used]
        if max_anchor_cost_per_person is not None:
            affordable = [
                p for p in options if p.avg_cost_per_person_vnd <= max_anchor_cost_per_person
            ]
            options = affordable or options
        prev = prev_anchor.get(trip_date)

        def rank(
            p: Place, prev: Place | None = prev, session: SessionName = session
        ) -> tuple[int, int, float, str]:
            far = 0
            if continuity_km is not None and prev is not None:
                far = 1 if place_distance_km(prev, p) > continuity_km else 0
            return (far, *_anchor_rank(p, session))

        anchors = sorted(options, key=rank)
        if not anchors:
            clusters.append(SessionCluster(trip_date, session, None, (), base_radius_km, False))
            continue
        anchor = anchors[0]
        used.add(anchor.id)
        prev_anchor[trip_date] = anchor

        food = [
            Satellite(p, place_distance_km(anchor, p))
            for p in pool
            if p.category in FOOD_CATEGORIES and p.id != anchor.id
        ]
        radius, expanded = base_radius_km, False
        within = [s for s in food if s.distance_km <= radius]
        if len(within) < min_satellites:
            radius, expanded = expanded_radius_km, True
            within = [s for s in food if s.distance_km <= radius]
        within.sort(key=lambda s: (s.distance_km, -(s.place.rating or 0.0), s.place.name))
        clusters.append(SessionCluster(trip_date, session, anchor, tuple(within), radius, expanded))
    return clusters


# =============================================================================
# 3. Lịch trình nháp & chi phí
# =============================================================================
@dataclass(slots=True)
class Activity:
    place: Place
    trip_date: date
    session: SessionName
    is_locked: bool = False
    # Ép phương tiện cho chặng ĐI TỚI hoạt động này (None = tự chọn theo quy tắc)
    arrive_mode: TransitMode | None = None
    # Định danh ổn định của "ô" lịch trình (giữ nguyên qua recalculate / đổi địa điểm)
    slot_id: str = ""


@dataclass(slots=True)
class DayPlan:
    trip_date: date
    activities: list[Activity] = field(default_factory=list)


@dataclass(slots=True)
class TripPlan:
    num_travelers: int
    days: list[DayPlan] = field(default_factory=list)
    fixed_costs_vnd: int = 0  # VD lưu trú — không bị hạ bậc

    def place_ids(self) -> set[str]:
        return {a.place.id for d in self.days for a in d.activities}


@dataclass(frozen=True, slots=True)
class CostBreakdown:
    activities_vnd: int
    transit_vnd: int
    fixed_vnd: int

    @property
    def total_vnd(self) -> int:
        return self.activities_vnd + self.transit_vnd + self.fixed_vnd


def clone_plan(plan: TripPlan) -> TripPlan:
    """Sao chép cấu trúc (Place là bất biến nên dùng chung tham chiếu)."""
    return TripPlan(
        num_travelers=plan.num_travelers,
        fixed_costs_vnd=plan.fixed_costs_vnd,
        days=[DayPlan(d.trip_date, [replace(a) for a in d.activities]) for d in plan.days],
    )


def compute_day_legs(day: DayPlan, num_travelers: int) -> list[TransitEstimate]:
    """Chặng di chuyển giữa các hoạt động liên tiếp trong ngày (len = số hoạt động − 1)."""
    legs: list[TransitEstimate] = []
    for prev, cur in zip(day.activities, day.activities[1:], strict=False):
        mode = cur.arrive_mode
        if mode is TransitMode.MOTORBIKE and num_travelers > pricing.MOTORBIKE_MAX_TRAVELERS:
            mode = None  # ép không hợp lệ -> bỏ qua
        legs.append(estimate_transit(place_distance_km(prev.place, cur.place), num_travelers, mode))
    return legs


def compute_plan_cost(plan: TripPlan) -> CostBreakdown:
    n = plan.num_travelers
    activities = sum(a.place.avg_cost_per_person_vnd * n for d in plan.days for a in d.activities)
    transit = sum(leg.cost_vnd for d in plan.days for leg in compute_day_legs(d, n))
    return CostBreakdown(
        activities_vnd=activities, transit_vnd=transit, fixed_vnd=plan.fixed_costs_vnd
    )


def draft_plan_from_clusters(
    clusters: Sequence[SessionCluster], num_travelers: int, *, fixed_costs_vnd: int = 0
) -> TripPlan:
    """Lịch trình nháp deterministic (cũng là fallback khi AI lỗi):
    mỗi buổi = điểm neo + 1 quán gần nhất đúng loại (trưa/cafe/tối), không lặp địa điểm."""
    plan = TripPlan(num_travelers=num_travelers, fixed_costs_vnd=fixed_costs_vnd)
    days: dict[date, DayPlan] = {}
    used: set[str] = set()
    for c in sorted(clusters, key=lambda c: (c.trip_date, _session_index(c.session))):
        day = days.setdefault(c.trip_date, DayPlan(c.trip_date))
        if c.anchor is None:
            continue
        day.activities.append(Activity(c.anchor, c.trip_date, c.session))
        used.add(c.anchor.id)
        wanted = SATELLITE_PREFERENCE[c.session]
        pick = next(
            (
                s.place
                for s in c.satellites
                if s.place.category == wanted and s.place.id not in used
            ),
            None,
        )
        if pick is not None:
            day.activities.append(Activity(pick, c.trip_date, c.session))
            used.add(pick.id)
    plan.days = [days[d] for d in sorted(days)]
    return plan


# =============================================================================
# 4. Hạ bậc ngân sách
# =============================================================================
@dataclass(frozen=True, slots=True)
class RebalanceStep:
    level: int  # 1: quán ăn/cafe → BUDGET · 2: taxi → xe máy · 3: tham quan thu phí → FREE
    action: str
    trip_date: date
    session: SessionName
    before: str
    after: str
    saving_vnd: int


@dataclass(frozen=True, slots=True)
class RebalanceResult:
    plan: TripPlan
    budget_target_vnd: int
    total_before_vnd: int
    total_after_vnd: int
    steps: tuple[RebalanceStep, ...]

    @property
    def within_budget(self) -> bool:
        return self.total_after_vnd <= self.budget_target_vnd


@dataclass(frozen=True, slots=True)
class _Move:
    level: int
    action: str
    day_idx: int
    act_idx: int
    new_place: Place | None = None
    new_mode: TransitMode | None = None
    before: str = ""
    after: str = ""


def _apply_move(plan: TripPlan, move: _Move) -> TripPlan:
    new = clone_plan(plan)
    acts = new.days[move.day_idx].activities
    act = acts[move.act_idx]
    if act.is_locked and move.new_place is not None:  # phòng thủ: không bao giờ đổi điểm bị khóa
        raise RuntimeError("Không được thay thế hoạt động is_locked")
    if move.new_place is not None:
        act.place = move.new_place
        # Hình học thay đổi -> bỏ ép phương tiện của 2 chặng kề
        act.arrive_mode = None
        if move.act_idx + 1 < len(acts):
            acts[move.act_idx + 1].arrive_mode = None
    if move.new_mode is not None:
        act.arrive_mode = move.new_mode
    return new


def _swap_moves(
    plan: TripPlan,
    candidates: CandidatePool,
    *,
    level: int,
    action: str,
    source_ok: Callable[[Activity], bool],
    target_ok: Callable[[Place, Place], bool],
    radius_km: float,
) -> list[_Move]:
    used = plan.place_ids()
    moves: list[_Move] = []
    for di, day in enumerate(plan.days):
        for ai, act in enumerate(day.activities):
            if act.is_locked or not source_ok(act):
                continue
            pool = candidates.get((day.trip_date, act.session), ())
            options = sorted(
                (
                    (place_distance_km(act.place, p), p)
                    for p in pool
                    if p.id not in used and target_ok(act.place, p)
                ),
                key=lambda t: (t[0], -(t[1].rating or 0.0), t[1].name),
            )
            for dist, p in options:
                if dist <= radius_km:
                    moves.append(
                        _Move(
                            level, action, di, ai, new_place=p, before=act.place.name, after=p.name
                        )
                    )
    return moves


def _level1_moves(plan: TripPlan, candidates: CandidatePool, radius_km: float) -> list[_Move]:
    """Cấp 1: quán ăn/cafe MODERATE/LUXURY → cùng loại, tier BUDGET, cách ≤ 1.5 km."""
    return _swap_moves(
        plan,
        candidates,
        level=1,
        action="SWAP_FOOD_TO_BUDGET",
        radius_km=radius_km,
        source_ok=lambda a: (
            a.place.category in FOOD_CATEGORIES and a.place.cost_tier in EXPENSIVE_TIERS
        ),
        target_ok=lambda old, p: p.category == old.category and p.cost_tier == "BUDGET",
    )


def _level2_moves(plan: TripPlan, max_km: float) -> list[_Move]:
    """Cấp 2: chặng TAXI ≤ 3.5 km → MOTORBIKE (chỉ nhóm ≤ 2 người)."""
    n = plan.num_travelers
    if n > pricing.MOTORBIKE_MAX_TRAVELERS:
        return []
    moves: list[_Move] = []
    for di, day in enumerate(plan.days):
        for li, leg in enumerate(compute_day_legs(day, n)):
            if leg.mode is TransitMode.TAXI and leg.distance_km <= max_km:
                target = day.activities[li + 1]
                moves.append(
                    _Move(
                        2,
                        "TAXI_TO_MOTORBIKE",
                        di,
                        li + 1,
                        new_mode=TransitMode.MOTORBIKE,
                        before=f"TAXI {leg.distance_km} km → {target.place.name}",
                        after=f"MOTORBIKE {leg.distance_km} km → {target.place.name}",
                    )
                )
    return moves


def _level3_moves(plan: TripPlan, candidates: CandidatePool, radius_km: float) -> list[_Move]:
    """Cấp 3: điểm tham quan thu phí → ATTRACTION miễn phí cùng cụm (cùng buổi, ≤ 3.5 km)."""
    return _swap_moves(
        plan,
        candidates,
        level=3,
        action="SWAP_ATTRACTION_TO_FREE",
        radius_km=radius_km,
        source_ok=lambda a: (
            a.place.category == "ATTRACTION" and a.place.avg_cost_per_person_vnd > 0
        ),
        target_ok=lambda old, p: p.category == "ATTRACTION" and p.avg_cost_per_person_vnd == 0,
    )


def rebalance_budget(
    plan: TripPlan,
    budget_target_vnd: int,
    candidates: CandidatePool,
    *,
    food_swap_radius_km: float = REBALANCE_FOOD_SWAP_RADIUS_KM,
    taxi_to_motorbike_max_km: float = REBALANCE_TAXI_TO_MOTORBIKE_MAX_KM,
    attraction_swap_radius_km: float = REBALANCE_ATTRACTION_SWAP_RADIUS_KM,
    max_steps: int = 200,
) -> RebalanceResult:
    """Vòng lặp hạ bậc chi phí cho tới khi tổng ≤ ngân sách hoặc hết phương án.

    * Thứ tự: Cấp 1 → Cấp 2 → Cấp 3; mỗi bước chọn phương án TIẾT KIỆM NHIỀU NHẤT trong cấp
      hiện tại (tính lại toàn bộ chi phí, kể cả chặng di chuyển bị ảnh hưởng).
    * Dừng NGAY khi tổng ≤ ngân sách (không hạ bậc thừa).
    * Sau một lượt đủ 3 cấp mà vẫn vượt và có thay đổi, lặp lại từ Cấp 1
      (VD đổi điểm tham quan có thể làm xuất hiện chặng taxi mới hạ được).
    * Hoạt động `is_locked = True` KHÔNG BAO GIỜ bị thay thế (chặng di chuyển tới nó vẫn có thể đổi
      phương tiện vì không làm thay đổi hoạt động).
    * Không thay đổi `plan` đầu vào.
    """
    if budget_target_vnd <= 0:
        raise ValueError("budget_target_vnd phải > 0")

    current = clone_plan(plan)
    total_before = compute_plan_cost(current).total_vnd
    total = total_before
    steps: list[RebalanceStep] = []

    generators: tuple[tuple[int, Callable[[TripPlan], list[_Move]]], ...] = (
        (1, lambda p: _level1_moves(p, candidates, food_swap_radius_km)),
        (2, lambda p: _level2_moves(p, taxi_to_motorbike_max_km)),
        (3, lambda p: _level3_moves(p, candidates, attraction_swap_radius_km)),
    )

    progressed = True
    while total > budget_target_vnd and progressed and len(steps) < max_steps:
        progressed = False
        for _level, gen in generators:
            while total > budget_target_vnd and len(steps) < max_steps:
                best: tuple[int, _Move, TripPlan, int] | None = None
                for move in gen(current):
                    trial = _apply_move(current, move)
                    trial_total = compute_plan_cost(trial).total_vnd
                    saving = total - trial_total
                    if saving > 0 and (best is None or saving > best[0]):
                        best = (saving, move, trial, trial_total)
                if best is None:
                    break
                saving, move, current, total = best
                act = current.days[move.day_idx].activities[move.act_idx]
                steps.append(
                    RebalanceStep(
                        level=move.level,
                        action=move.action,
                        trip_date=act.trip_date,
                        session=act.session,
                        before=move.before,
                        after=move.after,
                        saving_vnd=saving,
                    )
                )
                progressed = True
            if total <= budget_target_vnd:
                break

    return RebalanceResult(
        plan=current,
        budget_target_vnd=budget_target_vnd,
        total_before_vnd=total_before,
        total_after_vnd=total,
        steps=tuple(steps),
    )
