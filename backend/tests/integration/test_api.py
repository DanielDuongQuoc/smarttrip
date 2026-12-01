"""Test tích hợp REST API — PostgreSQL + Redis thật, Gemini & Open-Meteo giả lập.

$env:TEST_DATABASE_URL="postgresql+asyncpg://smarttrip:smarttrip_dev_password@localhost:5432/smarttrip"
$env:TEST_REDIS_URL="redis://localhost:6379/15"
uv run pytest -m integration -v
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta
from itertools import count
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.database import dispose_engine, init_engine, ping_database
from app.core.redis import close_redis, get_redis, init_redis, ping_redis
from app.main import create_app
from app.services.ai_planner_service import AIPlannerService
from app.services.optimizer_service import road_distance_km
from app.services.weather_service import WeatherService
from tests.test_optimizer import RAINY_AFTERNOON, hourly_payload

pytestmark = pytest.mark.integration

TODAY = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
START = TODAY + timedelta(days=6)
_ip = count(1)


def weather_handler(request: httpx.Request) -> httpx.Response:
    """Open-Meteo giả: mọi ngày đều mưa buổi chiều."""
    q = request.url.params
    d, end = date.fromisoformat(q["start_date"]), date.fromisoformat(q["end_date"])
    merged: dict[str, list[Any]] = {}
    while d <= end:
        for k, v in hourly_payload(d, RAINY_AFTERNOON).items():
            merged.setdefault(k, []).extend(v)
        d += timedelta(days=1)
    return httpx.Response(200, json={"hourly": merged})


class SmartFakeGemini:
    """Gemini giả 'ngoan': mỗi buổi chọn 1 điểm tham quan + 1 quán, chỉ từ candidate_ids."""

    model_name = "fake-gemini"

    def __init__(self) -> None:
        self.calls = 0

    async def generate(
        self, *, system_instruction: str, user_prompt: str, response_schema: Any
    ) -> str:
        self.calls += 1
        p = json.loads(user_prompt)
        cat = {c["place_id"]: c["category"] for c in p["candidates"]}
        locked = {(lk["date"], lk["session"]) for lk in p["locked_activities"]}
        used: set[str] = {lk["place_id"] for lk in p["locked_activities"] if lk["place_id"]}
        days: dict[str, list[dict[str, str]]] = {}
        for s in p["sessions"]:
            acts = days.setdefault(s["date"], [])
            if (s["date"], s["session"]) in locked:
                continue
            for want in (("ATTRACTION", "NIGHTLIFE"), ("RESTAURANT", "CAFE")):
                pid = next(
                    (x for x in s["candidate_ids"] if cat[x] in want and x not in used), None
                )
                if pid:
                    used.add(pid)
                    acts.append(
                        {
                            "session": s["session"],
                            "place_id": pid,
                            "reason_to_visit": "Người địa phương hay ghé lúc vắng khách.",
                        }
                    )
        return json.dumps(
            {
                "days": [
                    {"date": d, "theme": "Khám phá", "activities": a} for d, a in days.items()
                ],
                "general_tips": ["Mang áo mưa mỏng"],
            },
            ensure_ascii=False,
        )


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    db_url = os.environ.get("TEST_DATABASE_URL") or get_settings().database_url
    redis_url = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15")
    init_engine(db_url, poolclass=NullPool)
    init_redis(redis_url)
    if not (await ping_database() and await ping_redis()):
        await dispose_engine()
        await close_redis()
        pytest.skip("Cần PostgreSQL đã seed + Redis")
    await get_redis().flushdb()  # DB 15 dành riêng cho test

    app = create_app()  # không chạy lifespan -> tự gắn state
    http = httpx.AsyncClient(transport=httpx.MockTransport(weather_handler))
    app.state.weather_service = WeatherService(http, get_redis())
    app.state.fake_ai = SmartFakeGemini()
    app.state.ai_planner = AIPlannerService(app.state.fake_ai)
    transport = httpx.ASGITransport(app=app, client=(f"10.9.0.{next(_ip)}", 50000))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        c.app = app  # type: ignore[attr-defined]
        yield c
    await http.aclose()
    await close_redis()
    await dispose_engine()


def gen_body(**over: Any) -> dict[str, Any]:
    body = {
        "destination_slug": "da-lat",
        "start_date": START.isoformat(),
        "end_date": (START + timedelta(days=1)).isoformat(),
        "num_travelers": 2,
        "travel_group_type": "COUPLE",
        "budget_target_vnd": 4_000_000,
        "accommodation_per_room_night_vnd": 600_000,
        "pace": "balanced",
    }
    body.update(over)
    return body


def assert_invariants(data: dict[str, Any]) -> None:
    s = data["trip_summary"]
    days_total = sum(d["day_total_vnd"] for d in data["days"])
    assert days_total + s["cost_breakdown"]["accommodation_vnd"] == s["estimated_total_vnd"]
    for d in data["days"]:
        acts = d["activities"]
        assert sum(a["cost_total_vnd"] for a in acts) == d["activities_total_vnd"]
        assert (
            sum((a["transit_from_prev"] or {}).get("cost_vnd", 0) for a in acts)
            == d["transit_total_vnd"]
        )
        assert acts[0]["transit_from_prev"] is None if acts else True
        rainy = {w["session"] for w in d["weather_forecast"]["sessions"] if w["prefer_indoor"]}
        for a in acts:
            assert a["cost_total_vnd"] == a["cost_per_person_vnd"] * s["num_travelers"]
            if a["session"] in rainy:
                assert a["weather_tag"] != "OUTDOOR", a["name"]


async def test_destinations(client: httpx.AsyncClient) -> None:
    r = await client.get("/api/destinations")
    assert r.status_code == 200
    data = {d["slug"]: d for d in r.json()}
    assert set(data) == {"da-lat", "da-nang", "phu-quoc"}
    assert all(d["place_count"] == 30 for d in data.values())


async def test_generate_get_recalculate_alternatives_flow(client: httpx.AsyncClient) -> None:
    # ---- generate
    r = await client.post("/api/itineraries/generate", json=gen_body())
    assert r.status_code == 201, r.text
    assert r.headers["X-RateLimit-Limit"] == "10" and r.headers["X-RateLimit-Remaining"] == "9"
    data = r.json()
    code, token = data["share_code"], data["owner_token"]
    assert re.fullmatch(r"dl-[a-z0-9]{5}", code) and len(code) == 8
    assert token and token.startswith("ot_")
    assert data["trip_summary"]["generated_by"] == "AI"
    assert data["trip_summary"]["cost_breakdown"]["accommodation_vnd"] == 600_000  # 1 phòng × 1 đêm
    assert len(data["days"]) == 2 and all(d["activities"] for d in data["days"])
    assert data["share_url"].endswith(f"/trip/{code}")
    assert_invariants(data)
    cb = data["trip_summary"]["cost_breakdown"]
    assert cb["food_vnd"] + cb["tickets_vnd"] == cb["activities_vnd"]

    # ---- get (không lộ owner_token)
    g = await client.get(f"/api/itineraries/{code.upper()}")
    assert g.status_code == 200
    gd = g.json()
    assert gd["owner_token"] is None
    assert gd["trip_summary"]["estimated_total_vnd"] == data["trip_summary"]["estimated_total_vnd"]

    # ---- alternatives cho hoạt động đầu tiên
    first = data["days"][0]["activities"][0]
    a = await client.get(
        "/api/places/alternatives", params={"share_code": code, "slot_id": first["slot_id"]}
    )
    assert a.status_code == 200, a.text
    alts = a.json()["alternatives"]
    used = {x["place_id"] for d in data["days"] for x in d["activities"]}
    assert 0 < len(alts) <= 5
    for alt in alts:
        assert alt["place_id"] not in used
        assert alt["distance_km"] <= 3.0
        assert alt["distance_km"] == pytest.approx(
            road_distance_km(first["lat"], first["lng"], alt["lat"], alt["lng"]), abs=0.01
        )

    # ---- recalculate (chủ sở hữu): khóa slot đầu, thay slot thứ 2 bằng 1 alternative, hạ ngân sách
    second = data["days"][0]["activities"][1]
    alt2 = (
        await client.get(
            "/api/places/alternatives", params={"share_code": code, "slot_id": second["slot_id"]}
        )
    ).json()
    body: dict[str, Any] = {
        "budget_target_vnd": 2_500_000,
        "locked_slot_ids": [first["slot_id"]],
        "mode": "ai",
    }
    if alt2["alternatives"]:
        body["replacements"] = [
            {"slot_id": second["slot_id"], "place_id": alt2["alternatives"][0]["place_id"]}
        ]
    rc = await client.post(
        f"/api/itineraries/{code}/recalculate", json=body, headers={"X-Owner-Token": token}
    )
    assert rc.status_code == 200, rc.text
    rd = rc.json()
    assert rd["share_code"] == code and rd["forked_from"] is None and rd["updated_at"]
    assert rd["trip_summary"]["budget_target_vnd"] == 2_500_000
    slots = {x["slot_id"]: x for d in rd["days"] for x in d["activities"]}
    assert slots[first["slot_id"]]["place_id"] == first["place_id"]
    assert slots[first["slot_id"]]["is_locked"] is True
    if alt2["alternatives"]:
        rep = slots[second["slot_id"]]
        assert rep["place_id"] == alt2["alternatives"][0]["place_id"] and rep["is_locked"]
    assert_invariants(rd)

    # GET trả bản đã cập nhật (cache đã bị xóa)
    g2 = (await client.get(f"/api/itineraries/{code}")).json()
    assert g2["trip_summary"]["budget_target_vnd"] == 2_500_000

    # ---- recalculate KHÔNG có token -> fork
    fk = await client.post(
        f"/api/itineraries/{code}/recalculate",
        json={"budget_target_vnd": 3_000_000, "mode": "fast"},
    )
    assert fk.status_code == 201, fk.text
    fd = fk.json()
    assert fd["forked_from"] == code and fd["share_code"] != code and fd["owner_token"]
    assert fd["trip_summary"]["generated_by"] == "FALLBACK"
    # Slot khóa vẫn được giữ trong bản fork
    fslots = {x["slot_id"]: x for d in fd["days"] for x in d["activities"]}
    assert fslots[first["slot_id"]]["place_id"] == first["place_id"]
    # Bản gốc không đổi
    assert (await client.get(f"/api/itineraries/{code}")).json()["trip_summary"][
        "budget_target_vnd"
    ] == 2_500_000


async def test_low_budget_triggers_rebalance(client: httpx.AsyncClient) -> None:
    r = await client.post(
        "/api/itineraries/generate",
        json=gen_body(budget_target_vnd=1_200_000, accommodation_per_room_night_vnd=0),
    )
    assert r.status_code == 201, r.text
    data = r.json()
    s = data["trip_summary"]
    assert data["budget_adjustments"] or s["budget_status"] == "WITHIN"
    if s["budget_status"] == "OVER":
        assert any(w["code"] == "BUDGET_EXCEEDED" for w in data["warnings"])
    assert_invariants(data)


async def test_errors(client: httpx.AsyncClient) -> None:
    r = await client.get("/api/itineraries/dl-zzzzz")
    assert r.status_code == 404 and r.json()["error"]["code"] == "ITINERARY_NOT_FOUND"
    r = await client.post("/api/itineraries/generate", json=gen_body(num_travelers=3))
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"
    r = await client.post("/api/itineraries/generate", json=gen_body(destination_slug="ha-noi"))
    assert r.status_code == 404 and r.json()["error"]["code"] == "DESTINATION_NOT_SUPPORTED"
    r = await client.post(
        "/api/itineraries/generate",
        json=gen_body(
            budget_target_vnd=100_000,
            num_travelers=4,
            travel_group_type="FAMILY",
            end_date=(START + timedelta(days=2)).isoformat(),
        ),
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "BUDGET_TOO_LOW"
    assert r.json()["error"]["details"]["min_budget_vnd"] > 100_000
    assert r.headers.get("X-Request-ID")


async def test_rate_limit_10_per_hour(client: httpx.AsyncClient) -> None:
    statuses = []
    for _ in range(11):
        r = await client.post(
            "/api/itineraries/generate", json=gen_body(destination_slug="phu-quoc")
        )
        statuses.append(r.status_code)
    assert statuses[:10] == [201] * 10
    assert statuses[10] == 429
    body = r.json()["error"]
    assert body["code"] == "RATE_LIMITED" and body["details"]["limit"] == 10
    assert int(r.headers["Retry-After"]) > 0
    # Recalculate mode=ai dùng chung hạn mức -> cũng bị chặn; mode=fast thì không
    code = (await client.get("/api/destinations")).status_code  # GET không bị giới hạn
    assert code == 200


async def test_replace_single_slot_keeps_everything_else(client: httpx.AsyncClient) -> None:
    data = (await client.post("/api/itineraries/generate", json=gen_body())).json()
    code, token = data["share_code"], data["owner_token"]
    before = [
        (d["date"], x["slot_id"], x["place_id"]) for d in data["days"] for x in d["activities"]
    ]
    target: dict[str, Any] | None = None
    alt: dict[str, Any] | None = None
    for d in data["days"]:
        for x in d["activities"]:
            alts = (
                await client.get(
                    "/api/places/alternatives", params={"share_code": code, "slot_id": x["slot_id"]}
                )
            ).json()["alternatives"]
            if alts and target is None:
                target, alt = x, alts[0]
    assert target is not None and alt is not None, "cần ít nhất 1 ô có điểm thay thế"
    r = await client.post(
        f"/api/itineraries/{code}/recalculate",
        json={
            "replacements": [{"slot_id": target["slot_id"], "place_id": alt["place_id"]}],
            "keep_unlocked": True,
            "mode": "fast",
        },
        headers={"X-Owner-Token": token},
    )
    assert r.status_code == 200, r.text
    rd = r.json()
    after = {x["slot_id"]: x for d in rd["days"] for x in d["activities"]}
    for _, sid, pid in before:
        if sid == target["slot_id"]:
            assert after[sid]["place_id"] == alt["place_id"] and after[sid]["is_locked"] is True
        else:
            assert after[sid]["place_id"] == pid, "các ô khác phải giữ nguyên"
            assert after[sid]["is_locked"] is False, "ô giữ tạm không bị hiển thị là đã khóa"
    assert_invariants(rd)
