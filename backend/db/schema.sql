-- =============================================================================
-- SmartTrip AI — PostgreSQL 16 schema
-- File: backend/db/schema.sql
--
-- * IDEMPOTENT: chạy lại nhiều lần an toàn (IF NOT EXISTS / DO-EXCEPTION / OR REPLACE).
-- * Được nạp tự động bởi docker-entrypoint-initdb.d ở lần khởi tạo volume đầu tiên,
--   hoặc thủ công qua:  python db/seed.py --with-schema
--
-- Quy ước (xem PROJECT_SPEC.md – Mục 5):
--   * Tiền tệ: VND, số nguyên (INTEGER/BIGINT), không dùng float.
--   * day_of_week: 0 = Chủ Nhật, 1 = Thứ Hai, …, 6 = Thứ Bảy
--     (trùng với EXTRACT(DOW FROM date) của PostgreSQL và Date.getDay() của JS;
--      Python: date.isoweekday() % 7).
--   * Giờ qua đêm: close_time < open_time  => đóng cửa vào ngày hôm sau
--     (VD 18:00–02:00). Mở 24h: 00:00–23:59.
--   * is_indoor là cột GENERATED từ weather_tag (= 'INDOOR') để không bao giờ lệch.
--   * cost_tier phải khớp avg_cost_per_person_vnd (ràng buộc ck_places_cost_tier):
--       FREE = 0 | BUDGET = 1–150.000 | MODERATE = 150.001–500.000 | LUXURY > 500.000
-- =============================================================================

SET client_min_messages = warning;

CREATE EXTENSION IF NOT EXISTS pg_trgm;   -- tìm kiếm tên địa điểm gần đúng

-- -----------------------------------------------------------------------------
-- ENUM types
-- -----------------------------------------------------------------------------
DO $$ BEGIN
  CREATE TYPE place_category AS ENUM ('ATTRACTION', 'RESTAURANT', 'CAFE', 'NIGHTLIFE');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE weather_tag AS ENUM ('INDOOR', 'OUTDOOR', 'COVERED');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE cost_tier AS ENUM ('FREE', 'BUDGET', 'MODERATE', 'LUXURY');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE travel_group_type AS ENUM ('SOLO', 'COUPLE', 'FAMILY', 'FRIENDS');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE budget_status AS ENUM ('WITHIN', 'TIGHT', 'OVER');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE generated_by AS ENUM ('AI', 'FALLBACK');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- -----------------------------------------------------------------------------
-- Trigger function: tự cập nhật updated_at
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  NEW.updated_at := now();
  RETURN NEW;
END $$;

-- =============================================================================
-- 1) destinations — điểm đến (thành phố / đảo)
-- =============================================================================
CREATE TABLE IF NOT EXISTS destinations (
  id                         UUID             PRIMARY KEY DEFAULT gen_random_uuid(),
  name                       VARCHAR(100)     NOT NULL,
  slug                       VARCHAR(60)      NOT NULL,
  center_lat                 DOUBLE PRECISION NOT NULL,
  center_lng                 DOUBLE PRECISION NOT NULL,
  -- Chi phí đi lại nội đô tham chiếu / người / ngày (dùng cho dự trù ngân sách)
  default_daily_transit_vnd  INTEGER          NOT NULL DEFAULT 0,
  is_active                  BOOLEAN          NOT NULL DEFAULT TRUE,
  created_at                 TIMESTAMPTZ      NOT NULL DEFAULT now(),
  updated_at                 TIMESTAMPTZ      NOT NULL DEFAULT now(),

  CONSTRAINT uq_destinations_slug        UNIQUE (slug),
  CONSTRAINT ck_destinations_slug_format CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  CONSTRAINT ck_destinations_lat         CHECK (center_lat BETWEEN -90 AND 90),
  CONSTRAINT ck_destinations_lng         CHECK (center_lng BETWEEN -180 AND 180),
  CONSTRAINT ck_destinations_transit     CHECK (default_daily_transit_vnd >= 0)
);

CREATE INDEX IF NOT EXISTS ix_destinations_active
  ON destinations (slug) WHERE is_active;

