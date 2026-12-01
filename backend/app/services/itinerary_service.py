"""Itinerary service — điều phối: thời tiết → lọc cứng → AI → hậu kiểm → lưu / đọc / tính lại.

Router chỉ gọi service này; service không biết gì về HTTP (trừ AppError chuẩn hóa mã lỗi).
"""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.engine import RowMapping
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.constants import TIMEZONE
from app.core.errors import AppError, not_found
from app.core.pricing import PRICING_VERSION
from app.repositories.destination_repo import DestinationRepository
from app.repositories.itinerary_repo import ItineraryRecord, ItineraryRepository
from app.repositories.place_repo import PlaceRepository
from app.schemas.itinerary import (
    ActivityOut,
    AlternativeOut,
    AlternativesResponse,
    CostBreakdownOut,
    DayOut,
    DestinationOut,
    DestinationRef,
    ItineraryGenerateRequest,
    ItineraryResponse,
    PlanWarning,
    RecalculateRequest,
    TransitFromPrev,
    TripSummary,
    maps_url,
    weekday_vi,
)
from app.schemas.place import Place, SessionWindow
from app.schemas.weather import DailyWeather, SessionWeather
from app.services.ai_planner_service import (
    PROMPT_VERSION,
    AIPlannerService,
    LockedSlot,
    PlanningContext,
    PlanOutcome,
    fallback_reason,
)
from app.services.optimizer_service import ANCHOR_CATEGORIES, FOOD_CATEGORIES, road_distance_km
from app.services.place_filter_service import PlaceFilterService, build_session_windows
from app.services.share_code import (
    generate_owner_token,
    generate_share_code,
    hash_token,
    verify_token,
)
from app.services.weather_service import CacheBackend, WeatherService
from app.utils.time_utils import minutes_to_hhmm

logger = logging.getLogger(__name__)

DESTINATIONS_CACHE_KEY = "destinations:v1"
DESTINATIONS_CACHE_TTL_S = 24 * 3600
SHARE_CODE_MAX_TRIES = 8

WEATHER_WARNING_MESSAGES = {
    "WEATHER_UNAVAILABLE": (
        "Chưa có dự báo thời tiết cho một số ngày (quá 16 ngày tới) — chưa lọc theo mưa"
    ),
    "WEATHER_API_ERROR": "Không lấy được dự báo thời tiết — lịch trình chưa tính đến mưa",
}


def _itinerary_cache_key(code: str) -> str:
    return f"itinerary:{code}"


def budget_status_for(total: int, budget: int) -> str:
    if total <= budget:
        return "WITHIN"
    if total <= budget * 1.05:
        return "TIGHT"
    return "OVER"


def _as_json_obj(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str | bytes) else value


