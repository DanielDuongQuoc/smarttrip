#!/usr/bin/env python
"""SmartTrip AI — nạp dữ liệu điểm đến & địa điểm vào PostgreSQL (asyncpg, bất đồng bộ).

Đặc điểm:
  * IDEMPOTENT: chạy lại nhiều lần không sinh bản ghi trùng.
      - UUID ổn định (uuid5) cho destinations/places  -> UPSERT theo khóa chính.
      - Giờ mở cửa: xóa & nạp lại trong cùng transaction.
      - Địa điểm không còn trong seed -> is_active = FALSE (không xóa cứng, tránh gãy FK).
  * Kiểm tra dữ liệu chặt chẽ TRƯỚC khi chạm DB (tọa độ, giá/tier, giờ mở cửa, enum...).
  * Advisory lock: 2 tiến trình seed chạy song song không giẫm lên nhau.

Cách chạy (từ thư mục backend/):
    python db/seed.py                    # seed toàn bộ
    python db/seed.py --with-schema      # chạy schema.sql (idempotent) rồi seed
    python db/seed.py --only da-lat      # chỉ seed 1 điểm đến (lặp lại được)
    python db/seed.py --dry-run          # chỉ kiểm tra dữ liệu, không kết nối DB

DATABASE_URL lấy theo thứ tự: --database-url > biến môi trường > backend/.env > .env (gốc).
Chấp nhận cả dạng SQLAlchemy `postgresql+asyncpg://...`.
"""

from __future__ import annotations

import argparse
import asyncio
import math
import os
import re
import sys
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import time
from decimal import Decimal
from pathlib import Path

DB_DIR = Path(__file__).resolve().parent
BACKEND_DIR = DB_DIR.parent
ROOT_DIR = BACKEND_DIR.parent
SCHEMA_FILE = DB_DIR / "schema.sql"

sys.path.insert(0, str(DB_DIR))  # cho phép `python db/seed.py` lẫn `python -m db.seed`

from seed_data import ALL_DESTINATIONS, DestinationSeed, PlaceSeed  # noqa: E402
from seed_data._types import CLOSED  # noqa: E402

# Namespace cố định -> UUID v5 ổn định qua mọi lần chạy. KHÔNG ĐƯỢC THAY ĐỔI.
SEED_NAMESPACE = uuid.UUID("5a8f3c1e-7b2d-4e6a-9c0f-1d2e3f4a5b6c")
ADVISORY_LOCK_KEY = 0x5347_5345_4544  # "SGSEED"

EARTH_RADIUS_KM = 6371.0088
MAX_DISTANCE_FROM_CENTER_KM = 50.0
EXPECTED_PLACES_PER_DESTINATION = 30

CATEGORIES = {"ATTRACTION", "RESTAURANT", "CAFE", "NIGHTLIFE"}
WEATHER_TAGS = {"INDOOR", "OUTDOOR", "COVERED"}
GROUPS = {"SOLO", "COUPLE", "FAMILY", "FRIENDS", "ALL"}  # 'ALL' = phù hợp mọi nhóm
SESSIONS = {"MORNING", "NOON", "AFTERNOON", "EVENING", "NIGHT"}
DAY_NAMES = ("CN", "T2", "T3", "T4", "T5", "T6", "T7")

_SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_INTERVAL_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)$")


# =============================================================================
# Tiện ích thuần (không I/O)
# =============================================================================
def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi, dlmb = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def cost_tier_for(cost_vnd: int) -> str:
    """Phải khớp ràng buộc ck_places_cost_tier trong schema.sql."""
    if cost_vnd == 0:
        return "FREE"
    if cost_vnd <= 150_000:
        return "BUDGET"
    if cost_vnd <= 500_000:
        return "MODERATE"
    return "LUXURY"


def destination_uuid(slug: str) -> uuid.UUID:
    return uuid.uuid5(SEED_NAMESPACE, f"destination:{slug}")


def place_uuid(dest_slug: str, place_key: str) -> uuid.UUID:
    return uuid.uuid5(SEED_NAMESPACE, f"place:{dest_slug}:{place_key}")


@dataclass(frozen=True, slots=True)
class HourRow:
    day_of_week: int
    open_time: time | None
    close_time: time | None
    is_closed: bool

    @property
    def minutes(self) -> int:
        """Độ dài khung giờ (phút), xử lý qua đêm."""
        if self.is_closed or self.open_time is None or self.close_time is None:
            return 0
        o = self.open_time.hour * 60 + self.open_time.minute
        c = self.close_time.hour * 60 + self.close_time.minute
        return c - o if c > o else (24 * 60 - o) + c


