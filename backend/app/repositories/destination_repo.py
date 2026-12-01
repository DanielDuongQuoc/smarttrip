"""Repository điểm đến."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.engine import RowMapping
from sqlalchemy.ext.asyncio import AsyncSession

_LIST_ACTIVE = text("""
SELECT d.id::text AS id, d.slug, d.name, d.center_lat, d.center_lng, d.default_daily_transit_vnd,
       COUNT(p.id) FILTER (WHERE p.is_active) AS place_count
FROM destinations d
LEFT JOIN places p ON p.destination_id = d.id
WHERE d.is_active
GROUP BY d.id
ORDER BY d.name
""")

_GET_BY_SLUG = text("""
SELECT d.id::text AS id, d.slug, d.name, d.center_lat, d.center_lng, d.default_daily_transit_vnd
FROM destinations d
WHERE d.slug = :slug AND d.is_active
""")

_GET_BY_ID = text("""
SELECT d.id::text AS id, d.slug, d.name, d.center_lat, d.center_lng, d.default_daily_transit_vnd
FROM destinations d WHERE d.id = CAST(:id AS uuid)
""")


class DestinationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_active(self) -> Sequence[RowMapping]:
        return (await self._session.execute(_LIST_ACTIVE)).mappings().all()

    async def get_by_slug(self, slug: str) -> RowMapping | None:
        return (await self._session.execute(_GET_BY_SLUG, {"slug": slug})).mappings().first()

    async def get_by_id(self, destination_id: str) -> RowMapping | None:
        return (await self._session.execute(_GET_BY_ID, {"id": destination_id})).mappings().first()