class ItineraryService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        cache: CacheBackend | None,
        weather: WeatherService,
        planner: AIPlannerService,
        settings: Settings,
    ) -> None:
        self._session = session
        self._cache = cache
        self._weather = weather
        self._planner = planner
        self._settings = settings
        self._destinations = DestinationRepository(session)
        self._itineraries = ItineraryRepository(session)
        self._places = PlaceRepository(session)

    # ======================================================================= cache
    async def _cache_get(self, key: str) -> str | None:
        if self._cache is None:
            return None
        try:
            raw = await self._cache.get(key)
            return raw if isinstance(raw, str) else None
        except Exception as exc:  # noqa: BLE001 - fail-open
            logger.warning("Redis GET lỗi %s: %s", key, exc)
            return None

    async def _cache_set(self, key: str, value: str, ttl: int) -> None:
        if self._cache is None:
            return
        try:
            await self._cache.set(key, value, ex=ttl)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Redis SET lỗi %s: %s", key, exc)

    async def _cache_delete(self, key: str) -> None:
        delete = getattr(self._cache, "delete", None)
        if delete is None:
            return
        try:
            await delete(key)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Redis DEL lỗi %s: %s", key, exc)

    # ================================================================ destinations
    async def list_destinations(self) -> list[DestinationOut]:
        cached = await self._cache_get(DESTINATIONS_CACHE_KEY)
        if cached:
            try:
                return [DestinationOut.model_validate(x) for x in json.loads(cached)]
            except ValueError:
                pass
        rows = await self._destinations.list_active()
        out = [
            DestinationOut(
                slug=r["slug"],
                name=r["name"],
                center_lat=float(r["center_lat"]),
                center_lng=float(r["center_lng"]),
                default_daily_transit_vnd=int(r["default_daily_transit_vnd"]),
                place_count=int(r["place_count"]),
            )
            for r in rows
        ]
        await self._cache_set(
            DESTINATIONS_CACHE_KEY,
            json.dumps([o.model_dump() for o in out], ensure_ascii=False),
            DESTINATIONS_CACHE_TTL_S,
        )
        return out

    async def _destination_by_slug(self, slug: str) -> RowMapping:
        row = await self._destinations.get_by_slug(slug)
        if row is None:
            raise not_found("DESTINATION_NOT_SUPPORTED", f"Chưa hỗ trợ điểm đến '{slug}'")
        return row

    # ===================================================================== context
    async def _build_context(
        self,
        dest: RowMapping,
        *,
        start_date: date,
        end_date: date,
        num_travelers: int,
        travel_group_type: str,
        budget_target_vnd: int,
        pace: str,
        accommodation_per_room_night_vnd: int,
    ) -> tuple[PlanningContext, dict[str, Place]]:
        forecast = await self._weather.get_forecast(
            destination_slug=dest["slug"],
            lat=float(dest["center_lat"]),
            lng=float(dest["center_lng"]),
            start_date=start_date,
            end_date=end_date,
        )
        windows = build_session_windows(forecast)
        sql_pools = await PlaceFilterService(self._session).find_available(
            dest["slug"], windows, travel_group_type
        )
        by_id = {p.id: p for p in await self._places.load_places_with_hours(dest["slug"])}
        # Lấy Place đầy đủ (có giờ mở cửa) theo đúng thứ tự ưu tiên của SQL
        pools = {k: [by_id[p.id] for p in v if p.id in by_id] for k, v in sql_pools.items()}
        ctx = PlanningContext(
            destination_slug=dest["slug"],
            destination_name=dest["name"],
            start_date=start_date,
            end_date=end_date,
            num_travelers=num_travelers,
            travel_group_type=travel_group_type,
            budget_target_vnd=budget_target_vnd,
            pace=pace,  # type: ignore[arg-type]
            accommodation_per_room_night_vnd=accommodation_per_room_night_vnd,
            forecast=forecast,
            windows=windows,
            pools=pools,
        )
        return ctx, by_id

    @staticmethod
    def _check_feasibility(ctx: PlanningContext, by_id: dict[str, Place]) -> None:
        if not any(p.category in ANCHOR_CATEGORIES[k[1]] for k, v in ctx.pools.items() for p in v):
            raise AppError(
                "INSUFFICIENT_PLACES",
                "Không đủ địa điểm phù hợp cho chuyến đi này (giờ mở cửa/thời tiết/nhóm)",
                422,
            )
        meal_costs = [
            p.avg_cost_per_person_vnd
            for p in by_id.values()
            if p.category == "RESTAURANT" and p.avg_cost_per_person_vnd > 0
        ]
        cheapest_meal = min(meal_costs) if meal_costs else 0
        floor = ctx.fixed_costs_vnd + ctx.num_days * 2 * cheapest_meal * ctx.num_travelers
        if ctx.budget_target_vnd < floor:
            raise AppError(
                "BUDGET_TOO_LOW",
                f"Ngân sách tối thiểu cho chuyến đi này là {floor:,}đ".replace(",", "."),
                422,
                details={"min_budget_vnd": floor},
            )

    # ==================================================================== assemble
    def _weather_warnings(self, ctx: PlanningContext) -> list[PlanWarning]:
        return [
            PlanWarning(code=w, message=WEATHER_WARNING_MESSAGES.get(w, w))
            for w in ctx.forecast.warnings
        ]

    def _assemble(
        self,
        ctx: PlanningContext,
        outcome: PlanOutcome,
        *,
        share_code: str,
        created_at: datetime,
        updated_at: datetime | None = None,
        owner_token: str | None = None,
        forked_from: str | None = None,
        extra_warnings: Sequence[PlanWarning] = (),
    ) -> ItineraryResponse:
        n = ctx.num_travelers
        wx = {d.date: d for d in ctx.forecast.days}
        # Ô được giữ tạm thời (không phải người dùng khóa) -> hiển thị is_locked = False
        kept_only = {ls.slot_id for ls in ctx.locked if not ls.user_locked}
        food_total = tickets_total = 0
        days: list[DayOut] = []
        for i, sday in enumerate(outcome.schedule.days, start=1):
            acts: list[ActivityOut] = []
            act_total = transit_total = 0
            for order, item in enumerate(sday.items, start=1):
                a, p = item.activity, item.activity.place
                rp = outcome.reasons.get(a.slot_id)
                reason = rp[1] if rp is not None and rp[0] == p.id else fallback_reason(p)
                cost_total = p.avg_cost_per_person_vnd * n
                transit = None
                if item.transit is not None:
                    t = item.transit
                    transit = TransitFromPrev(
                        mode=t.mode.value,
                        distance_km=t.distance_km,
                        duration_mins=t.duration_min,
                        vehicles=t.vehicles,
                        cost_vnd=t.cost_vnd,
                    )
                    transit_total += t.cost_vnd
                act_total += cost_total
                if p.category in FOOD_CATEGORIES:
                    food_total += cost_total
                else:
                    tickets_total += cost_total
                acts.append(
                    ActivityOut(
                        slot_id=a.slot_id,
                        order=order,
                        session=a.session,
                        start_time=minutes_to_hhmm(item.start_min),
                        end_time=minutes_to_hhmm(item.end_min),
                        duration_mins=item.duration_mins,
                        place_id=p.id,
                        name=p.name,
                        category=p.category,
                        weather_tag=p.weather_tag,
                        is_indoor=p.is_indoor,
                        lat=p.lat,
                        lng=p.lng,
                        address=p.address,
                        rating=p.rating,
                        cost_tier=p.cost_tier,
                        cost_per_person_vnd=p.avg_cost_per_person_vnd,
                        cost_total_vnd=cost_total,
                        reason_to_visit=reason,
                        is_locked=a.is_locked and a.slot_id not in kept_only,
                        maps_url=maps_url(p.lat, p.lng),
                        transit_from_prev=transit,
                    )
                )
            day_wx = wx.get(sday.trip_date) or DailyWeather(
                date=sday.trip_date,
                status="UNAVAILABLE",
                sessions=[
                    SessionWeather(session=w.session, start=w.start, end=w.end)
                    for w in ctx.windows
                    if w.trip_date == sday.trip_date
                ],
            )
            days.append(
                DayOut(
                    day_index=i,
                    date=sday.trip_date,
                    weekday=weekday_vi(sday.trip_date),
                    theme=outcome.themes.get(sday.trip_date, ""),
                    weather_forecast=day_wx,
                    activities=acts,
                    activities_total_vnd=act_total,
                    transit_total_vnd=transit_total,
                    day_total_vnd=act_total + transit_total,
                )
            )

        cost = outcome.cost
        total = cost.total_vnd
        # Bất biến hậu kiểm: Σ ngày + lưu trú == tổng
        if sum(d.day_total_vnd for d in days) + cost.fixed_vnd != total:
            raise RuntimeError("Lệch tổng chi phí giữa các ngày và tổng chuyến đi")
        if food_total + tickets_total != cost.activities_vnd:
            raise RuntimeError("Lệch phân bổ ăn uống / vé tham quan")

        summary = TripSummary(
            destination=DestinationRef(slug=ctx.destination_slug, name=ctx.destination_name),
            start_date=ctx.start_date,
            end_date=ctx.end_date,
            num_days=ctx.num_days,
            num_travelers=n,
            travel_group_type=ctx.travel_group_type,  # type: ignore[arg-type]
            pace=ctx.pace,
            accommodation_per_room_night_vnd=ctx.accommodation_per_room_night_vnd,
            budget_target_vnd=ctx.budget_target_vnd,
            estimated_total_vnd=total,
            per_person_vnd=math.ceil(total / n),
            remaining_vnd=ctx.budget_target_vnd - total,
            budget_status=budget_status_for(total, ctx.budget_target_vnd),  # type: ignore[arg-type]
            cost_breakdown=CostBreakdownOut(
                activities_vnd=cost.activities_vnd,
                food_vnd=food_total,
                tickets_vnd=tickets_total,
                transit_vnd=cost.transit_vnd,
                accommodation_vnd=cost.fixed_vnd,
                total_vnd=total,
            ),
            generated_by=outcome.generated_by,  # type: ignore[arg-type]
            model_name=outcome.model_name,
            prompt_version=PROMPT_VERSION,
            pricing_version=PRICING_VERSION,
            general_tips=outcome.general_tips,
        )
        return ItineraryResponse(
            share_code=share_code,
            share_url=f"{self._settings.public_web_base_url.rstrip('/')}/trip/{share_code}",
            owner_token=owner_token,
            forked_from=forked_from,
            trip_summary=summary,
            days=days,
            budget_adjustments=outcome.adjustments,
            warnings=[*self._weather_warnings(ctx), *extra_warnings, *outcome.warnings],
            created_at=created_at,
            updated_at=updated_at,
        )

    # ==================================================================== persist
    async def _insert_new(
        self,
        ctx: PlanningContext,
        dest_id: str,
        outcome: PlanOutcome,
        *,
        forked_from: str | None = None,
        extra_warnings: Sequence[PlanWarning] = (),
    ) -> ItineraryResponse:
        token = generate_owner_token()
        now = datetime.now(ZoneInfo(TIMEZONE))
        for _ in range(SHARE_CODE_MAX_TRIES):
            code = generate_share_code()
            resp = self._assemble(
                ctx,
                outcome,
                share_code=code,
                created_at=now,
                forked_from=forked_from,
                extra_warnings=extra_warnings,
            )
            row = await self._itineraries.insert(
                ItineraryRecord(
                    share_code=code,
                    owner_token_hash=hash_token(token),
                    destination_id=dest_id,
                    start_date=ctx.start_date,
                    end_date=ctx.end_date,
                    num_travelers=ctx.num_travelers,
                    travel_group_type=ctx.travel_group_type,
                    budget_target_vnd=ctx.budget_target_vnd,
                    estimated_total_vnd=resp.trip_summary.estimated_total_vnd,
                    weather_snapshot_json=ctx.forecast.model_dump_json(),
                    plan_data_json=resp.model_dump_json(exclude={"owner_token"}),
                    budget_status=resp.trip_summary.budget_status,
                    generated_by=outcome.generated_by,
                    ttl_days=self._settings.trip_ttl_days,
                )
            )
            if row is not None:
                await self._session.commit()
                return resp.model_copy(
                    update={"owner_token": token, "created_at": row["created_at"]}
                )
        raise AppError("SHARE_CODE_EXHAUSTED", "Không sinh được mã chia sẻ, vui lòng thử lại", 503)

    # ==================================================================== generate
    async def generate(self, req: ItineraryGenerateRequest) -> ItineraryResponse:
        dest = await self._destination_by_slug(req.destination_slug)
        ctx, by_id = await self._build_context(
            dest,
            start_date=req.start_date,
            end_date=req.end_date,
            num_travelers=req.num_travelers,
            travel_group_type=req.travel_group_type,
            budget_target_vnd=req.budget_target_vnd,
            pace=req.pace,
            accommodation_per_room_night_vnd=req.accommodation_per_room_night_vnd,
        )
        self._check_feasibility(ctx, by_id)
        outcome = await self._planner.plan(ctx, use_ai=True)
        return await self._insert_new(ctx, dest["id"], outcome)

    # ========================================================================= get
    @staticmethod
    def _normalize_code(code: str) -> str:
        return code.strip().lower()

    async def _load(self, share_code: str) -> tuple[RowMapping, ItineraryResponse]:
        code = self._normalize_code(share_code)
        row = await self._itineraries.get(code)
        if row is None:
            raise not_found(
                "ITINERARY_NOT_FOUND", "Không tìm thấy lịch trình hoặc lịch trình đã hết hạn"
            )
        stored = ItineraryResponse.model_validate(_as_json_obj(row["plan_data"]))
        stored = stored.model_copy(
            update={
                "share_code": row["share_code"],
                "owner_token": None,
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
        )
        return row, stored

    async def get(self, share_code: str) -> ItineraryResponse:
        code = self._normalize_code(share_code)
        cached = await self._cache_get(_itinerary_cache_key(code))
        if cached:
            try:
                return ItineraryResponse.model_validate_json(cached)
            except ValueError:
                pass
        _, stored = await self._load(code)
        await self._cache_set(
            _itinerary_cache_key(code),
            stored.model_dump_json(),
            self._settings.itinerary_cache_ttl_s,
        )
        return stored

    # ================================================================= recalculate
    async def recalculate(
        self, share_code: str, body: RecalculateRequest, owner_token: str | None
    ) -> ItineraryResponse:
        row, stored = await self._load(share_code)
        is_owner = verify_token(owner_token, row["owner_token_hash"])
        dest = await self._destinations.get_by_id(row["destination_id"])
        if dest is None:
            raise not_found("DESTINATION_NOT_SUPPORTED", "Điểm đến không còn được hỗ trợ")

        s = stored.trip_summary
        budget = body.budget_target_vnd or s.budget_target_vnd
        ctx, by_id = await self._build_context(
            dest,
            start_date=s.start_date,
            end_date=s.end_date,
            num_travelers=s.num_travelers,
            travel_group_type=s.travel_group_type,
            budget_target_vnd=budget,
            pace=s.pace,
            accommodation_per_room_night_vnd=s.accommodation_per_room_night_vnd,
        )

        # Bản đồ slot hiện có: slot_id -> (ngày, activity, vị trí trong buổi)
        slot_map: dict[str, tuple[date, ActivityOut, int]] = {}
        for day in stored.days:
            pos: dict[str, int] = {}
            for a in day.activities:
                slot_map[a.slot_id] = (day.date, a, pos.get(a.session, 0))
                pos[a.session] = pos.get(a.session, 0) + 1

        if body.locked_slot_ids is not None:
            unknown = [sid for sid in body.locked_slot_ids if sid not in slot_map]
            if unknown:
                raise AppError(
                    "SLOT_NOT_FOUND",
                    "slot_id không tồn tại trong lịch trình",
                    422,
                    {"slot_ids": unknown},
                )
            locked_ids = set(body.locked_slot_ids)
        else:
            locked_ids = {sid for sid, (_, a, _) in slot_map.items() if a.is_locked}

        replacements = {r.slot_id: r.place_id for r in body.replacements}
        unknown = [sid for sid in replacements if sid not in slot_map]
        if unknown:
            raise AppError(
                "SLOT_NOT_FOUND", "slot_id cần thay không tồn tại", 422, {"slot_ids": unknown}
            )
        locked_ids |= set(replacements)
        user_locked_ids = set(locked_ids)
        if body.keep_unlocked:  # giữ cả các ô chưa khóa (chỉ đổi đúng ô được thay)
            locked_ids = set(slot_map)

        extra: list[PlanWarning] = []
        locked: list[LockedSlot] = []
        used_places: set[str] = set()
        for sid in sorted(locked_ids, key=lambda x: (slot_map[x][0], slot_map[x][2])):
            d, a, order = slot_map[sid]
            pid = replacements.get(sid, a.place_id)
            place = by_id.get(pid)
            if place is None:
                if sid in replacements:
                    raise AppError(
                        "PLACE_NOT_FOUND",
                        "Địa điểm thay thế không tồn tại",
                        422,
                        {"slot_id": sid, "place_id": pid},
                    )
                extra.append(
                    PlanWarning(
                        code="LOCKED_PLACE_REMOVED",
                        slot_id=sid,
                        date=d,
                        message=f"{a.name} không còn hoạt động, đã bỏ khóa",
                    )
                )
                continue
            if sid in replacements and pid not in {p.id for p in ctx.pools.get((d, a.session), [])}:
                raise AppError(
                    "PLACE_NOT_AVAILABLE",
                    f"{place.name} không khả dụng buổi {a.session} ngày {d}",
                    422,
                    {"slot_id": sid, "place_id": pid},
                )
            if pid in used_places:
                raise AppError(
                    "DUPLICATE_LOCKED_PLACE",
                    f"{place.name} bị khóa ở nhiều ô",
                    422,
                    {"slot_id": sid, "place_id": pid},
                )
            used_places.add(pid)
            reason = a.reason_to_visit if pid == a.place_id else fallback_reason(place)
            locked.append(
                LockedSlot(
                    slot_id=sid,
                    trip_date=d,
                    session=a.session,
                    place=place,
                    order=order,
                    reason=reason,
                    user_locked=sid in user_locked_ids,
                )
            )
        ctx.locked = locked
        ctx.fill_unlocked = not body.keep_unlocked

        use_ai = body.mode == "ai" and not body.keep_unlocked
        outcome = await self._planner.plan(ctx, use_ai=use_ai)

        if is_owner:
            code = row["share_code"]
            resp = self._assemble(
                ctx, outcome, share_code=code, created_at=row["created_at"], extra_warnings=extra
            )
            upd = await self._itineraries.update_plan(
                code,
                budget_target_vnd=ctx.budget_target_vnd,
                estimated_total_vnd=resp.trip_summary.estimated_total_vnd,
                weather_snapshot_json=ctx.forecast.model_dump_json(),
                plan_data_json=resp.model_dump_json(exclude={"owner_token"}),
                budget_status=resp.trip_summary.budget_status,
                generated_by=outcome.generated_by,
            )
            await self._session.commit()
            await self._cache_delete(_itinerary_cache_key(code))
            return resp.model_copy(update={"updated_at": upd["updated_at"] if upd else None})

        # Không phải chủ sở hữu -> tạo bản sao mới (link cũ giữ nguyên)
        return await self._insert_new(
            ctx, dest["id"], outcome, forked_from=row["share_code"], extra_warnings=extra
        )

    # ================================================================ alternatives
    async def alternatives(
        self, share_code: str, slot_id: str, *, limit: int = 5, radius_km: float = 3.0
    ) -> AlternativesResponse:
        _, stored = await self._load(share_code)
        found = next(
            ((d, a) for d in stored.days for a in d.activities if a.slot_id == slot_id), None
        )
        if found is None:
            raise not_found("SLOT_NOT_FOUND", "slot_id không tồn tại trong lịch trình")
        day, current = found
        s = stored.trip_summary
        sw = next((x for x in day.weather_forecast.sessions if x.session == current.session), None)
        window = SessionWindow.of(day.date, current.session, sw.prefer_indoor if sw else False)
        pools = await PlaceFilterService(self._session).find_available(
            s.destination.slug, [window], s.travel_group_type
        )

        used = {a.place_id for d in stored.days for a in d.activities}
        food_role = current.category in FOOD_CATEGORIES
        scored: list[tuple[int, float, float, Place]] = []
        for p in pools.get(window.key, []):
            if p.id in used or (p.category in FOOD_CATEGORIES) != food_role:
                continue
            dist = road_distance_km(current.lat, current.lng, p.lat, p.lng)
            if dist > radius_km:
                continue
            same_cat = 0 if p.category == current.category else 1
            scored.append((same_cat, dist, -(p.rating or 0.0), p))
        scored.sort(key=lambda t: (t[0], t[1], t[2], t[3].name))

        n = s.num_travelers
        alts = [
            AlternativeOut(
                place_id=p.id,
                name=p.name,
                category=p.category,
                weather_tag=p.weather_tag,
                is_indoor=p.is_indoor,
                lat=p.lat,
                lng=p.lng,
                address=p.address,
                rating=p.rating,
                cost_tier=p.cost_tier,
                cost_per_person_vnd=p.avg_cost_per_person_vnd,
                cost_delta_total_vnd=(p.avg_cost_per_person_vnd - current.cost_per_person_vnd) * n,
                distance_km=dist,
                avg_duration_mins=p.avg_duration_mins,
                short_description=p.short_description,
                maps_url=maps_url(p.lat, p.lng),
            )
            for _, dist, _, p in scored[:limit]
        ]
        return AlternativesResponse(
            share_code=stored.share_code,
            slot_id=slot_id,
            date=day.date,
            session=current.session,
            current_place_id=current.place_id,
            radius_km=radius_km,
            alternatives=alts,
        )