def _parse_day(spec: str) -> list[tuple[time, time]]:
    intervals: list[tuple[time, time]] = []
    for raw in spec.split(","):
        m = _INTERVAL_RE.match(raw.strip())
        if not m:
            raise ValueError(f"khung giờ không hợp lệ: {raw!r} (định dạng HH:MM-HH:MM)")
        o = time(int(m[1]), int(m[2]))
        c = time(int(m[3]), int(m[4]))
        if o == c:
            raise ValueError(f"giờ mở = giờ đóng: {raw!r}")
        intervals.append((o, c))
    intervals.sort()
    # Không chồng lấn; chỉ khung CUỐI được phép qua đêm
    for i, (o, c) in enumerate(intervals):
        overnight = c < o
        if overnight and i != len(intervals) - 1:
            raise ValueError(f"chỉ khung giờ cuối trong ngày được qua đêm: {spec!r}")
        if i > 0 and o < intervals[i - 1][1]:
            raise ValueError(f"khung giờ chồng lấn: {spec!r}")
    return intervals


def expand_hours(hours: object) -> list[HourRow]:
    """Chuyển HoursSpec thành đúng 7 ngày (mỗi ngày ≥ 1 dòng)."""
    if isinstance(hours, str):
        per_day: dict[int, str] = {d: hours for d in range(7)}
    elif isinstance(hours, dict):
        bad = [k for k in hours if k != "*" and not (isinstance(k, int) and 0 <= k <= 6)]
        if bad:
            raise ValueError(f"key ngày không hợp lệ: {bad} (dùng '*' hoặc 0–6)")
        default = hours.get("*")
        per_day = {}
        for d in range(7):
            spec = hours.get(d, default)
            if spec is None:
                raise ValueError(f"thiếu giờ cho ngày {DAY_NAMES[d]} và không có mặc định '*'")
            per_day[d] = spec
    else:
        raise ValueError(f"hours phải là str hoặc dict, nhận {type(hours).__name__}")

    rows: list[HourRow] = []
    for d in range(7):
        spec = per_day[d].strip()
        if spec.upper() == CLOSED:
            rows.append(HourRow(d, None, None, True))
        else:
            rows.extend(HourRow(d, o, c, False) for o, c in _parse_day(spec))
    return rows


# =============================================================================
# Kiểm tra dữ liệu seed
# =============================================================================
class SeedValidationError(Exception):
    pass


def validate_destination(dest: DestinationSeed) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    E = errors.append

    if not _SLUG_RE.match(dest.slug):
        E(f"[{dest.slug}] slug không hợp lệ")
    if not (-90 <= dest.center_lat <= 90 and -180 <= dest.center_lng <= 180):
        E(f"[{dest.slug}] tọa độ tâm không hợp lệ")
    if dest.default_daily_transit_vnd < 0:
        E(f"[{dest.slug}] default_daily_transit_vnd < 0")

    keys: Counter[str] = Counter(p.key for p in dest.places)
    names: Counter[str] = Counter(p.name.casefold() for p in dest.places)
    for k, n in keys.items():
        if n > 1:
            E(f"[{dest.slug}] trùng key: {k}")
    for k, n in names.items():
        if n > 1:
            E(f"[{dest.slug}] trùng tên: {k}")

    for p in dest.places:
        tag = f"[{dest.slug}/{p.key}]"
        if not _SLUG_RE.match(p.key):
            E(f"{tag} key phải dạng kebab-case")
        if not p.name or len(p.name) > 200:
            E(f"{tag} name rỗng hoặc > 200 ký tự")
        if len(p.address) > 300:
            E(f"{tag} address > 300 ký tự")
        if len(p.description) > 500:
            E(f"{tag} description > 500 ký tự")
        if p.category not in CATEGORIES:
            E(f"{tag} category sai: {p.category}")
        if p.weather_tag not in WEATHER_TAGS:
            E(f"{tag} weather_tag sai: {p.weather_tag}")
        if not p.suitable_for or set(p.suitable_for) - GROUPS or len(set(p.suitable_for)) != len(p.suitable_for):
            E(f"{tag} suitable_for sai/trùng/rỗng: {p.suitable_for}")
        if not p.sessions or set(p.sessions) - SESSIONS or len(set(p.sessions)) != len(p.sessions):
            E(f"{tag} best_sessions sai/trùng/rỗng: {p.sessions}")
        if not isinstance(p.cost, int) or p.cost < 0:
            E(f"{tag} cost phải là số nguyên VND ≥ 0")
        if not 15 <= p.duration <= 600:
            E(f"{tag} duration ngoài khoảng 15–600 phút")
        if not 0 <= p.rating <= 5:
            E(f"{tag} rating ngoài khoảng 0–5")

        dist = haversine_km(dest.center_lat, dest.center_lng, p.lat, p.lng)
        if dist > MAX_DISTANCE_FROM_CENTER_KM:
            E(f"{tag} cách tâm {dist:.1f} km > {MAX_DISTANCE_FROM_CENTER_KM} km (sai tọa độ?)")

        try:
            rows = expand_hours(p.hours)
        except ValueError as exc:
            E(f"{tag} hours: {exc}")
            continue
        open_days = {r.day_of_week for r in rows if not r.is_closed}
        if not open_days:
            E(f"{tag} đóng cửa cả tuần")
        for d in open_days:
            longest = max(r.minutes for r in rows if r.day_of_week == d and not r.is_closed)
            if longest < p.duration:
                E(f"{tag} {DAY_NAMES[d]}: khung giờ dài nhất {longest}′ < thời lượng {p.duration}′")

    missing = CATEGORIES - {p.category for p in dest.places}
    if missing:
        E(f"[{dest.slug}] thiếu category: {sorted(missing)}")
    if len(dest.places) != EXPECTED_PLACES_PER_DESTINATION:
        warnings.append(
            f"[{dest.slug}] có {len(dest.places)} địa điểm (kỳ vọng {EXPECTED_PLACES_PER_DESTINATION})"
        )
    return errors, warnings