CREATE OR REPLACE TRIGGER trg_destinations_updated_at
  BEFORE UPDATE ON destinations
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- =============================================================================
-- 2) places — địa điểm đã kiểm duyệt (NGUỒN SỰ THẬT DUY NHẤT cho AI)
-- =============================================================================
CREATE TABLE IF NOT EXISTS places (
  id                       UUID             PRIMARY KEY DEFAULT gen_random_uuid(),
  destination_id           UUID             NOT NULL REFERENCES destinations (id) ON DELETE CASCADE,
  name                     VARCHAR(200)     NOT NULL,
  category                 place_category   NOT NULL,
  is_indoor                BOOLEAN          GENERATED ALWAYS AS (weather_tag = 'INDOOR') STORED,
  weather_tag              weather_tag      NOT NULL,
  lat                      DOUBLE PRECISION NOT NULL,
  lng                      DOUBLE PRECISION NOT NULL,
  address                  VARCHAR(300),
  avg_cost_per_person_vnd  INTEGER          NOT NULL DEFAULT 0,
  cost_tier                cost_tier        NOT NULL,
  avg_duration_mins        SMALLINT         NOT NULL,
  suitable_for             TEXT[]           NOT NULL DEFAULT '{}',
  best_sessions            TEXT[]           NOT NULL DEFAULT '{}',
  rating                   NUMERIC(2, 1),
  short_description        VARCHAR(500),
  is_active                BOOLEAN          NOT NULL DEFAULT TRUE,
  created_at               TIMESTAMPTZ      NOT NULL DEFAULT now(),
  updated_at               TIMESTAMPTZ      NOT NULL DEFAULT now(),

  CONSTRAINT uq_places_destination_name UNIQUE (destination_id, name),
  CONSTRAINT ck_places_lat      CHECK (lat BETWEEN -90 AND 90),
  CONSTRAINT ck_places_lng      CHECK (lng BETWEEN -180 AND 180),
  CONSTRAINT ck_places_cost     CHECK (avg_cost_per_person_vnd >= 0),
  CONSTRAINT ck_places_cost_tier CHECK (
       (cost_tier = 'FREE'     AND avg_cost_per_person_vnd = 0)
    OR (cost_tier = 'BUDGET'   AND avg_cost_per_person_vnd BETWEEN 1 AND 150000)
    OR (cost_tier = 'MODERATE' AND avg_cost_per_person_vnd BETWEEN 150001 AND 500000)
    OR (cost_tier = 'LUXURY'   AND avg_cost_per_person_vnd > 500000)
  ),
  CONSTRAINT ck_places_duration CHECK (avg_duration_mins BETWEEN 15 AND 600),
  CONSTRAINT ck_places_suitable_for CHECK (
    cardinality(suitable_for) > 0
    AND suitable_for <@ ARRAY['SOLO', 'COUPLE', 'FAMILY', 'FRIENDS', 'ALL']::TEXT[]
  ),
  CONSTRAINT ck_places_best_sessions CHECK (
    cardinality(best_sessions) > 0
    AND best_sessions <@ ARRAY['MORNING', 'NOON', 'AFTERNOON', 'EVENING', 'NIGHT']::TEXT[]
  ),
  CONSTRAINT ck_places_rating CHECK (rating IS NULL OR rating BETWEEN 0 AND 5)
);

-- Lọc cứng chính: điểm đến + loại + thời tiết + đơn giá (chỉ địa điểm active)
CREATE INDEX IF NOT EXISTS ix_places_hard_filter
  ON places (destination_id, category, weather_tag, avg_cost_per_person_vnd)
  WHERE is_active;
CREATE INDEX IF NOT EXISTS ix_places_destination_indoor
  ON places (destination_id, is_indoor) WHERE is_active;
CREATE INDEX IF NOT EXISTS ix_places_destination_cost_tier
  ON places (destination_id, cost_tier) WHERE is_active;
-- Bounding-box theo tọa độ (trước khi tính Haversine)
CREATE INDEX IF NOT EXISTS ix_places_geo
  ON places (lat, lng);
-- Lọc theo nhóm du khách / buổi trong ngày: suitable_for @> ARRAY['FAMILY']
CREATE INDEX IF NOT EXISTS ix_places_suitable_for
  ON places USING GIN (suitable_for);
CREATE INDEX IF NOT EXISTS ix_places_best_sessions
  ON places USING GIN (best_sessions);
-- Tìm kiếm tên gần đúng (admin / autocomplete)
CREATE INDEX IF NOT EXISTS ix_places_name_trgm
  ON places USING GIN (name gin_trgm_ops);

CREATE OR REPLACE TRIGGER trg_places_updated_at
  BEFORE UPDATE ON places
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- v1.2 (Giai đoạn 2): cho phép 'ALL' trong suitable_for = phù hợp mọi nhóm.
-- Chạy lại ràng buộc cho DB đã tạo từ phiên bản cũ (idempotent).
ALTER TABLE places DROP CONSTRAINT IF EXISTS ck_places_suitable_for;
ALTER TABLE places ADD CONSTRAINT ck_places_suitable_for CHECK (
  cardinality(suitable_for) > 0
  AND suitable_for <@ ARRAY['SOLO', 'COUPLE', 'FAMILY', 'FRIENDS', 'ALL']::TEXT[]
);

