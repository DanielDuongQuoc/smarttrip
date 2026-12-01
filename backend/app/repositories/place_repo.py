"""Repository địa điểm — mọi SQL về `places` / `place_opening_hours` nằm ở đây."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import RowMapping
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.place import OpeningHour, Place, SessionWindow

_PLACE_COLUMNS = """
  p.id::text AS id, p.name, p.category::text AS category, p.weather_tag::text AS weather_tag,
  p.lat, p.lng, p.avg_cost_per_person_vnd, p.cost_tier::text AS cost_tier, p.avg_duration_mins,
  p.suitable_for, p.best_sessions, p.rating::float8 AS rating, p.address, p.short_description
"""

# Lọc cứng theo (ngày, buổi) trong MỘT round-trip. Logic khung giờ PHẢI khớp
# app.utils.time_utils.session_overlap_minutes (có test tích hợp đối chiếu).
AVAILABLE_SQL = text(f"""
WITH w AS (
  SELECT t.trip_date, t.session, t.start_min, t.end_min, t.prefer_indoor,
         EXTRACT(DOW FROM t.trip_date)::int AS dow
  FROM unnest(
         CAST(:w_dates   AS date[]),
         CAST(:w_session AS text[]),
         CAST(:w_start   AS int[]),
         CAST(:w_end     AS int[]),
         CAST(:w_indoor  AS boolean[])
       ) AS t(trip_date, session, start_min, end_min, prefer_indoor)
),
slots AS (
  -- Khung giờ của chính ngày đó (khung qua đêm tính tới 24:00)
  SELECT w.trip_date, w.session, h.place_id,
         (EXTRACT(EPOCH FROM h.open_time) / 60)::int AS s_min,
         CASE WHEN h.close_time < h.open_time THEN 1440
              ELSE (EXTRACT(EPOCH FROM h.close_time) / 60)::int END AS e_min
  FROM w
  JOIN place_opening_hours h ON h.day_of_week = w.dow AND NOT h.is_closed
  UNION ALL
  -- Phần đuôi sau 00:00 của khung qua đêm ngày hôm trước
  SELECT w.trip_date, w.session, h.place_id,
         0, (EXTRACT(EPOCH FROM h.close_time) / 60)::int
  FROM w
  JOIN place_opening_hours h ON h.day_of_week = (w.dow + 6) % 7
                            AND NOT h.is_closed AND h.close_time < h.open_time
),
overlap AS (
  SELECT s.trip_date, s.session, s.place_id,
         MAX(LEAST(s.e_min, w.end_min) - GREATEST(s.s_min, w.start_min)) AS overlap_min
  FROM slots s
  JOIN w ON w.trip_date = s.trip_date AND w.session = s.session
  GROUP BY s.trip_date, s.session, s.place_id
)
SELECT o.trip_date, o.session, o.overlap_min, {_PLACE_COLUMNS}
FROM overlap o
JOIN w            ON w.trip_date = o.trip_date AND w.session = o.session
JOIN places p     ON p.id = o.place_id
JOIN destinations d ON d.id = p.destination_id
WHERE d.slug = :slug
  AND d.is_active
  AND p.is_active
  -- (1) Đóng cửa cả ngày
  AND NOT EXISTS (
        SELECT 1 FROM place_opening_hours c
        WHERE c.place_id = p.id AND c.day_of_week = w.dow AND c.is_closed)
  -- (2) Giờ mở cửa phải phủ đủ min(thời lượng, ngưỡng) phút trong buổi
  AND o.overlap_min >= LEAST(p.avg_duration_mins, :min_overlap)
  -- (3) Nhóm du khách
  AND (p.suitable_for @> ARRAY[CAST(:group_type AS text)] OR 'ALL' = ANY(p.suitable_for))
  -- (4) Thời tiết: buổi mưa -> chỉ trong nhà hoặc có mái che
  AND (NOT w.prefer_indoor OR p.is_indoor OR p.weather_tag = 'COVERED')
ORDER BY o.trip_date, o.session,
         (w.prefer_indoor AND p.is_indoor) DESC,
         p.rating DESC NULLS LAST,
         p.name
""")

LOAD_PLACES_SQL = text(f"""
SELECT {_PLACE_COLUMNS}
FROM places p JOIN destinations d ON d.id = p.destination_id
WHERE d.slug = :slug AND d.is_active AND p.is_active
ORDER BY p.name
""")

LOAD_HOURS_SQL = text("""
SELECT h.place_id::text AS place_id, h.day_of_week, h.open_time, h.close_time, h.is_closed
FROM place_opening_hours h
WHERE h.place_id = ANY(CAST(:ids AS uuid[]))
ORDER BY h.place_id, h.day_of_week, h.open_time NULLS FIRST
""")


def row_to_place(row: RowMapping | dict[str, Any], hours: Sequence[OpeningHour] = ()) -> Place:
    return Place(
        id=str(row["id"]),
        name=row["name"],
        category=row["category"],
        weather_tag=row["weather_tag"],
        lat=float(row["lat"]),
        lng=float(row["lng"]),
        avg_cost_per_person_vnd=int(row["avg_cost_per_person_vnd"]),
        cost_tier=row["cost_tier"],
        avg_duration_mins=int(row["avg_duration_mins"]),
        suitable_for=tuple(row["suitable_for"] or ()),
        best_sessions=tuple(row["best_sessions"] or ()),
        rating=None if row["rating"] is None else float(row["rating"]),
        address=row["address"],
        short_description=row["short_description"],
        opening_hours=tuple(hours),
    )


class PlaceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def fetch_available(
        self,
        destination_slug: str,
        windows: Sequence[SessionWindow],
        travel_group_type: str,
        min_overlap_mins: int,
    ) -> Sequence[RowMapping]:
        if not windows:
            return []
        params = {
            "slug": destination_slug,
            "group_type": travel_group_type,
            "min_overlap": min_overlap_mins,
            "w_dates": [w.trip_date for w in windows],
            "w_session": [w.session for w in windows],
            "w_start": [w.start_min for w in windows],
            "w_end": [w.end_min for w in windows],
            "w_indoor": [w.prefer_indoor for w in windows],
        }
        result = await self._session.execute(AVAILABLE_SQL, params)
        return result.mappings().all()

    async def load_places_with_hours(self, destination_slug: str) -> list[Place]:
        """Toàn bộ địa điểm active + giờ mở cửa (dùng cho hậu kiểm & test đối chiếu)."""
        rows = (
            (await self._session.execute(LOAD_PLACES_SQL, {"slug": destination_slug}))
            .mappings()
            .all()
        )
        if not rows:
            return []
        hour_rows = (
            (await self._session.execute(LOAD_HOURS_SQL, {"ids": [r["id"] for r in rows]}))
            .mappings()
            .all()
        )
        hours_by_place: dict[str, list[OpeningHour]] = {}
        for h in hour_rows:
            hours_by_place.setdefault(h["place_id"], []).append(
                OpeningHour(
                    day_of_week=h["day_of_week"],
                    open_time=h["open_time"],
                    close_time=h["close_time"],
                    is_closed=h["is_closed"],
                )
            )
        return [row_to_place(r, hours_by_place.get(str(r["id"]), ())) for r in rows]
