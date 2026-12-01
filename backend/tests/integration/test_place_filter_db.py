"""Test tích hợp: SQL lọc cứng (PostgreSQL) phải cho kết quả GIỐNG HỆT bản Python thuần.

Yêu cầu DB đã seed (Giai đoạn 1). Tự skip nếu không kết nối được.
    $env:TEST_DATABASE_URL="postgresql+asyncpg://smarttrip:smarttrip_dev_password@localhost:5432/smarttrip"
    uv run pytest -m integration -v
"""

from __future__ import annotations

import os
from datetime import date, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.constants import SESSION_ORDER, TRAVEL_GROUP_TYPES
from app.repositories.place_repo import PlaceRepository
from app.schemas.place import SessionWindow
from app.services.place_filter_service import PlaceFilterService, filter_places_in_memory

pytestmark = pytest.mark.integration

MONDAY = date(2026, 12, 7)
SLUGS = ("da-lat", "da-nang", "phu-quoc")


@pytest.fixture
async def session() -> AsyncSession:  # type: ignore[misc]
    url = os.environ.get("TEST_DATABASE_URL") or get_settings().database_url
    if url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]
    engine = create_async_engine(url, pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            await conn.exec_driver_sql("SELECT 1 FROM places LIMIT 1")
    except Exception as exc:  # noqa: BLE001
        await engine.dispose()
        pytest.skip(f"PostgreSQL chưa sẵn sàng/chưa seed: {exc.__class__.__name__}")
    async with async_sessionmaker(engine, expire_on_commit=False)() as s:
        yield s
    await engine.dispose()


def _week_windows(rain_pattern: int) -> list[SessionWindow]:
    """7 ngày × 3 buổi; prefer_indoor bật theo mẫu bit để phủ nhiều tổ hợp."""
    windows = []
    for i in range(7):
        d = MONDAY + timedelta(days=i)
        for j, s in enumerate(SESSION_ORDER):
            windows.append(
                SessionWindow.of(d, s, prefer_indoor=bool((rain_pattern >> ((i * 3 + j) % 8)) & 1))
            )
    return windows


@pytest.mark.parametrize("slug", SLUGS)
async def test_sql_filter_matches_python_mirror(session: AsyncSession, slug: str) -> None:
    places = await PlaceRepository(session).load_places_with_hours(slug)
    assert len(places) == 30
    svc = PlaceFilterService(session)
    for pattern in (0b00000000, 0b10110101):
        windows = _week_windows(pattern)
        for group in sorted(TRAVEL_GROUP_TYPES):
            sql = await svc.find_available(slug, windows, group)
            py = filter_places_in_memory(places, windows, group)
            for w in windows:
                assert {p.id for p in sql[w.key]} == {p.id for p in py[w.key]}, (slug, group, w)
                if w.prefer_indoor:
                    assert all(p.weather_tag != "OUTDOOR" for p in sql[w.key])
                    flags = [p.is_indoor for p in sql[w.key]]
                    assert flags == sorted(flags, reverse=True), "trong nhà phải đứng trước"


async def test_seeded_monday_closures(session: AsyncSession) -> None:
    svc = PlaceFilterService(session)
    windows = [
        SessionWindow.of(MONDAY, "MORNING"),
        SessionWindow.of(MONDAY + timedelta(days=1), "MORNING"),
    ]
    res = await svc.find_available("da-lat", windows, "FAMILY")
    monday = {p.name for p in res[windows[0].key]}
    tuesday = {p.name for p in res[windows[1].key]}
    assert "Bảo tàng Lâm Đồng" not in monday
    assert "Bảo tàng Lâm Đồng" in tuesday
    # Bánh mì xíu mại chỉ bán 06:00–10:30 -> có buổi sáng
    assert "Bánh mì xíu mại Hoàng Diệu" in tuesday


async def test_overnight_bar_in_evening(session: AsyncSession) -> None:
    svc = PlaceFilterService(session)
    w = SessionWindow.of(MONDAY + timedelta(days=1), "EVENING")
    names = {p.name for p in (await svc.find_available("da-nang", [w], "COUPLE"))[w.key]}
    assert "Sky36 Bar (Novotel)" in names  # 18:00–02:00
    assert "Bảo tàng Đà Nẵng" not in names  # đóng 17:00
