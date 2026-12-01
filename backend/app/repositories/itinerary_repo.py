"""Repository lịch trình (bảng itineraries)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import text
from sqlalchemy.engine import RowMapping
from sqlalchemy.ext.asyncio import AsyncSession

_INSERT = text("""
INSERT INTO itineraries (
  share_code, owner_token_hash, destination_id, start_date, end_date, num_travelers,
  travel_group_type, budget_target_vnd, estimated_total_vnd, weather_snapshot, plan_data,
  budget_status, generated_by, expires_at
) VALUES (
  :share_code, :owner_token_hash, CAST(:destination_id AS uuid), :start_date, :end_date,
  :num_travelers, CAST(:travel_group_type AS travel_group_type), :budget_target_vnd,
  :estimated_total_vnd, CAST(:weather_snapshot AS jsonb), CAST(:plan_data AS jsonb),
  CAST(:budget_status AS budget_status), CAST(:generated_by AS generated_by),
  now() + make_interval(days => :ttl_days)
)
ON CONFLICT (share_code) DO NOTHING
RETURNING id::text AS id, created_at
""")

_GET = text("""
SELECT i.id::text AS id, i.share_code, i.owner_token_hash, i.destination_id::text AS destination_id,
       i.start_date, i.end_date, i.num_travelers, i.travel_group_type::text AS travel_group_type,
       i.budget_target_vnd, i.estimated_total_vnd, i.weather_snapshot, i.plan_data,
       i.budget_status::text AS budget_status, i.generated_by::text AS generated_by,
       i.created_at, i.updated_at, i.expires_at
FROM itineraries i
WHERE i.share_code = :share_code AND i.deleted_at IS NULL AND i.expires_at > now()
""")

_UPDATE = text("""
UPDATE itineraries SET
  budget_target_vnd   = :budget_target_vnd,
  estimated_total_vnd = :estimated_total_vnd,
  weather_snapshot    = CAST(:weather_snapshot AS jsonb),
  plan_data           = CAST(:plan_data AS jsonb),
  budget_status       = CAST(:budget_status AS budget_status),
  generated_by        = CAST(:generated_by AS generated_by),
  updated_at          = now()
WHERE share_code = :share_code AND deleted_at IS NULL
RETURNING updated_at
""")


@dataclass(frozen=True, slots=True)
class ItineraryRecord:
    share_code: str
    owner_token_hash: str
    destination_id: str
    start_date: date
    end_date: date
    num_travelers: int
    travel_group_type: str
    budget_target_vnd: int
    estimated_total_vnd: int
    weather_snapshot_json: str
    plan_data_json: str
    budget_status: str
    generated_by: str
    ttl_days: int


class ItineraryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def insert(self, rec: ItineraryRecord) -> RowMapping | None:
        """Trả None nếu share_code đã tồn tại (để nơi gọi sinh mã khác)."""
        params = {
            "share_code": rec.share_code,
            "owner_token_hash": rec.owner_token_hash,
            "destination_id": rec.destination_id,
            "start_date": rec.start_date,
            "end_date": rec.end_date,
            "num_travelers": rec.num_travelers,
            "travel_group_type": rec.travel_group_type,
            "budget_target_vnd": rec.budget_target_vnd,
            "estimated_total_vnd": rec.estimated_total_vnd,
            "weather_snapshot": rec.weather_snapshot_json,
            "plan_data": rec.plan_data_json,
            "budget_status": rec.budget_status,
            "generated_by": rec.generated_by,
            "ttl_days": rec.ttl_days,
        }
        return (await self._session.execute(_INSERT, params)).mappings().first()

    async def get(self, share_code: str) -> RowMapping | None:
        return (await self._session.execute(_GET, {"share_code": share_code})).mappings().first()

    async def update_plan(
        self,
        share_code: str,
        *,
        budget_target_vnd: int,
        estimated_total_vnd: int,
        weather_snapshot_json: str,
        plan_data_json: str,
        budget_status: str,
        generated_by: str,
    ) -> RowMapping | None:
        params = {
            "share_code": share_code,
            "budget_target_vnd": budget_target_vnd,
            "estimated_total_vnd": estimated_total_vnd,
            "weather_snapshot": weather_snapshot_json,
            "plan_data": plan_data_json,
            "budget_status": budget_status,
            "generated_by": generated_by,
        }
        return (await self._session.execute(_UPDATE, params)).mappings().first()