def validate_all(dests: tuple[DestinationSeed, ...]) -> None:
    all_errors: list[str] = []
    slugs = Counter(d.slug for d in dests)
    all_errors += [f"Trùng slug điểm đến: {s}" for s, n in slugs.items() if n > 1]
    for d in dests:
        errs, warns = validate_destination(d)
        all_errors += errs
        for w in warns:
            print(f"  ⚠  {w}")
    if all_errors:
        raise SeedValidationError("\n".join(f"  ✗ {e}" for e in all_errors))


def print_distribution(dest: DestinationSeed) -> None:
    by = lambda attr: Counter(getattr(p, attr) for p in dest.places)  # noqa: E731
    tiers = Counter(cost_tier_for(p.cost) for p in dest.places)
    monday_closed = [
        p.name for p in dest.places
        if any(r.day_of_week == 1 and r.is_closed for r in expand_hours(p.hours))
    ]
    print(f"  • {dest.name} ({dest.slug}): {len(dest.places)} địa điểm")
    print(f"      category    : {dict(sorted(by('category').items()))}")
    print(f"      weather_tag : {dict(sorted(by('weather_tag').items()))}")
    print(f"      cost_tier   : {dict(sorted(tiers.items()))}")
    print(f"      đóng cửa T2 : {len(monday_closed)} → {', '.join(monday_closed)}")


# =============================================================================
# Kết nối DB
# =============================================================================
def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def resolve_database_url(cli_value: str | None) -> str:
    url = cli_value or os.environ.get("DATABASE_URL")
    if not url:
        for env_file in (BACKEND_DIR / ".env", ROOT_DIR / ".env"):
            url = _read_env_file(env_file).get("DATABASE_URL")
            if url:
                print(f"→ DATABASE_URL lấy từ {env_file.relative_to(ROOT_DIR)}")
                break
    if not url:
        raise SystemExit(
            "✗ Không tìm thấy DATABASE_URL. Hãy `Copy-Item .env.example .env` ở thư mục gốc "
            "hoặc truyền --database-url."
        )
    # asyncpg không hiểu dialect SQLAlchemy và tham số pgbouncer=true của Supabase URI
    cleaned = re.sub(r"^postgres(ql)?\+asyncpg://", "postgresql://", url)
    cleaned = re.sub(r"([?&])pgbouncer=[^&]*&?", r"\1", cleaned).rstrip("?&")
    return cleaned