-- =============================================================================
-- 3) place_opening_hours — giờ mở cửa theo ngày trong tuần
--    * Một ngày có thể có nhiều khung giờ (VD nghỉ trưa 11:30–13:30).
--    * Ngày nghỉ: 1 dòng is_closed = TRUE, open_time/close_time = NULL.
-- =============================================================================
CREATE TABLE IF NOT EXISTS place_opening_hours (
  id           BIGSERIAL PRIMARY KEY,
  place_id     UUID      NOT NULL REFERENCES places (id) ON DELETE CASCADE,
  day_of_week  SMALLINT  NOT NULL,
  open_time    TIME,
  close_time   TIME,
  is_closed    BOOLEAN   NOT NULL DEFAULT FALSE,

  CONSTRAINT ck_poh_day_of_week CHECK (day_of_week BETWEEN 0 AND 6),
  CONSTRAINT ck_poh_times CHECK (
       (is_closed     AND open_time IS NULL     AND close_time IS NULL)
    OR (NOT is_closed AND open_time IS NOT NULL AND close_time IS NOT NULL
                      AND open_time <> close_time)
  ),
  -- PG15+: NULLS NOT DISTINCT => không thể có 2 dòng "đóng cửa" cùng ngày
  CONSTRAINT uq_poh_slot UNIQUE NULLS NOT DISTINCT (place_id, day_of_week, open_time)
);

-- Tra cứu "địa điểm nào mở cửa vào thứ X" (index-only scan nhờ INCLUDE)
CREATE INDEX IF NOT EXISTS ix_poh_open_by_day
  ON place_opening_hours (day_of_week, place_id)
  INCLUDE (open_time, close_time)
  WHERE NOT is_closed;
-- Loại nhanh địa điểm đóng cửa cả ngày
CREATE INDEX IF NOT EXISTS ix_poh_closed_by_day
  ON place_opening_hours (day_of_week, place_id)
  WHERE is_closed;

-- =============================================================================
-- 4) itineraries — lịch trình đã tạo (truy cập bằng share_code, không cần đăng nhập)
-- =============================================================================
CREATE TABLE IF NOT EXISTS itineraries (
  id                   UUID              PRIMARY KEY DEFAULT gen_random_uuid(),
  share_code           VARCHAR(12)       NOT NULL,
  destination_id       UUID              NOT NULL REFERENCES destinations (id) ON DELETE RESTRICT,
  start_date           DATE              NOT NULL,
  end_date             DATE              NOT NULL,
  num_travelers        SMALLINT          NOT NULL,
  travel_group_type    travel_group_type NOT NULL,
  budget_target_vnd    BIGINT            NOT NULL,
  estimated_total_vnd  BIGINT            NOT NULL DEFAULT 0,
  weather_snapshot     JSONB             NOT NULL DEFAULT '{}'::JSONB,
  plan_data            JSONB             NOT NULL DEFAULT '{}'::JSONB,
  created_at           TIMESTAMPTZ       NOT NULL DEFAULT now(),

  -- Cột bổ sung theo PROJECT_SPEC (Zero-Friction + truy vết hậu kiểm)
  owner_token_hash     CHAR(64),                       -- SHA-256 hex của owner_token
  budget_status        budget_status,
  generated_by         generated_by,
  expires_at           TIMESTAMPTZ       NOT NULL DEFAULT (now() + INTERVAL '180 days'),
  deleted_at           TIMESTAMPTZ,

  CONSTRAINT uq_itineraries_share_code UNIQUE (share_code),
  CONSTRAINT ck_itin_share_code_format CHECK (share_code ~ '^dl-[a-z0-9]{5,9}$'),
  CONSTRAINT ck_itin_dates      CHECK (end_date >= start_date AND end_date - start_date <= 6),
  CONSTRAINT ck_itin_travelers  CHECK (num_travelers BETWEEN 1 AND 20),
  CONSTRAINT ck_itin_group_size CHECK (
       (travel_group_type = 'SOLO'   AND num_travelers = 1)
    OR (travel_group_type = 'COUPLE' AND num_travelers = 2)
    OR (travel_group_type IN ('FAMILY', 'FRIENDS') AND num_travelers >= 2)
  ),
  CONSTRAINT ck_itin_budget     CHECK (budget_target_vnd > 0),
  CONSTRAINT ck_itin_total      CHECK (estimated_total_vnd >= 0),
  CONSTRAINT ck_itin_plan_json  CHECK (jsonb_typeof(plan_data) = 'object'),
  CONSTRAINT ck_itin_wx_json    CHECK (jsonb_typeof(weather_snapshot) = 'object'),
  CONSTRAINT ck_itin_owner_hash CHECK (owner_token_hash IS NULL OR owner_token_hash ~ '^[0-9a-f]{64}$')
);

CREATE INDEX IF NOT EXISTS ix_itineraries_destination_created
  ON itineraries (destination_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_itineraries_created
  ON itineraries (created_at DESC);
-- Job dọn dẹp lịch trình hết hạn
CREATE INDEX IF NOT EXISTS ix_itineraries_expires_alive
  ON itineraries (expires_at) WHERE deleted_at IS NULL;

-- v1.3 (Giai đoạn 3): thời điểm recalculate gần nhất
ALTER TABLE itineraries ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;