async def connect_with_retry(asyncpg_mod, dsn: str, attempts: int = 10, delay_s: float = 2.0):
    last_exc: Exception | None = None
    is_supabase = ".supabase.co" in dsn or ".supabase.com" in dsn
    use_ssl = "require" if (is_supabase and "sslmode=" not in dsn) else None
    stmt_cache = 0 if ":6543/" in dsn else 100
    for i in range(1, attempts + 1):
        try:
            kwargs = {"dsn": dsn, "timeout": 15, "statement_cache_size": stmt_cache}
            if use_ssl:
                kwargs["ssl"] = use_ssl
            return await asyncpg_mod.connect(**kwargs)
        except (OSError, asyncpg_mod.PostgresError) as exc:
            last_exc = exc
            print(f"  … chờ PostgreSQL ({i}/{attempts}): {exc.__class__.__name__}")
            await asyncio.sleep(delay_s)
    raise SystemExit(f"✗ Không kết nối được PostgreSQL: {last_exc}")


# =============================================================================
# Ghi DB
# =============================================================================
UPSERT_DESTINATION = """
INSERT INTO destinations (id, name, slug, center_lat, center_lng, default_daily_transit_vnd, is_active)
VALUES ($1, $2, $3, $4, $5, $6, TRUE)
ON CONFLICT (slug) DO UPDATE SET
  name                      = EXCLUDED.name,
  center_lat                = EXCLUDED.center_lat,
  center_lng                = EXCLUDED.center_lng,
  default_daily_transit_vnd = EXCLUDED.default_daily_transit_vnd,
  is_active                 = TRUE
RETURNING id
"""

UPSERT_PLACE = """
INSERT INTO places (
  id, destination_id, name, category, weather_tag, lat, lng, address,
  avg_cost_per_person_vnd, cost_tier, avg_duration_mins, suitable_for, best_sessions,
  rating, short_description, is_active
) VALUES (
  $1, $2, $3, $4::place_category, $5::weather_tag, $6, $7, $8,
  $9, $10::cost_tier, $11, $12::text[], $13::text[], $14, $15, TRUE
)
ON CONFLICT (id) DO UPDATE SET
  destination_id          = EXCLUDED.destination_id,
  name                    = EXCLUDED.name,
  category                = EXCLUDED.category,
  weather_tag             = EXCLUDED.weather_tag,
  lat                     = EXCLUDED.lat,
  lng                     = EXCLUDED.lng,
  address                 = EXCLUDED.address,
  avg_cost_per_person_vnd = EXCLUDED.avg_cost_per_person_vnd,
  cost_tier               = EXCLUDED.cost_tier,
  avg_duration_mins       = EXCLUDED.avg_duration_mins,
  suitable_for            = EXCLUDED.suitable_for,
  best_sessions           = EXCLUDED.best_sessions,
  rating                  = EXCLUDED.rating,
  short_description       = EXCLUDED.short_description,
  is_active               = TRUE
"""

DEACTIVATE_STALE = """
UPDATE places SET is_active = FALSE
WHERE destination_id = $1 AND is_active AND NOT (id = ANY($2::uuid[]))
"""


def _place_record(dest_id: uuid.UUID, dest_slug: str, p: PlaceSeed) -> tuple:
    return (
        place_uuid(dest_slug, p.key), dest_id, p.name, p.category, p.weather_tag,
        p.lat, p.lng, p.address, p.cost, cost_tier_for(p.cost), p.duration,
        list(p.suitable_for), list(p.sessions), Decimal(str(p.rating)), p.description,
    )


async def seed_destination(conn, dest: DestinationSeed) -> dict[str, int]:
    async with conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock($1)", ADVISORY_LOCK_KEY)

        dest_id: uuid.UUID = await conn.fetchval(
            UPSERT_DESTINATION,
            destination_uuid(dest.slug), dest.name, dest.slug,
            dest.center_lat, dest.center_lng, dest.default_daily_transit_vnd,
        )

        records = [_place_record(dest_id, dest.slug, p) for p in dest.places]
        place_ids = [r[0] for r in records]
        await conn.executemany(UPSERT_PLACE, records)

        stale = await conn.execute(DEACTIVATE_STALE, dest_id, place_ids)

        await conn.execute(
            "DELETE FROM place_opening_hours WHERE place_id = ANY($1::uuid[])", place_ids
        )
        hour_records = [
            (pid, r.day_of_week, r.open_time, r.close_time, r.is_closed)
            for pid, p in zip(place_ids, dest.places)
            for r in expand_hours(p.hours)
        ]
        await conn.copy_records_to_table(
            "place_opening_hours",
            records=hour_records,
            columns=["place_id", "day_of_week", "open_time", "close_time", "is_closed"],
        )

    return {
        "places": len(records),
        "hours": len(hour_records),
        "deactivated": int(stale.split()[-1]),
    }


VERIFY_SQL = """
SELECT d.slug,
       COUNT(*) FILTER (WHERE p.is_active)                                   AS active_places,
       COUNT(*) FILTER (WHERE p.is_active AND p.is_indoor)                   AS indoor,
       COUNT(DISTINCT p.category) FILTER (WHERE p.is_active)                 AS categories,
       (SELECT COUNT(*) FROM place_opening_hours h JOIN places x ON x.id = h.place_id
         WHERE x.destination_id = d.id)                                      AS hour_rows,
       (SELECT COUNT(DISTINCT h.place_id) FROM place_opening_hours h JOIN places x ON x.id = h.place_id
         WHERE x.destination_id = d.id AND h.day_of_week = 1 AND h.is_closed) AS closed_monday,
       (SELECT COUNT(*) FROM places x WHERE x.destination_id = d.id AND x.is_active AND
         (SELECT COUNT(DISTINCT h.day_of_week) FROM place_opening_hours h WHERE h.place_id = x.id) <> 7
       )                                                                     AS missing_days
FROM destinations d
LEFT JOIN places p ON p.destination_id = d.id
WHERE d.slug = ANY($1::text[])
GROUP BY d.id, d.slug
ORDER BY d.slug
"""


async def run(args: argparse.Namespace) -> None:
    dests = ALL_DESTINATIONS
    if args.only:
        wanted = set(args.only)
        unknown = wanted - {d.slug for d in dests}
        if unknown:
            raise SystemExit(f"✗ Không có điểm đến: {sorted(unknown)}")
        dests = tuple(d for d in dests if d.slug in wanted)

    print("① Kiểm tra dữ liệu seed …")
    try:
        validate_all(dests)
    except SeedValidationError as exc:
        print(exc)
        raise SystemExit("✗ Dữ liệu seed không hợp lệ — dừng, chưa ghi gì vào DB.") from None
    for d in dests:
        print_distribution(d)
    print("  ✓ Dữ liệu hợp lệ")

    if args.dry_run:
        print("— dry-run: bỏ qua bước ghi DB.")
        return

    import asyncpg  # import muộn để --dry-run không cần cài asyncpg

    dsn = resolve_database_url(args.database_url)
    conn = await connect_with_retry(asyncpg, dsn)
    try:
        if args.with_schema:
            print("② Áp dụng schema.sql (idempotent) …")
            await conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
            print("  ✓ Schema OK")

        print("③ Seed dữ liệu …")
        for d in dests:
            stats = await seed_destination(conn, d)
            print(
                f"  ✓ {d.name:<10} places={stats['places']:>3}  hour_rows={stats['hours']:>4}"
                f"  deactivated={stats['deactivated']}"
            )

        print("④ Xác minh trong DB …")
        rows = await conn.fetch(VERIFY_SQL, [d.slug for d in dests])
        print(f"  {'slug':<10} {'active':>6} {'indoor':>6} {'cats':>4} {'hours':>6} {'closedT2':>8} {'thiếu ngày':>10}")
        ok = True
        for r in rows:
            print(
                f"  {r['slug']:<10} {r['active_places']:>6} {r['indoor']:>6} {r['categories']:>4}"
                f" {r['hour_rows']:>6} {r['closed_monday']:>8} {r['missing_days']:>10}"
            )
            ok &= r["categories"] == 4 and r["missing_days"] == 0
        if not ok:
            raise SystemExit("✗ Xác minh thất bại.")
        print("✅ Hoàn tất. Có thể chạy lại lệnh này bất cứ lúc nào (idempotent).")
    finally:
        await conn.close()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Seed dữ liệu SmartTrip AI (idempotent).")
    ap.add_argument("--with-schema", action="store_true", help="chạy schema.sql trước khi seed")
    ap.add_argument("--dry-run", action="store_true", help="chỉ kiểm tra dữ liệu, không ghi DB")
    ap.add_argument("--only", action="append", metavar="SLUG", help="chỉ seed điểm đến này (lặp được)")
    ap.add_argument("--database-url", help="ghi đè DATABASE_URL")
    return ap.parse_args(argv)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # in tiếng Việt trên console Windows
    asyncio.run(run(parse_args()))


if __name__ == "__main__":
    main()
