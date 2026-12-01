# PROJECT_SPEC.md — SmartTrip AI

> **Web tạo lịch trình du lịch tự túc, tự động cân đối theo ngân sách, thời tiết và giờ mở cửa.**

| Thuộc tính | Giá trị |
|---|---|
| Phiên bản spec | `1.5.0` |
| Ngày ban hành | 2026-12-01 (cập nhật: 2026-12-01, Giai đoạn 5 – Production Readiness & Deployment) |
| Trạng thái | **Chuẩn (Source of Truth)**: mọi code, PR, quyết định kỹ thuật phải tuân theo tài liệu này |
| Ngôn ngữ UI | Tiếng Việt (mặc định) |
| Đơn vị tiền tệ | VND (số nguyên, **không dùng float**) |
| Múi giờ chuẩn | `Asia/Ho_Chi_Minh` (UTC+7) |

> [!IMPORTANT]
> Muốn thay đổi bất kỳ mục nào trong **Mục 2 – Nguyên tắc lõi bất biến** thì phải tăng phiên bản major của spec (`2.0.0`), ghi lý do vào **Mục 18 – Changelog**, và cập nhật tài liệu này **trước** khi viết code.

---

## Mục lục

1. [Tổng quan sản phẩm](#1-tổng-quan-sản-phẩm)
2. [Nguyên tắc lõi bất biến](#2-nguyên-tắc-lõi-bất-biến)
3. [Kiến trúc & Tech Stack](#3-kiến-trúc--tech-stack)
4. [Cấu trúc thư mục chuẩn](#4-cấu-trúc-thư-mục-chuẩn)
5. [Mô hình dữ liệu (PostgreSQL 16)](#5-mô-hình-dữ-liệu-postgresql-16)
6. [Pipeline tạo lịch trình](#6-pipeline-tạo-lịch-trình)
7. [Lọc cứng bằng Database](#7-lọc-cứng-bằng-database)
8. [Tích hợp thời tiết (Open-Meteo)](#8-tích-hợp-thời-tiết-open-meteo)
9. [Tích hợp Gemini (AI Planner)](#9-tích-hợp-gemini-ai-planner)
10. [Hậu kiểm toán học (Post-Validation)](#10-hậu-kiểm-toán-học-post-validation)
11. [Đặc tả REST API](#11-đặc-tả-rest-api)
12. [Share Code & Zero-Friction Access](#12-share-code--zero-friction-access)
13. [Redis: Cache & Rate Limit](#13-redis-cache--rate-limit)
14. [Frontend](#14-frontend)
15. [Cấu hình & Biến môi trường](#15-cấu-hình--biến-môi-trường)
16. [Quy ước code, Testing & CI](#16-quy-ước-code-testing--ci)
17. [Lộ trình phát triển & Definition of Done](#17-lộ-trình-phát-triển--definition-of-done)
18. [Changelog](#18-changelog)

---

## 1. Tổng quan sản phẩm

### 1.1. Vấn đề
Người đi du lịch tự túc mất nhiều giờ để ghép lịch trình: tra giờ mở cửa, xem dự báo thời tiết, ước tính chi phí đi lại cho cả nhóm, rồi tự cân đối với ngân sách. Các công cụ AI phổ thông hay **bịa địa điểm**, **sai giờ mở cửa** và **tính sai tiền**.

### 1.2. Giải pháp
SmartTrip AI nhận vào: **thành phố, ngày đi, số ngày, số người, tổng ngân sách, sở thích, nhịp độ**, rồi trả về lịch trình theo từng ngày, từng khung giờ, trong đó:
- Mọi địa điểm đều **có thật trong Database** đã được kiểm duyệt.
- Ngày mưa chỉ xếp địa điểm trong nhà hoặc có mái che.
- Mỗi điểm được xếp vào khung giờ nằm trong giờ mở cửa.
- Chi phí vé, ăn uống, di chuyển, lưu trú được **tính bằng code**, đối chiếu với ngân sách.
- Có link chia sẻ ngắn ngay lập tức, **không cần đăng nhập**.

### 1.3. Phạm vi MVP (v1)
| Có trong MVP | Không có trong MVP (Non-goals) |
|---|---|
| 3 điểm đến seed sẵn, mỗi nơi 30 địa điểm thật: Đà Lạt (`da-lat`), Đà Nẵng (`da-nang`), Phú Quốc (`phu-quoc`) | Đặt vé / đặt phòng / thanh toán |
| Lịch trình 1–7 ngày, nhóm 1–20 người | Tài khoản người dùng, đăng nhập OAuth |
| Thời tiết dự báo tới 16 ngày (Open-Meteo) | Bản đồ nhúng có API key (chỉ dùng deep-link Google Maps) |
| Chia sẻ qua `share_code`, xóa bằng `owner_token` | Lịch trình liên tỉnh (nhiều thành phố trong một chuyến) |
| Fallback planner khi Gemini lỗi | Chỉnh sửa kéo-thả lịch trình (để Phase 2) |

---

## 2. Nguyên tắc lõi bất biến

### 2.1. 🛑 Không bao giờ để AI tự bịa địa điểm
- **PostgreSQL là nguồn sự thật duy nhất** về địa điểm. Mọi bước **lọc cứng** đều làm bằng SQL: giờ mở cửa, trong nhà/ngoài trời theo thời tiết, tọa độ/bán kính, đơn giá.
- AI **chỉ** nhận danh sách `place_id` hợp lệ (candidate pool) cho **từng ngày**. AI chỉ được làm hai việc:
  1. **Chọn và sắp xếp thứ tự** các `place_id` trong pool.
  2. **Viết lời khuyên bản địa** (`local_tip`, `theme`, `general_tips`).
- `response_schema` gửi cho Gemini ràng buộc `place_id` bằng **`enum` động** gồm đúng các ID trong pool.
- Schema đầu ra của AI **không có** trường số liệu tài chính hay khoảng cách nào (`cost`, `distance`, `price`, `total`…). AI không có chỗ để bịa con số.
- Mọi `place_id` không thuộc pool của ngày đó sẽ bị **loại bỏ** ở bước hậu kiểm, kèm warning.

### 2.2. 🧮 Hậu kiểm toán học (Post-Validation)
Sau khi AI trả JSON, backend phải **tự tính lại toàn bộ** bằng Python thuần (không gọi AI, không dùng thư viện bản đồ trả phí):
- Khoảng cách giữa hai điểm liên tiếp: `distance_km = haversine(a, b) * 1.3` (hệ số đường vòng đô thị `ROUTE_FACTOR = 1.3`).
- Phương tiện và **chi phí di chuyển cho cả nhóm** theo bảng giá cấu hình (Mục 10.4).
- Thời gian di chuyển, giờ bắt đầu/kết thúc từng điểm, đối chiếu giờ mở cửa.
- Chi phí vé/ăn uống × số người, lưu trú, **tổng chi phí chuyến đi**, trạng thái ngân sách.
- Tiền tệ luôn là `int` (VND). Không dùng `float` cho tiền ở bất kỳ tầng nào (DB: `BIGINT`/`INTEGER`).

### 2.3. 🚪 Không bắt buộc đăng nhập (Zero-Friction)
- Không có bảng `users`, không có màn hình đăng nhập trong MVP.
- Người dùng bấm "Tạo lịch trình" và nhận kết quả ngay, kèm `share_code` ngắn **8 ký tự** dạng `dl-xxxxx` (VD: `dl-9x2k1`).
- Bất kỳ ai có link `/t/{share_code}` đều xem được (read-only).
- Quyền **tính lại tại chỗ** dùng `owner_token` bí mật, trả về **đúng một lần** khi tạo và lưu ở `localStorage`; DB chỉ lưu bản băm SHA-256. Không có token thì recalculate sẽ **fork** thành lịch trình mới, không bao giờ sửa link của người khác.

### 2.4. Các nguyên tắc kỹ thuật bổ trợ (bắt buộc)
| # | Nguyên tắc |
|---|---|
| 2.4.1 | **Async toàn bộ** ở backend: không gọi I/O đồng bộ (`requests`, `psycopg2`, `time.sleep`) trong request path. |
| 2.4.2 | **Phân lớp nghiêm ngặt**: `api` → `services` → `repositories`/`clients`. Router không chứa business logic, service không viết SQL thô ngoài repository. |
| 2.4.3 | **Hàm thuần cho toán học**: `geo.py`, `cost_calculator.py`, `scheduler.py` không có I/O, nên test được 100%. |
| 2.4.4 | **Deterministic**: cùng một input AI (đã cố định) thì kết quả hậu kiểm phải giống hệt nhau. |
| 2.4.5 | **Luôn trả được kết quả**: Gemini lỗi thì dùng `fallback_planner` (thuật toán greedy, Mục 9.6). |
| 2.4.6 | **Phiên bản hóa**: mỗi lịch trình lưu `prompt_version`, `pricing_version`, `model_name` để truy vết. |

---

## 3. Kiến trúc & Tech Stack

### 3.1. Tech Stack (cố định)

| Tầng | Công nghệ | Phiên bản tối thiểu | Ghi chú |
|---|---|---|---|
| Backend runtime | Python | 3.11+ | Quản lý deps bằng `uv` (hoặc `pip` + `pyproject.toml`) |
| Web framework | FastAPI | 0.115+ | Uvicorn (ASGI), `--workers` theo CPU |
| ORM | SQLAlchemy (Async) | 2.0+ | Style `Mapped[...]`, `AsyncSession` |
| DB driver | asyncpg | 0.29+ | URL: `postgresql+asyncpg://` |
| Validation | Pydantic v2 + `pydantic-settings` | 2.7+ | Mọi I/O đều qua schema |
| Schema DB | SQL thuần `backend/db/schema.sql` | – | Idempotent, nguồn sự thật của schema trong MVP (Alembic xem xét khi có production data) |
| Seed | `backend/db/seed.py` (asyncpg) | – | Idempotent, UUID v5 ổn định |
| Cache / Rate limit | Redis + `redis-py` (`redis.asyncio`) | Redis 7 | |
| HTTP client | `httpx.AsyncClient` | 0.27+ | Gọi Open-Meteo |
| AI SDK | Google GenAI SDK (`google-genai`) | 1.x | Model `gemini-2.5-flash`, dùng `response_schema` |
| Database | PostgreSQL | 16 | Extension: `pg_trgm` (`gen_random_uuid()` có sẵn từ PG13) |
| Frontend | Next.js (App Router) | 14+ | React Server Components |
| Ngôn ngữ FE | TypeScript | 5.x | `strict: true` |
| Styling | Tailwind CSS | 3.4+ | Mobile-first |
| Icons | Lucide React | latest | Không dùng thư viện icon khác |
| Thời tiết | Open-Meteo Forecast API | – | Miễn phí, không cần key |
| Container | Docker + Docker Compose | – | Dev & deploy |

### 3.2. Sơ đồ kiến trúc

```mermaid
flowchart LR
    U["Người dùng (Browser)"] --> FE["Next.js 14 App Router"]
    FE -->|"REST JSON /api/v1"| BE["FastAPI Backend"]
    BE --> PG[("PostgreSQL 16")]
    BE --> RD[("Redis 7")]
    BE -->|"httpx"| OM["Open-Meteo API"]
    BE -->|"google-genai"| GM["Gemini 2.5 Flash"]
```

### 3.3. Trách nhiệm từng thành phần

| Thành phần | Được phép | Không được phép |
|---|---|---|
| **PostgreSQL** | Lưu địa điểm, giờ mở cửa, lịch trình; lọc cứng ứng viên | — |
| **Redis** | Cache thời tiết, danh sách thành phố, lịch trình theo share_code; rate limit | Lưu dữ liệu vĩnh viễn |
| **Gemini** | Chọn/sắp xếp `place_id` trong pool; viết tip bản địa | Tạo địa điểm mới, tính tiền, tính khoảng cách, quyết định giờ giấc cuối cùng |
| **Python (post-validator)** | Tính lại toàn bộ số liệu, loại item vi phạm, tính tổng | Gọi AI để sửa số |
| **Next.js** | Render UI, SSR trang chia sẻ, lưu `owner_token` | Tính toán chi phí (chỉ hiển thị số từ backend) |

---

## 4. Cấu trúc thư mục chuẩn

### 4.1. Thư mục gốc (Monorepo)

```text
smarttrip-ai/
├── PROJECT_SPEC.md              # Tài liệu này (Source of Truth)
├── DEPLOYMENT_GUIDE.md          # Hướng dẫn deploy miễn phí 100% (Supabase + Upstash + Render + Vercel)
├── README.md                    # Hướng dẫn chạy nhanh
├── docker-compose.yml           # postgres, redis, backend, frontend
├── docker-compose.override.yml  # Cấu hình dev (hot reload, mount volume)
├── .env.example                 # Biến môi trường dùng chung cho compose
├── .gitignore
├── .editorconfig
├── Makefile                     # make dev | test | lint | migrate | seed
├── .github/
│   └── workflows/
│       ├── backend-ci.yml       # ruff + mypy + pytest
│       └── frontend-ci.yml      # eslint + tsc + build
├── backend/
└── frontend/
```

### 4.2. Backend (`/backend`)

```text
backend/
├── pyproject.toml                    # deps, ruff, mypy, pytest config (uv: package = false)
├── uv.lock
├── Dockerfile
├── .env.example
├── db/                               # Tài sản CSDL (SQL + seed), KHÔNG phải code runtime
│   ├── schema.sql                    # Schema PostgreSQL 16 (idempotent, auto-init bởi Docker)
│   ├── seed.py                       # Seed bất đồng bộ bằng asyncpg (idempotent, --dry-run, --only)
│   └── seed_data/
│       ├── __init__.py               # ALL_DESTINATIONS registry
│       ├── _types.py                 # PlaceSeed, DestinationSeed, hằng số ngày/nhóm/buổi
│       ├── da_lat.py                 # 30 địa điểm Đà Lạt
│       ├── da_nang.py                # 30 địa điểm Đà Nẵng (gồm Hội An)
│       └── phu_quoc.py               # 30 địa điểm Phú Quốc
├── app/
│   ├── __init__.py
│   ├── main.py                       # create_app(), lifespan (DB, Redis, httpx, Gemini), /api/health
│   │
│   ├── core/                         # Cấu hình & hạ tầng dùng chung
│   │   ├── __init__.py
│   │   ├── config.py                 # Settings (pydantic-settings)
│   │   ├── constants.py              # ROUTE_FACTOR=1.3, buổi, ngưỡng mưa 60%, bán kính cụm...
│   │   ├── pricing.py                # Bảng giá WALK/MOTORBIKE/TAXI + PRICING_VERSION
│   │   ├── database.py               # SQLAlchemy 2.0 async engine, get_session(), session_scope()
│   │   ├── redis.py                  # redis.asyncio client, get_redis(), ping/close
│   │   ├── logging.py                # Structured JSON logging
│   │   ├── errors.py                 # AppError, exception handlers, request-id middleware
│   │   └── rate_limit.py             # RedisRateLimiter (sliding window) — dependency
│   │
│   ├── db/
│   │   ├── __init__.py
│   │   └── base.py                   # DeclarativeBase, naming convention (khi cần ORM)
│   │
│   ├── models/                       # SQLAlchemy ORM models
│   │   ├── __init__.py
│   │   ├── destination.py
│   │   ├── place.py
│   │   ├── opening_hour.py
│   │   └── itinerary.py
│   │
│   ├── schemas/                      # Pydantic v2 (API contract + AI contract)
│   │   ├── __init__.py
│   │   ├── common.py                 # ErrorResponse, enums dùng chung
│   │   ├── destination.py            # DestinationOut
│   │   ├── place.py                  # Place, OpeningHour, SessionWindow
│   │   ├── weather.py                # SessionWeather, DailyWeather, WeatherForecast
│   │   └── itinerary.py              # ItineraryGenerateRequest, RecalculateRequest, ItineraryResponse, TripSummary, DayOut, ActivityOut, TransitFromPrev…
│   │
│   ├── routers/
│   │   ├── __init__.py
│   │   ├── deps.py                   # get_itinerary_service, weather/AI từ app.state
│   │   └── itinerary_router.py       # /api/destinations, /api/itineraries/*, /api/places/alternatives
│   │
│   ├── services/                     # Business logic
│   │   ├── __init__.py
│   │   ├── itinerary_service.py      # Điều phối pipeline, lưu/đọc/recalculate/alternatives (Mục 6)
│   │   ├── weather_service.py        # Open-Meteo hourly → 3 buổi, cache Redis 6h
│   │   ├── place_filter_service.py   # Lọc cứng theo (ngày, buổi) + bản mirror Python
│   │   ├── optimizer_service.py      # Khoảng cách, di chuyển, gom cụm, hạ bậc ngân sách
│   │   ├── ai_planner_service.py     # Ứng viên ≤30 + alias, prompt, response_schema, Gemini, post_validate, fallback
│   │   ├── scheduler.py              # Giờ bắt đầu/kết thúc, giờ mở cửa, không I/O
│   │   └── share_code.py             # share_code 8 ký tự, owner_token, slot_id
│   │
│   ├── repositories/                 # Truy cập DB (SQLAlchemy queries)
│   │   ├── __init__.py
│   │   ├── destination_repo.py
│   │   ├── place_repo.py             # Câu lọc cứng (Mục 7)
│   │   └── itinerary_repo.py         # INSERT … ON CONFLICT (share_code) DO NOTHING, update_plan
│   │
│   ├── utils/
│   │   ├── __init__.py
│   │   ├── geo.py                    # haversine_km()
│   │   ├── time_utils.py             # day_of_week(), session_overlap_minutes() (qua đêm)
│   │   └── money.py                  # round_up_to_1000(), cost_tier_for()
│   │
│   └── prompts/
│       └── itinerary_system_v1.md    # System instruction (versioned); user prompt là JSON do code dựng
│
└── tests/
    ├── conftest.py                   # Fixtures: async DB, fake Redis, fake Gemini
    ├── factories.py                  # make_place(), hours(), lat_north() — dữ liệu test thuần
    ├── test_optimizer.py             # Mưa chiều, đóng cửa T2, qua đêm, gom cụm, hạ bậc ngân sách
    ├── test_ai_planner.py            # Gemini giả: enum, bịa/lặp/sai buổi, điểm khóa, rebalance, retry, fallback, scheduler
    ├── fixtures/
    │   ├── ai_plan_valid.json
    │   ├── ai_plan_hallucinated.json # Chứa place_id không tồn tại
    │   └── open_meteo_rainy.json
    ├── unit/
    │   ├── test_geo.py
    │   ├── test_cost_calculator.py
    │   ├── test_scheduler.py
    │   ├── test_post_validator.py
    │   ├── test_budget_planner.py
    │   ├── test_share_code.py
    │   └── test_fallback_planner.py
    └── integration/
        ├── test_place_filter_db.py   # SQL lọc cứng == bản Python trên DB seed (marker integration)
        ├── test_api.py               # E2E REST: generate/get/recalculate/fork/alternatives/lỗi/rate limit
        ├── test_trips_api.py
        └── test_rate_limit.py
```

### 4.3. Frontend (`/frontend`)

```text
frontend/
├── package.json
├── package-lock.json
├── next.config.mjs                   # NEXT_STANDALONE=1 -> output: "standalone"
├── tsconfig.json                     # strict: true, paths: "@/*" -> "./src/*"
├── tailwind.config.ts
├── postcss.config.mjs
├── .eslintrc.json
├── Dockerfile                        # Multi-stage (node:20-alpine, standalone)
├── .dockerignore
├── .env.example
├── public/
│   └── .gitkeep
└── src/
    ├── app/
    │   ├── layout.tsx                # Root layout (Be Vietnam Pro, ToastProvider, metadataBase)
    │   ├── globals.css               # Tailwind directives, safe-area & no-scrollbar utilities
    │   ├── page.tsx                  # Trang chủ (SSR nạp GET /api/destinations + TripForm)
    │   ├── error.tsx                 # Error boundary toàn cục
    │   ├── not-found.tsx             # Trang 404 chung
    │   ├── t/
    │   │   └── [shareCode]/
    │   │       └── page.tsx          # Redirect ngắn /t/{code} -> /trip/{code}
    │   └── trip/
    │       └── [shareCode]/
    │           ├── page.tsx          # Trang chi tiết & chia sẻ (SSR + generateMetadata động)
    │           ├── opengraph-image.tsx # Ảnh OG 1200×630 động khi chia sẻ Zalo/FB/Messenger
    │           ├── loading.tsx       # Skeleton SSR
    │           └── not-found.tsx     # 404 khi mã lịch trình không tồn tại/hết hạn
    │
    ├── components/
    │   ├── ui/                       # UI primitives (mobile-first, accessible)
    │   │   ├── Button.tsx
    │   │   ├── Badge.tsx
    │   │   ├── BottomSheet.tsx       # Drawer trượt từ đáy màn hình (ESC, khóa cuộn nền)
    │   │   ├── ProgressOverlay.tsx   # Loading đa bước trực quan khi tạo lịch trình
    │   │   ├── Skeleton.tsx
    │   │   └── Toast.tsx             # Context + Toast thông báo nhanh
    │   ├── home/                     # Các thành phần của Trang chủ
    │   │   ├── TripForm.tsx          # Form tạo lịch trình thao tác 1 tay trên điện thoại
    │   │   ├── FormSection.tsx
    │   │   ├── DestinationPicker.tsx # Thẻ chọn Đà Lạt / Đà Nẵng / Phú Quốc
    │   │   ├── DateRangeFields.tsx   # Chọn ngày đi - ngày về (1–7 ngày) + preset nhanh
    │   │   ├── GroupTypePicker.tsx   # Cặp đôi, Gia đình có trẻ nhỏ, Nhóm bạn, Đi một mình
    │   │   ├── TravelerStepper.tsx   # Bộ tăng giảm số người (tự khóa khi Đi một mình/Cặp đôi)
    │   │   ├── BudgetField.tsx       # Thanh kéo + ô nhập VNĐ + chip gợi ý ngân sách
    │   │   ├── AdvancedOptions.tsx   # Tùy chọn nhịp độ (pace) & chi phí khách sạn/đêm
    │   │   └── RecentTrips.tsx       # Lịch trình vừa xem/tạo từ localStorage
    │   └── trip/                     # Các thành phần của Trang chi tiết lịch trình
    │       ├── TripView.tsx          # Điều phối state lịch trình (khóa ô, đổi điểm, tính lại)
    │       ├── TripHeader.tsx        # Tiêu đề điểm đến, ngày đi, nhóm khách, mã chia sẻ
    │       ├── BudgetHeader.tsx      # Thanh tiến độ (Xanh/Vàng/Đỏ) + 3 nhóm chi phí + nút chỉnh
    │       ├── BudgetSheet.tsx       # Bottom Sheet điều chỉnh ngân sách mục tiêu
    │       ├── OptimizationNotice.tsx # Hiển thị các bước hạ bậc ngân sách & cảnh báo hậu kiểm
    │       ├── DayTabs.tsx           # Tabs Ngày 1, Ngày 2...
    │       ├── WeatherCard.tsx       # Thẻ thời tiết đầu ngày + lời khuyên trang phục/di chuyển
    │       ├── Timeline.tsx          # Danh sách hoạt động theo buổi (Sáng / Chiều / Tối)
    │       ├── ActivityCard.tsx      # Card hoạt động: giờ, badge, giá, tip, Khóa, Đổi điểm, Chỉ đường
    │       ├── TransitLeg.tsx        # Chặng di chuyển từ điểm trước (km, phương tiện, cước phí)
    │       ├── AlternativesSheet.tsx # Bottom Sheet chọn điểm thay thế từ /api/places/alternatives
    │       ├── TipsCard.tsx          # Mẹo bản địa chung cho chuyến đi
    │       └── StickyActionBar.tsx   # Thanh cố định đáy: "Tạo lại các ô chưa khóa" & "Chia sẻ link nhóm"
    │
    └── lib/
        ├── types.ts                  # TypeScript interfaces khớp 1-1 với Pydantic schemas Backend
        ├── config.ts                 # API_INTERNAL_URL (SSR) / NEXT_PUBLIC_API_URL (Client)
        ├── api.ts                    # Client gọi REST API chuẩn hóa + ApiClientError
        ├── format.ts                 # Định dạng VNĐ, khoảng cách, thời lượng, ngày tháng, Google Maps URL
        ├── constants.ts              # Nhãn nhóm khách, buổi, phương tiện, danh mục, giới hạn form
        ├── weather.ts                # Ánh xạ mã WMO -> icon, mô tả & lời khuyên trang phục/di chuyển
        ├── storage.ts                # localStorage: smarttrip:owner_tokens & smarttrip:recent_trips
        └── share.ts                  # Chia sẻ qua Web Share API hoặc copy clipboard
```

---

## 5. Mô hình dữ liệu (PostgreSQL 16)

> [!IMPORTANT]
> **Nguồn sự thật của schema là file [`backend/db/schema.sql`](backend/db/schema.sql)** (idempotent). Mục này mô tả các quy ước; nếu có khác biệt thì phải sửa cả hai nơi trong cùng một PR.

### 5.1. Sơ đồ ER

```mermaid
erDiagram
    DESTINATIONS ||--o{ PLACES : has
    PLACES ||--o{ PLACE_OPENING_HOURS : has
    DESTINATIONS ||--o{ ITINERARIES : for

    DESTINATIONS {
        uuid id PK
        varchar name
        varchar slug UK
        float8 center_lat
        float8 center_lng
        int default_daily_transit_vnd
        bool is_active
    }
    PLACES {
        uuid id PK
        uuid destination_id FK
        varchar name
        place_category category
        bool is_indoor
        weather_tag weather_tag
        float8 lat
        float8 lng
        int avg_cost_per_person_vnd
        cost_tier cost_tier
        smallint avg_duration_mins
        text_array suitable_for
        text_array best_sessions
        numeric rating
        bool is_active
    }
    PLACE_OPENING_HOURS {
        bigserial id PK
        uuid place_id FK
        smallint day_of_week
        time open_time
        time close_time
        bool is_closed
    }
    ITINERARIES {
        uuid id PK
        varchar share_code UK
        uuid destination_id FK
        date start_date
        date end_date
        smallint num_travelers
        travel_group_type travel_group_type
        bigint budget_target_vnd
        bigint estimated_total_vnd
        jsonb weather_snapshot
        jsonb plan_data
        timestamptz created_at
    }
```

### 5.2. Kiểu ENUM & giá trị cố định

| Kiểu | Giá trị |
|---|---|
| `place_category` | `ATTRACTION`, `RESTAURANT`, `CAFE`, `NIGHTLIFE` |
| `weather_tag` | `INDOOR` (trong nhà kín), `OUTDOOR` (ngoài trời), `COVERED` (có mái che / bán mở) |
| `cost_tier` | `FREE`, `BUDGET`, `MODERATE`, `LUXURY` |
| `travel_group_type` | `SOLO`, `COUPLE`, `FAMILY`, `FRIENDS` |
| `budget_status` | `WITHIN`, `TIGHT`, `OVER` |
| `generated_by` | `AI`, `FALLBACK` |
| `suitable_for` (TEXT[]) | tập con của `SOLO`, `COUPLE`, `FAMILY`, `FRIENDS`, `ALL` (khác rỗng; `ALL` = mọi nhóm) |
| `best_sessions` (TEXT[]) | tập con của `MORNING` (06–11h), `NOON` (11–14h), `AFTERNOON` (14–17h), `EVENING` (17–21h), `NIGHT` (21h–02h) |

### 5.3. Quy ước bắt buộc

| # | Quy ước | Cơ chế đảm bảo |
|---|---|---|
| D1 | **Tiền** là VND số nguyên (`INTEGER`/`BIGINT`) | Kiểu cột + CHECK ≥ 0 |
| D2 | **`cost_tier` khớp đơn giá**: `FREE` = 0 · `BUDGET` = 1–150.000 · `MODERATE` = 150.001–500.000 · `LUXURY` > 500.000 | `ck_places_cost_tier`; seed tự tính tier từ giá |
| D3 | **`is_indoor` = (`weather_tag = 'INDOOR'`)** | Cột `GENERATED ALWAYS … STORED` (không thể lệch) |
| D4 | **Lọc buổi mưa** (`prefer_indoor`) dùng `is_indoor OR weather_tag = 'COVERED'` | Quy ước code (`place_repo`) |
| D5 | **`day_of_week`: 0 = Chủ Nhật … 6 = Thứ Bảy** (trùng `EXTRACT(DOW)` của PostgreSQL và `Date.getDay()` của JS; Python dùng `date.isoweekday() % 7`) | CHECK 0–6 |
| D6 | **Mỗi địa điểm có đủ 7 ngày** trong `place_opening_hours`; ngày nghỉ là 1 dòng `is_closed = TRUE` (giờ NULL) | `ck_poh_times`, `uq_poh_slot NULLS NOT DISTINCT`, seed tự kiểm tra |
| D7 | **Nhiều khung giờ/ngày** được phép (nghỉ trưa); **qua đêm** khi `close_time < open_time` (VD 18:00–02:00); **24h** = 00:00–23:59 | Quy ước + seed kiểm tra chồng lấn |
| D8 | **`place_id` là UUID**; seed dùng **UUID v5 ổn định** từ `slug` + `key` nên chạy lại không sinh trùng | `seed.py` |
| D9 | **Không xóa cứng địa điểm**; địa điểm bị loại khỏi seed thì `is_active = FALSE` | `seed.py` |
| D10 | **`share_code`** khớp `^dl-[a-z0-9]{5,9}$`, `VARCHAR(12)`, UNIQUE | `ck_itin_share_code_format` |
| D11 | **Nhóm du khách khớp số người**: `SOLO` = 1, `COUPLE` = 2, `FAMILY`/`FRIENDS` ≥ 2 | `ck_itin_group_size` |
| D12 | **Độ dài chuyến** ≤ 7 ngày (`end_date − start_date ≤ 6`) | `ck_itin_dates` |

### 5.4. Bảng `destinations`

| Cột | Kiểu | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `name` | `VARCHAR(100)` | NOT NULL | "Đà Lạt" |
| `slug` | `VARCHAR(60)` | UNIQUE, kebab-case | `da-lat`, `da-nang`, `phu-quoc` (dùng trong API & cache key) |
| `center_lat`, `center_lng` | `DOUBLE PRECISION` | CHECK tọa độ | Tâm điểm đến: gọi Open-Meteo, tính bán kính |
| `default_daily_transit_vnd` | `INTEGER` | ≥ 0 | Chi phí đi lại nội đô tham chiếu **/người/ngày**, dùng cho dự trù ngân sách (Mục 6.3) |
| `is_active` | `BOOLEAN` | DEFAULT TRUE | |
| `created_at`, `updated_at` | `TIMESTAMPTZ` | trigger `set_updated_at` | |

### 5.5. Bảng `places`

| Cột | Kiểu | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `destination_id` | `UUID` | FK → `destinations` ON DELETE CASCADE | |
| `name` | `VARCHAR(200)` | UNIQUE theo `destination_id` | |
| `category` | `place_category` | NOT NULL | |
| `is_indoor` | `BOOLEAN` | GENERATED từ `weather_tag` | D3 |
| `weather_tag` | `weather_tag` | NOT NULL | |
| `lat`, `lng` | `DOUBLE PRECISION` | CHECK tọa độ | |
| `address` | `VARCHAR(300)` | | |
| `avg_cost_per_person_vnd` | `INTEGER` | ≥ 0 | Vé vào cửa hoặc giá ăn/uống trung bình **/người** |
| `cost_tier` | `cost_tier` | khớp giá (D2) | |
| `avg_duration_mins` | `SMALLINT` | 15–600 | Thời lượng tham quan trung bình |
| `suitable_for` | `TEXT[]` | tập con nhóm, khác rỗng | |
| `best_sessions` | `TEXT[]` | tập con buổi, khác rỗng | Gợi ý cho AI & fallback planner |
| `rating` | `NUMERIC(2,1)` | 0–5 | |
| `short_description` | `VARCHAR(500)` | | Mô tả trung lập, được gửi cho AI |
| `is_active` | `BOOLEAN` | DEFAULT TRUE | |
| `created_at`, `updated_at` | `TIMESTAMPTZ` | trigger | |

**Index:** `ix_places_hard_filter (destination_id, category, weather_tag, avg_cost_per_person_vnd) WHERE is_active`, `ix_places_destination_indoor`, `ix_places_destination_cost_tier`, `ix_places_geo (lat, lng)`, GIN `suitable_for`, GIN `best_sessions`, GIN trigram `name`.

### 5.6. Bảng `place_opening_hours`

| Cột | Kiểu | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `BIGSERIAL` | PK | |
| `place_id` | `UUID` | FK → `places` ON DELETE CASCADE | |
| `day_of_week` | `SMALLINT` | 0–6 (D5) | |
| `open_time`, `close_time` | `TIME` | NULL khi `is_closed` | D7 |
| `is_closed` | `BOOLEAN` | DEFAULT FALSE | |

**Index:** `uq_poh_slot UNIQUE NULLS NOT DISTINCT (place_id, day_of_week, open_time)`, `ix_poh_open_by_day (day_of_week, place_id) INCLUDE (open_time, close_time) WHERE NOT is_closed`, `ix_poh_closed_by_day … WHERE is_closed`.

### 5.7. Bảng `itineraries`

| Cột | Kiểu | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `share_code` | `VARCHAR(12)` | UNIQUE, D10 | `dl-9x2k1` |
| `destination_id` | `UUID` | FK ON DELETE RESTRICT | |
| `start_date`, `end_date` | `DATE` | D12 | |
| `num_travelers` | `SMALLINT` | 1–20, D11 | |
| `travel_group_type` | `travel_group_type` | D11 | |
| `budget_target_vnd` | `BIGINT` | > 0 | Ngân sách người dùng nhập (cả nhóm) |
| `estimated_total_vnd` | `BIGINT` | ≥ 0 | Tổng chi phí **do hậu kiểm Python tính** |
| `weather_snapshot` | `JSONB` | object | Thời tiết tại thời điểm tạo |
| `plan_data` | `JSONB` | object | `ItineraryOut` đã hậu kiểm (snapshot bất biến) |
| `created_at` | `TIMESTAMPTZ` | DEFAULT now() | |
| `owner_token_hash` | `CHAR(64)` | hex SHA-256 | *Bổ sung theo spec*: quyền xóa không cần đăng nhập |
| `budget_status` | `budget_status` | | *Bổ sung* |
| `generated_by` | `generated_by` | | *Bổ sung*: `AI` / `FALLBACK` |
| `expires_at` | `TIMESTAMPTZ` | DEFAULT now() + 180 ngày | *Bổ sung* |
| `deleted_at` | `TIMESTAMPTZ` | NULL | *Bổ sung*: soft delete |

**Index:** UNIQUE `share_code`, `(destination_id, created_at DESC)`, `(created_at DESC)`, `(expires_at) WHERE deleted_at IS NULL`.

> [!NOTE]
> `plan_data` được lưu như **snapshot bất biến**, kèm `prompt_version`, `pricing_version` và `model_name` bên trong JSON. Kể cả khi giá trong `places` thay đổi, link chia sẻ vẫn hiển thị đúng số liệu tại thời điểm tạo.

### 5.8. Dữ liệu seed (Giai đoạn 1)

| Điểm đến | slug | Địa điểm | ATTRACTION / RESTAURANT / CAFE / NIGHTLIFE | INDOOR / COVERED / OUTDOOR | Đóng cửa T2 |
|---|---|---|---|---|---|
| Đà Lạt | `da-lat` | 30 | 16 / 7 / 4 / 3 | 10 / 10 / 10 | 3 |
| Đà Nẵng | `da-nang` | 30 | 15 / 7 / 4 / 4 | 12 / 8 / 10 | 3 |
| Phú Quốc | `phu-quoc` | 30 | 16 / 7 / 2 / 5 | 10 / 8 / 12 | 3 |

Lệnh: `python db/seed.py [--with-schema] [--only <slug>] [--dry-run]` (chạy từ `backend/`). Seed **luôn kiểm tra dữ liệu trước khi ghi**: tọa độ ≤ 50 km từ tâm, tier khớp giá, đủ 4 category, đủ 7 ngày, khung giờ không chồng lấn và đủ dài cho `avg_duration_mins`.

---

## 6. Pipeline tạo lịch trình

### 6.1. Luồng tổng thể

```mermaid
sequenceDiagram
    participant FE as Next.js
    participant API as FastAPI /trips
    participant RL as Redis (Rate limit)
    participant BP as BudgetPlanner
    participant WX as WeatherService
    participant DB as PostgreSQL
    participant AI as Gemini 2.5 Flash
    participant PV as PostValidator

    FE->>API: POST /api/v1/trips
    API->>RL: Kiểm tra quota IP
    API->>DB: Lấy destination theo slug (active?)
    API->>BP: Tính chi phí tối thiểu, cost cap / place
    BP-->>API: BUDGET_TOO_LOW (422) hoặc caps
    API->>WX: Dự báo theo ngày (cache Redis 3h)
    WX-->>API: DailyWeather[] (is_rainy, temp, ...)
    API->>DB: Lọc cứng candidate pool theo từng ngày
    DB-->>API: PlaceCandidate[] mỗi ngày
    API->>AI: Prompt + response_schema (enum place_id)
    AI-->>API: AIPlan JSON
    API->>PV: Hậu kiểm & tính lại toàn bộ
    PV-->>API: ItineraryOut + warnings
    alt Vượt ngân sách > 5% và còn lượt retry
        API->>DB: Lọc lại với cost cap × 0.7
        API->>AI: Gọi lại 1 lần
        API->>PV: Hậu kiểm lại
    end
    API->>DB: INSERT itineraries (share_code, plan)
    API-->>FE: 201 {share_code, owner_token, itinerary}
```

### 6.2. Các bước chi tiết

| Bước | Thành phần | Mô tả | Lỗi |
|---|---|---|---|
| 1 | `core/rate_limit.py` | Rate limit 10/giờ/IP (Mục 13.2) | `429 RATE_LIMITED` |
| 2 | `schemas/trip_request.py` | Validate input bằng Pydantic | `422 VALIDATION_ERROR` |
| 3 | `destination_repo` | Điểm đến tồn tại và `is_active` | `404 DESTINATION_NOT_SUPPORTED` |
| 4 | `budget_planner` | Tính chi phí sàn và `max_cost_per_person` (Mục 6.3) | `422 BUDGET_TOO_LOW` |
| 5 | `weather_service` | Lấy thời tiết từng ngày, gắn `is_rainy`, `is_hot` | Lỗi API: `weather=unknown` + warning, **không** chặn |
| 6 | `place_filter_service` | Lọc cứng SQL theo từng ngày (Mục 7) | Pool < ngưỡng: `422 INSUFFICIENT_PLACES` |
| 7 | `ai_planner_service` | Gọi Gemini với dynamic schema (Mục 9) | Lỗi/timeout: `fallback_planner` |
| 8 | `post_validator` | Hậu kiểm và tính lại toàn bộ (Mục 10) | — |
| 9 | `trip_orchestrator` | Retry tối đa 1 lần nếu `over` hoặc hậu kiểm hỏng nặng | — |
| 10 | `itinerary_service` | Sinh `share_code`, `owner_token`, lưu DB, cache Redis | Trùng code: sinh lại (tối đa 5 lần) |

**Giới hạn cứng:** tổng số lần gọi Gemini cho một request ≤ **2**. Tổng thời gian xử lý mục tiêu **p95 ≤ 25 giây**.

### 6.3. Phân bổ ngân sách (`budget_planner.py`)

Ký hiệu: `B` = `budget_target_vnd` (cả nhóm), `G` = `num_travelers`, `D` = `end_date − start_date + 1`, `N = D − 1` = số đêm.

```text
rooms               = ceil(G / 2)
accommodation_cost  = rooms × N × accommodation_per_room_night_vnd    # người dùng nhập, mặc định 0
transport_reserve   = destination.default_daily_transit_vnd × G × D
activity_budget     = B − accommodation_cost − transport_reserve
per_person_per_day  = activity_budget / G / D
max_cost_per_person = floor(per_person_per_day × 0.5)    # một điểm không vượt 50% ngân sách/người/ngày

min_meal_cost/day   = 2 × (giá RESTAURANT active rẻ nhất của destination) × G
floor_cost          = accommodation_cost + transport_reserve + D × min_meal_cost/day
Nếu floor_cost > B  → 422 BUDGET_TOO_LOW (trả về `details.min_budget_vnd = floor_cost`)
```

---

## 7. Lọc cứng bằng Database

### 7.1. Quy tắc lọc (áp dụng cho **từng (ngày, buổi)**)

| # | Điều kiện | Nguồn |
|---|---|---|
| F1 | `places.destination_id = :destination_id AND places.is_active` | Request (`destination_slug`) |
| F2 | **Không** có dòng `is_closed` vào `day_of_week` của ngày đó **và** một khung giờ giao với buổi (`MORNING` 07:00–11:30 · `AFTERNOON` 13:00–17:30 · `EVENING` 18:00–22:30) **liên tục ≥ min(avg_duration_mins, 60) phút**. Khung qua đêm (`close < open`) tính tới 24:00; phần đuôi sau 00:00 của khung qua đêm **ngày hôm trước** cũng được tính | `place_opening_hours` |
| F3 | Nếu buổi đó `prefer_indoor = true` thì `is_indoor = TRUE OR weather_tag = 'COVERED'`; sắp xếp điểm trong nhà hoàn toàn lên trước | Open-Meteo (Mục 8.2) |
| F4 | Khoảng cách Haversine tới tâm điểm đến ≤ `MAX_RADIUS_KM` (mặc định 50 km; bounding box trước, Haversine sau) | Tọa độ |
| F5 | `avg_cost_per_person_vnd ≤ :max_cost_per_person` | `budget_planner` |
| F6 | `suitable_for @> ARRAY[:travel_group_type] OR 'ALL' = ANY(suitable_for)` | Request |
| F7 | Xếp hạng (ORDER BY): `(prefer_indoor AND is_indoor) DESC`, `rating DESC NULLS LAST`, `name` | — |
| F8 | Giới hạn pool/ngày: **≤ 20 điểm** thuộc `ATTRACTION`/`CAFE`/`NIGHTLIFE` + **≤ 8 điểm** `RESTAURANT` | Kiểm soát token |

**Ngưỡng tối thiểu:** mỗi ngày phải có ≥ 4 điểm không phải `RESTAURANT` và ≥ 2 `RESTAURANT`, nếu không thì trả `INSUFFICIENT_PLACES`.

### 7.2. Câu SQL tham chiếu (`place_repo.py`)

```sql
WITH day_slots AS (
  SELECT h.place_id,
         h.open_time,
         CASE WHEN h.close_time < h.open_time THEN TIME '23:59' ELSE h.close_time END AS close_eff
  FROM place_opening_hours h
  WHERE h.day_of_week = :dow            -- 0 = CN … 6 = T7, = EXTRACT(DOW FROM :date)
    AND NOT h.is_closed
)
SELECT p.id, p.name, p.category, p.weather_tag, p.lat, p.lng,
       p.avg_cost_per_person_vnd, p.cost_tier, p.avg_duration_mins,
       p.best_sessions, p.rating, p.short_description,
       6371.0088 * 2 * ASIN(SQRT(
         POWER(SIN(RADIANS(p.lat - :c_lat) / 2), 2) +
         COS(RADIANS(:c_lat)) * COS(RADIANS(p.lat)) *
         POWER(SIN(RADIANS(p.lng - :c_lng) / 2), 2)
       )) AS dist_center_km
FROM places p
WHERE p.destination_id = :destination_id
  AND p.is_active
  AND (:is_rainy = FALSE OR p.weather_tag IN ('INDOOR', 'COVERED'))
  AND p.avg_cost_per_person_vnd <= :max_cost_per_person
  AND p.suitable_for @> ARRAY[:travel_group_type]::text[]
  AND p.lat BETWEEN :min_lat AND :max_lat
  AND p.lng BETWEEN :min_lng AND :max_lng
  AND NOT EXISTS (
        SELECT 1 FROM place_opening_hours c
        WHERE c.place_id = p.id AND c.day_of_week = :dow AND c.is_closed)
  AND EXISTS (
        SELECT 1 FROM day_slots s
        WHERE s.place_id = p.id
          AND s.open_time < :day_end
          AND s.close_eff > :day_start
          AND EXTRACT(EPOCH FROM (LEAST(s.close_eff, :day_end) - GREATEST(s.open_time, :day_start))) / 60
              >= p.avg_duration_mins)
ORDER BY p.rating DESC NULLS LAST;
```

> [!NOTE]
> **Câu SQL chuẩn** nằm ở `PlaceRepository.fetch_available` ([place_repo.py](backend/app/repositories/place_repo.py)): một round-trip cho mọi (ngày, buổi) bằng `unnest(...)`. Bản thuần Python `filter_places_in_memory` + `time_utils.session_overlap_minutes` dùng cho hậu kiểm; test tích hợp `test_place_filter_db.py` bảo đảm hai bản **cho kết quả giống hệt nhau** trên dữ liệu seed. Câu SQL dưới đây là bản rút gọn cũ để tham khảo.

---

## 8. Tích hợp thời tiết (Open-Meteo)

> Triển khai: [`app/services/weather_service.py`](backend/app/services/weather_service.py).

### 8.1. Request (dự báo theo giờ)
```text
GET https://api.open-meteo.com/v1/forecast
  ?latitude={destination.center_lat}&longitude={destination.center_lng}
  &hourly=temperature_2m,precipitation_probability,weather_code
  &timezone=Asia/Ho_Chi_Minh
  &start_date={max(start_date, hôm nay)}&end_date={min(end_date, hôm nay + 15)}
```
- Timeout 8 giây (`OPEN_METEO_TIMEOUT_S`).
- **Cache Redis:** key `weather:{destination_slug}:{start_date}:{end_date}`, TTL **6 giờ** (`WEATHER_CACHE_TTL_S = 21600`). Lưu `WeatherForecast` dạng JSON; khi đọc từ cache thì `from_cache = true`.
- Redis lỗi thì **fail-open** (bỏ qua cache). Kết quả gọi API lỗi **không được cache**.

### 8.2. Gom theo buổi → `DailyWeather.sessions[]`

| Buổi | Khung giờ | Mẫu giờ được tính |
|---|---|---|
| `MORNING` | 07:00–11:30 | 07, 08, 09, 10, 11h |
| `AFTERNOON` | 13:00–17:30 | 13, 14, 15, 16, 17h |
| `EVENING` | 18:00–22:30 | 18, 19, 20, 21, 22h |

Quy tắc chọn mẫu: `start ≤ giờ < end`. Các giờ 12h và ngoài 07–22h **không** thuộc buổi nào.

Mỗi `SessionWeather` gồm: `hours_count`, `avg/min/max_temperature_c`, `avg/max_precipitation_probability`, `worst_weather_code` (mã WMO lớn nhất) và:

```python
prefer_indoor = avg_precipitation_probability >= 60   # so sánh trên giá trị CHƯA làm tròn
```

| Trường hợp | Xử lý |
|---|---|
| Ngày nằm ngoài tầm dự báo (> hôm nay + 15) hoặc trước hôm nay | `status = "UNAVAILABLE"`, mọi buổi `prefer_indoor = false`, **không gọi API**, warning `WEATHER_UNAVAILABLE` |
| Open-Meteo lỗi/timeout/dữ liệu lệch | Như trên + warning `WEATHER_API_ERROR`; **không chặn** việc tạo lịch trình |
| `worst_weather_code` có mưa nhưng xác suất trung bình < 60% | Không lọc cứng; chỉ hiển thị cảnh báo ở UI |

---

## 9. Tích hợp Gemini (AI Planner)

### 9.1. Cấu hình
| Tham số | Giá trị |
|---|---|
| SDK | `google-genai` (`from google import genai`) |
| Model | `gemini-2.5-flash` (đọc từ `GEMINI_MODEL`) |
| `response_mime_type` | `application/json` |
| `response_schema` | `types.Schema` sinh **động** theo request (Mục 9.3) |
| `temperature` | `0.4` |
| `max_output_tokens` | `8192` |
| Timeout | 45 giây |
| Retry | 1 lần với 429/5xx (exponential backoff 2s), tính vào giới hạn 2 lần gọi/request |

### 9.2. Dữ liệu gửi cho AI (`PlaceCandidate`)
Chỉ gửi đúng những gì AI cần để sắp xếp, gọn nhẹ:
```json
{
  "day_index": 1,
  "date": "2026-12-20",
  "weekday": "Chủ Nhật",
  "weather": { "status": "rainy", "temp_max": 26, "precip_prob": 80 },
  "candidates": [
    { "id": "p07", "name": "Bảo tàng Điêu khắc Chăm", "cat": "ATTRACTION", "wx": "INDOOR",
      "open": "07:30-17:00", "visit_min": 90, "lat": 16.0604, "lng": 108.2236,
      "sessions": ["MORNING", "AFTERNOON"], "price_level": "BUDGET" }
  ]
}
```
> AI **không** được nhận giá tiền dưới dạng có thể dùng để tính tổng. Chỉ gửi `price_level` (= `cost_tier`) để AI cân nhắc định tính.
>
> **Alias ngắn:** `place_id` trong DB là UUID (dài, dễ chép sai). Mỗi request, backend gán alias `p01`, `p02`… cho từng ứng viên, dùng alias trong prompt và `enum` của `response_schema`, rồi **ánh xạ ngược sang UUID** trước khi hậu kiểm. Alias lạ thì bị loại (V2).

### 9.3. Schema đầu ra AI (`AIPlan` + `build_response_schema`)

```python
class AIActivity(BaseModel):
    session: Literal["MORNING", "AFTERNOON", "EVENING"]
    place_id: str            # alias p01…pNN — enum động trong response_schema
    reason_to_visit: str     # tự cắt còn ≤ 200 ký tự (không làm hỏng cả kế hoạch)

class AIDay(BaseModel):
    date: date               # enum động = các ngày của chuyến
    theme: str               # ≤ 80 ký tự
    activities: list[AIActivity]

class AIPlan(BaseModel):
    days: list[AIDay]
    general_tips: list[str]  # ≤ 5
```

`build_response_schema(aliases, dates)` dựng `google.genai.types.Schema` với `enum` cho `place_id`, `session`, `date` và `property_ordering`. Gọi `client.aio.models.generate_content(model="gemini-2.5-flash", config=GenerateContentConfig(system_instruction, response_mime_type="application/json", response_schema, temperature=0.4, thinking_config=ThinkingConfig(thinking_budget=0)))`, có timeout 45 giây.

**Ứng viên gửi AI (`select_candidates`, ≤ `AI_MAX_CANDIDATES` = 30):** điểm khóa trước, sau đó lấy luân phiên theo từng buổi: điểm neo của cụm → 3 quán gần nhất → điểm tham quan và quán ăn theo rating → phần còn lại. Mỗi ứng viên có `place_id` (alias), tên, category, weather_tag, lat/lng, `duration_mins`, `cost_per_person_vnd`, rating, `best_sessions`, `open` (giờ mở cửa từng ngày), `note`. `sessions[].candidate_ids` cho biết ứng viên nào khả dụng ở buổi nào.

### 9.4. System instruction (`prompts/itinerary_system_v1.md`) – nội dung bắt buộc
1. Bạn là chuyên gia du lịch bản địa Việt Nam. Chỉ được dùng `place_id` có trong `candidates` của **đúng ngày** tương ứng.
2. Không được tạo địa điểm mới, không ghi giá tiền, không ghi khoảng cách.
3. Mỗi ngày: đúng 1 điểm `lunch` và 1 điểm `dinner` (chọn từ ứng viên có `cat` = `RESTAURANT`).
4. Sắp xếp theo cụm địa lý gần nhau (dựa vào `lat`/`lng`) để giảm di chuyển.
5. Tôn trọng `open` và `sessions`; ngày `is_hot` thì xếp điểm `OUTDOOR` vào `morning`/`evening`.
6. Nhịp độ: `relaxed` 3–4 điểm tham quan/ngày, `balanced` 4–5, `packed` 5–7 (chưa tính bữa ăn).
7. Không lặp lại một `place_id` trong cả chuyến.
8. `local_tip` ngắn gọn, thực tế (trang phục, giờ đẹp, món nên thử, mẹo tránh đông), tiếng Việt.

### 9.5. Kiểm soát chất lượng
- Mọi prompt đều lưu thành file có phiên bản (`_v1`, `_v2`). Mỗi itinerary lưu `prompt_version`.
- Log (không chứa PII): `request_id`, độ trễ, số token, số item bị loại ở hậu kiểm.

### 9.6. Fallback planner (`fallback_planner.py`)
Được dùng khi Gemini lỗi/timeout/JSON không parse được sau khi hết lượt retry:
1. Với mỗi ngày: chọn điểm khởi đầu là ứng viên `rating` cao nhất có `MORNING` trong `best_sessions`.
2. Lặp **nearest-neighbor** (theo `route_distance_km`) trong pool, chèn bữa trưa ~12:00 và bữa tối ~18:30 (`RESTAURANT` gần nhất).
3. Dừng khi đạt số điểm theo `pace` hoặc hết `day_end`.
4. `local_tip` lấy từ `short_description`. Đánh dấu `generated_by = "FALLBACK"`.
5. Output đi qua **cùng** `post_validator` như AI.

---

## 10. Hậu kiểm toán học (Post-Validation)

### 10.1. Danh sách kiểm tra (theo thứ tự)

| Mã | Kiểm tra | Hành động khi vi phạm | Warning code |
|---|---|---|---|
| V1 | JSON parse được và khớp `AIPlan` | Retry AI, hết lượt thì fallback | `AI_SCHEMA_INVALID` |
| V2 | `place_id` thuộc pool **của đúng ngày** | Loại item | `AI_INVALID_PLACE_REMOVED` |
| V3 | Không trùng `place_id` trong cả chuyến | Giữ lần xuất hiện đầu, loại các lần sau | `DUPLICATE_PLACE_REMOVED` |
| V4 | Buổi `prefer_indoor` thì không có `weather_tag = 'OUTDOOR'` | Loại item | `WEATHER_CONFLICT_REMOVED` |
| V5 | Kẹp `suggested_duration_min` vào `[0.5, 1.5] × avg_duration_mins` | Điều chỉnh | — |
| V6 | Tính lại lịch giờ (Mục 10.3), đối chiếu giờ mở cửa | Item không vừa khung thì loại | `OPENING_HOURS_CONFLICT_REMOVED` |
| V7 | Kết thúc ngày ≤ `day_end` | Loại item cuối cho tới khi hợp lệ | `DAY_OVERFLOW_TRIMMED` |
| V8 | Mỗi ngày có 1 bữa trưa + 1 bữa tối | Chèn `RESTAURANT` gần nhất hợp lệ từ pool | `MEAL_AUTO_INSERTED` |
| V9 | Tính lại toàn bộ chi phí (Mục 10.4–10.5) | — | — |
| V10 | So sánh ngân sách (Mục 10.6) | Retry với cost cap × 0.7 | `BUDGET_EXCEEDED` |

Nếu sau V2–V7 có > 40% item bị loại thì coi là **hỏng nặng**: retry AI (nếu còn lượt), không thì dùng fallback.

### 10.2. Khoảng cách (`utils/geo.py`)

```python
import math

EARTH_RADIUS_KM = 6371.0088
ROUTE_FACTOR = 1.3  # Bất biến (Mục 2.2)

def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))

def route_distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    return round(haversine_km(lat1, lng1, lat2, lng2) * ROUTE_FACTOR, 2)
```

### 10.3. Lịch giờ (`services/scheduler.py`)

```text
t = day_start (mặc định 08:00)
for item in day.items (theo thứ tự AI):
    leg      = compute_leg(prev_place, item.place, num_travelers)   # bỏ qua với item đầu tiên
    t        = t + leg.travel_minutes
    interval = khung giờ mở cửa phù hợp đầu tiên có close ≥ t + duration
    if interval is None: loại item (V6); continue
    start    = max(t, interval.open)          # chờ mở cửa nếu đến sớm
    end      = start + duration
    if end > day_end: loại item (V7); continue
    ghi start_time, end_time; t = end; prev_place = item.place
```

**Tốc độ & thời gian di chuyển:**

| Phương tiện | Tốc độ trung bình đô thị | Buffer |
|---|---|---|
| `walk` | 4.5 km/h | 0 phút |
| `bike` (xe ôm công nghệ) | 25 km/h | +5 phút (chờ xe) |
| `car4`, `car7` | 20 km/h | +7 phút (chờ xe) |

`travel_minutes = ceil(distance_km / speed_kmh × 60) + buffer`

### 10.4. Chi phí di chuyển cho nhóm (`core/pricing.py` + `optimizer_service.estimate_transit`)

```python
PRICING_VERSION = "2026.12-v2"
WALK_MAX_KM = 0.8
MOTORBIKE_MAX_KM = 3.0          # chỉ nhóm ≤ 2 người
# VND – base_fare đã gồm 2 km đầu
MOTORBIKE: base 13_000 + 4_800/km  (1 khách / xe -> số xe = số người)
TAXI_4   : base 29_000 + 10_500/km (4 chỗ)
TAXI_7   : base 34_000 + 13_000/km (7 chỗ)
SPEED_KMH = WALK 4.5 · MOTORBIKE 25 · TAXI 20 ;  BUFFER = 0 · 5 · 7 phút
```

**Thuật toán (deterministic):**
1. `d = road_distance_km(prev, cur) = round(haversine × 1.3, 2)`.
2. Chọn phương tiện: `d ≤ 0.8` → `WALK` (0đ) · `d ≤ 3.0` **và** `num_travelers ≤ 2` → `MOTORBIKE` · còn lại → `TAXI`.
3. Đội xe taxi: còn > 4 người thì thêm 1 xe 7 chỗ, phần còn lại ≤ 4 người dùng 1 xe 4 chỗ (1–4: 4 chỗ · 5–7: 7 chỗ · 8–11: 7+4 · 12–14: 7+7…).
4. `cost_vnd = round_up_to_1000(Σ giá các xe)`; `duration_min = ceil(d / speed × 60) + buffer`.
5. Có thể **ép** phương tiện (dùng khi hạ bậc); ép `MOTORBIKE` cho nhóm > 2 người thì bị từ chối (`ValueError`), còn trong plan thì bị bỏ qua.

`TransitEstimate = {mode, distance_km, duration_min, vehicles, cost_vnd}`.

### 10.5. Tổng chi phí

```text
item.cost_total_vnd     = place.avg_cost_per_person_vnd × num_travelers
entry_total             = Σ item.cost_total (category ∈ ATTRACTION, NIGHTLIFE)
food_total              = Σ item.cost_total (category ∈ RESTAURANT, CAFE)
transport_total         = Σ leg.cost_vnd
accommodation_total     = ceil(G/2) × (D−1) × accommodation_per_room_night_vnd   # mặc định 0
grand_total_vnd         = entry_total + food_total + transport_total + accommodation_total
per_person_vnd          = ceil(grand_total_vnd / G)
day.day_total_vnd       = Σ item.cost_total + Σ leg.cost của ngày đó (không gồm lưu trú)
```

> **Bất biến kiểm thử:** `grand_total_vnd == Σ day.day_total_vnd + accommodation_total`.

### 10.6. Trạng thái ngân sách

| `budget_status` | Điều kiện | Hành động |
|---|---|---|
| `WITHIN` | `grand_total ≤ budget` | Trả kết quả |
| `TIGHT` | `budget < grand_total ≤ budget × 1.05` | Trả kết quả + warning nhẹ |
| `OVER` | `grand_total > budget × 1.05` | Retry 1 lần với `max_cost_per_person × 0.7`; vẫn `OVER` thì trả kết quả + `BUDGET_EXCEEDED` (kèm số tiền vượt) |

### 10.7. Gom cụm theo buổi (`optimizer_service.build_session_clusters`)

| Bước | Quy tắc |
|---|---|
| Đầu vào | `candidates: {(ngày, buổi): [Place…]}` từ `PlaceFilterService` (đã lọc cứng) |
| Điểm neo | `ATTRACTION` (buổi `EVENING` nhận thêm `NIGHTLIFE`); xếp hạng: hợp buổi (`best_sessions`: MORNING ↔ MORNING, AFTERNOON ↔ NOON/AFTERNOON, EVENING ↔ EVENING/NIGHT) → `rating` → tên; **không dùng lại** điểm neo trong cả chuyến |
| Trần giá điểm neo | `max_anchor_cost_per_person = 50% × (ngân sách − lưu trú) / người / ngày`; bỏ điểm neo đắt hơn nếu còn lựa chọn khác |
| Liền mạch địa lý | Trong cùng ngày, ưu tiên (trước cả "hợp buổi") điểm neo cách điểm neo buổi trước ≤ **12 km** (`continuity_km`) |
| Vệ tinh | `RESTAURANT`/`CAFE` khả dụng cùng buổi, `road_distance_km(neo, quán) ≤ 3.5` |
| Nới bán kính | Nếu < 3 vệ tinh thì nới lên **6.0 km** (`expanded = true`) |
| Sắp xếp | Khoảng cách tăng dần → rating giảm dần |
| Lịch nháp | `draft_plan_from_clusters`: mỗi buổi = neo + 1 quán gần nhất (sáng → `RESTAURANT` ăn trưa, chiều → `CAFE`, tối → `RESTAURANT` ăn tối), không lặp địa điểm. Dùng làm **fallback planner** (Mục 9.6) |

### 10.8. Hạ bậc ngân sách (`optimizer_service.rebalance_budget`)

Kích hoạt khi `compute_plan_cost(plan).total_vnd > budget_target_vnd`. Mỗi bước tính lại **toàn bộ** chi phí (gồm cả các chặng bị ảnh hưởng) và chọn phương án **tiết kiệm nhiều nhất** trong cấp hiện tại; **dừng ngay** khi tổng ≤ ngân sách.

| Cấp | Hành động (`action`) | Điều kiện |
|---|---|---|
| 1 | `SWAP_FOOD_TO_BUDGET` | Quán `RESTAURANT`/`CAFE` tier `MODERATE`/`LUXURY` → quán **cùng loại**, tier `BUDGET`, khả dụng cùng (ngày, buổi), chưa có trong plan, cách quán cũ ≤ **1.5 km** |
| 2 | `TAXI_TO_MOTORBIKE` | Chặng `TAXI` có `distance_km ≤ 3.5`, **chỉ** nhóm ≤ 2 người |
| 3 | `SWAP_ATTRACTION_TO_FREE` | `ATTRACTION` thu phí → `ATTRACTION` miễn phí **cùng cụm** (cùng ngày/buổi, ≤ 3.5 km), chưa có trong plan |

- Thứ tự: 1 → 2 → 3; nếu hết một lượt mà vẫn vượt và có thay đổi thì lặp lại từ cấp 1.
- 🔒 **Hoạt động `is_locked = true` không bao giờ bị thay thế.** Chặng di chuyển tới nó vẫn có thể đổi phương tiện.
- Không sửa plan đầu vào. Kết quả là `RebalanceResult {plan, total_before_vnd, total_after_vnd, steps[], within_budget}`. Nếu `within_budget = false` thì thêm warning `BUDGET_EXCEEDED` (Mục 10.6).

---

## 11. Đặc tả REST API

**Base URL:** `/api` · **Content-Type:** `application/json` · **Docs tự sinh:** `/docs` (tắt khi `APP_ENV=production`) · Triển khai: [`app/routers/itinerary_router.py`](backend/app/routers/itinerary_router.py), [`app/main.py`](backend/app/main.py).

### 11.1. Danh sách endpoint

| Method | Path | Mô tả | Auth | Rate limit (sliding window / IP) |
|---|---|---|---|---|
| `GET` | `/health` (và `/api/health`) | Kiểm tra trực tiếp PostgreSQL + Redis (`200` khi cả hai `up`, `503` khi lỗi) + trạng thái AI | – | – |
| `GET` | `/api/destinations` | Điểm đến đang kích hoạt (cache Redis 24h) | – | – |
| `POST` | `/api/itineraries/generate` | Tạo lịch trình (AI + hậu kiểm), lưu DB, trả `201` | – | **10 / giờ** (`ai_generate`) |
| `GET` | `/api/itineraries/{share_code}` | Xem / chia sẻ (cache Redis 1h) | – | – |
| `POST` | `/api/itineraries/{share_code}/recalculate` | Giữ slot khóa, áp ngân sách mới, xếp lại phần còn lại | `X-Owner-Token` (tùy chọn) | `mode=ai`: chung 10 / giờ · `mode=fast`: 120 / giờ |
| `GET` | `/api/places/alternatives` | 4–5 điểm thay thế cùng buổi, ≤ 3 km | – | – |

### 11.2. `POST /api/itineraries/generate` – Request (`ItineraryGenerateRequest`)

```json
{
  "destination_slug": "da-lat",
  "start_date": "2026-12-08",
  "end_date": "2026-12-09",
  "num_travelers": 2,
  "travel_group_type": "COUPLE",
  "budget_target_vnd": 4000000,
  "accommodation_per_room_night_vnd": 600000,
  "pace": "balanced"
}
```

| Trường | Ràng buộc |
|---|---|
| `destination_slug` | kebab-case, có trong `destinations` và active (nếu không: `404 DESTINATION_NOT_SUPPORTED`) |
| `start_date` / `end_date` | `start ≥ hôm nay (VN)`, `≤ hôm nay + 365`; `end ≥ start`; tối đa 7 ngày |
| `num_travelers` | 1…20; khớp `travel_group_type` (`SOLO` = 1, `COUPLE` = 2, `FAMILY`/`FRIENDS` ≥ 2) |
| `budget_target_vnd` | 100.000 … 1.000.000.000 (cả nhóm). Thấp hơn chi phí sàn thì trả `422 BUDGET_TOO_LOW` kèm `details.min_budget_vnd` |
| `accommodation_per_room_night_vnd` | 0 … 50.000.000; phòng 2 người; 0 = không tính lưu trú |
| `pace` | `relaxed` (≤ 2 hoạt động/buổi) · `balanced` (≤ 3) · `packed` (≤ 4) |
| Trường lạ | Bị từ chối (`extra="forbid"`) |

### 11.3. Response chuẩn (`ItineraryResponse`)

```json
{
  "share_code": "dl-9x2k1",
  "share_url": "http://localhost:3000/trip/dl-9x2k1",
  "owner_token": "ot_4f8c…",            // CHỈ có khi tạo mới / fork
  "forked_from": null,
  "trip_summary": {
    "destination": { "slug": "da-lat", "name": "Đà Lạt" },
    "start_date": "2026-12-08", "end_date": "2026-12-09", "num_days": 2,
    "num_travelers": 2, "travel_group_type": "COUPLE", "pace": "balanced",
    "accommodation_per_room_night_vnd": 600000,
    "budget_target_vnd": 4000000, "estimated_total_vnd": 3125000,
    "per_person_vnd": 1562500, "remaining_vnd": 875000, "budget_status": "WITHIN",
    "cost_breakdown": { "food_vnd": 1150000, "tickets_vnd": 1260000,
                        "activities_vnd": 2410000, "transit_vnd": 115000,
                        "accommodation_vnd": 600000, "total_vnd": 3125000 },
    "generated_by": "AI", "model_name": "gemini-2.5-flash",
    "prompt_version": "v1", "pricing_version": "2026.12-v2",
    "general_tips": ["Mang áo khoác mỏng buổi tối"]
  },
  "days": [{
    "day_index": 1, "date": "2026-12-08", "weekday": "Thứ Ba", "theme": "Đồi thông & phố cổ",
    "weather_forecast": {
      "date": "2026-12-08", "status": "FORECAST",
      "sessions": [{ "session": "AFTERNOON", "start": "13:00:00", "end": "17:30:00",
                     "avg_temperature_c": 22.5, "avg_precipitation_probability": 78.4,
                     "worst_weather_code": 61, "prefer_indoor": true, "...": "..." }]
    },
    "activities": [{
      "slot_id": "s-1a2b3c4d", "order": 2, "session": "MORNING",
      "start_time": "08:33", "end_time": "09:48", "duration_mins": 75,
      "place_id": "6f1c2a9e-…", "name": "Dinh Bảo Đại (Dinh III)", "category": "ATTRACTION",
      "weather_tag": "INDOOR", "is_indoor": true, "lat": 11.9298, "lng": 108.4296,
      "address": "1 Triệu Việt Vương, Đà Lạt, Lâm Đồng", "rating": 4.3, "cost_tier": "BUDGET",
      "cost_per_person_vnd": 40000, "cost_total_vnd": 80000,
      "reason_to_visit": "Đi trước 9h để tránh đoàn khách, phòng làm việc của vua còn nguyên đồ gỗ.",
      "is_locked": false,
      "maps_url": "https://www.google.com/maps/search/?api=1&query=11.929800,108.429600",
      "transit_from_prev": { "mode": "MOTORBIKE", "distance_km": 2.1, "duration_mins": 11,
                             "vehicles": 2, "cost_vnd": 27000 }
    }],
    "activities_total_vnd": 1210000, "transit_total_vnd": 60000, "day_total_vnd": 1270000
  }],
  "budget_adjustments": [{ "level": 1, "action": "SWAP_FOOD_TO_BUDGET", "date": "2026-12-08",
                           "session": "EVENING", "before": "Le Rabelais (Dalat Palace)",
                           "after": "Nem nướng Bà Hùng", "saving_vnd": 2880000 }],
  "warnings": [{ "code": "AI_SLOT_UNAVAILABLE_REMOVED", "message": "…", "date": "2026-12-08", "slot_id": null }],
  "created_at": "2026-12-01T09:26:00Z", "updated_at": null
}
```

**Bất biến (được kiểm tra trong code):**
- `Σ days.day_total_vnd + accommodation_vnd == estimated_total_vnd`.
- `food_vnd + tickets_vnd == activities_vnd` (`food_vnd`: `RESTAURANT` + `CAFE`; `tickets_vnd`: `ATTRACTION` + `NIGHTLIFE`).
- `day_total = activities_total + transit_total`.
- `cost_total_vnd = cost_per_person_vnd × num_travelers`.
- Hoạt động đầu tiên của ngày có `transit_from_prev = null`.

### 11.4. `GET /api/itineraries/{share_code}`
Trả `ItineraryResponse` (không có `owner_token`). Không phân biệt hoa thường. Hết hạn hoặc đã xóa thì trả `404 ITINERARY_NOT_FOUND`.

### 11.5. `POST /api/itineraries/{share_code}/recalculate` – Request (`RecalculateRequest`)

```json
{
  "budget_target_vnd": 2500000,
  "locked_slot_ids": ["s-1a2b3c4d"],
  "replacements": [{ "slot_id": "s-9f8e7d6c", "place_id": "0b7e4d2c-…" }],
  "keep_unlocked": false,
  "mode": "ai"
}
```

| Trường | Ý nghĩa |
|---|---|
| `budget_target_vnd` | Ngân sách mới (từ thanh trượt / Bottom Sheet). Bỏ trống thì giữ ngân sách cũ |
| `locked_slot_ids` | Nếu gửi: **ghi đè** toàn bộ cờ khóa. Nếu `null`: giữ cờ `is_locked` hiện tại |
| `replacements` | Đổi nhanh 1 điểm (lấy từ `/places/alternatives`); slot giữ `slot_id`, đổi địa điểm và **tự khóa**. Địa điểm phải khả dụng đúng (ngày, buổi), nếu không: `422 PLACE_NOT_AVAILABLE` |
| `keep_unlocked` | `true` = giữ nguyên tất cả các ô chưa khóa ngoài `replacements`, không tự chèn hoạt động mới và bảo toàn trạng thái `is_locked` gốc (dùng khi đổi lẻ 1 điểm hoặc chỉ cập nhật ngân sách `mode=fast`) |
| `mode` | `ai`: Gemini xếp lại phần chưa khóa (tính vào quota 10/giờ) · `fast`: thuật toán deterministic, không gọi AI (dùng cho thanh trượt / đổi nhanh) |

**Quyền (Zero-Friction):** header `X-Owner-Token` đúng thì **cập nhật tại chỗ** (`200`, cùng `share_code`, có `updated_at`, xóa cache). Thiếu hoặc sai token thì **fork**: tạo lịch trình mới (`201`, `share_code` mới, `forked_from` = mã cũ, trả `owner_token` mới); link cũ không đổi.

Slot khóa luôn giữ nguyên địa điểm, ngày, buổi và vị trí trong buổi; AI nhận chúng qua `locked_activities` và backend **đặt lại** đúng ô dù AI trả gì.

### 11.6. `GET /api/places/alternatives`

`?share_code=dl-9x2k1&slot_id=s-1a2b3c4d&limit=5&radius_km=3`

- Ứng viên lấy từ **lọc cứng SQL** cho đúng (ngày, buổi) của slot, có `prefer_indoor` lấy từ thời tiết đã lưu.
- Cùng **vai trò** (ăn uống ↔ ăn uống, tham quan/đêm ↔ tham quan/đêm), chưa có trong lịch trình, `road_distance_km ≤ radius_km`.
- Sắp xếp: cùng category → gần nhất → rating.
- Mỗi phần tử có `distance_km` và `cost_delta_total_vnd` (chênh lệch cả nhóm so với điểm hiện tại).

### 11.7. Định dạng lỗi chuẩn

```json
{ "error": { "code": "BUDGET_TOO_LOW", "message": "Ngân sách tối thiểu cho chuyến đi này là 600.000đ", "details": { "min_budget_vnd": 600000 }, "request_id": "req_…" } }
```

| HTTP | `code` | Khi nào |
|---|---|---|
| 404 | `DESTINATION_NOT_SUPPORTED` / `ITINERARY_NOT_FOUND` / `SLOT_NOT_FOUND` / `NOT_FOUND` | Không tồn tại |
| 422 | `VALIDATION_ERROR` | Vi phạm schema (`details.errors[]`) |
| 422 | `BUDGET_TOO_LOW` · `INSUFFICIENT_PLACES` | Không khả thi |
| 422 | `SLOT_NOT_FOUND` · `PLACE_NOT_FOUND` · `PLACE_NOT_AVAILABLE` · `DUPLICATE_LOCKED_PLACE` | Recalculate sai |
| 429 | `RATE_LIMITED` | Vượt quota; có `Retry-After`, `X-RateLimit-*`, `details.retry_after_s` |
| 503 | `SHARE_CODE_EXHAUSTED` | Không sinh được mã (cực hiếm) |
| 500 | `INTERNAL_ERROR` | Lỗi không xác định (không lộ stack trace) |

**Warning codes** (không chặn request): `AI_DISABLED`, `AI_ATTEMPT_FAILED`, `AI_PLAN_REJECTED`, `AI_UNAVAILABLE_FALLBACK`, `AI_INVALID_PLACE_REMOVED`, `AI_INVALID_DATE_REMOVED`, `AI_SLOT_UNAVAILABLE_REMOVED`, `DUPLICATE_PLACE_REMOVED`, `SESSION_TRIMMED`, `DAY_FILLED_BY_FALLBACK`, `OPENING_HOURS_CONFLICT_REMOVED`, `DURATION_SHORTENED`, `DAY_OVERFLOW_TRIMMED`, `LOCKED_HOURS_CONFLICT`, `LOCKED_PLACE_REMOVED`, `BUDGET_EXCEEDED`, `WEATHER_UNAVAILABLE`, `WEATHER_API_ERROR`.

---

## 12. Share Code & Zero-Friction Access

### 12.1. `share_code`
- Định dạng: `dl-` + **5 ký tự** từ bảng `[a-z0-9]` = **8 ký tự**, regex `^dl-[a-z0-9]{5}$` (VD: `dl-9x2k1`).
- Không gian mã: 36⁵ ≈ **60,4 triệu** mã.
- Sinh bằng `secrets.choice` (không dùng `random`).
- Va chạm: `INSERT … ON CONFLICT (share_code) DO NOTHING RETURNING id`; nếu không có dòng trả về thì sinh mã khác, tối đa 8 lần (`503 SHARE_CODE_EXHAUSTED`). Khi tổng số trip vượt 5 triệu thì nâng lên 6 ký tự (thay đổi minor của spec).
- Lọc từ cấm: danh sách chặn nhỏ trong `share_code.py` (từ nhạy cảm tiếng Việt/Anh không dấu).
- Route frontend chuẩn: `/trip/{share_code}` (route rút gọn `/t/{share_code}` tự động redirect về `/trip/{share_code}`). Backend chấp nhận code không phân biệt hoa thường (chuẩn hóa về chữ thường).
- `slot_id` (`s-` + 8 hex) định danh ổn định từng ô hoạt động; được giữ qua recalculate/đổi địa điểm.

### 12.2. `owner_token`
- Định dạng: `ot_` + `secrets.token_hex(16)` (32 ký tự hex).
- DB lưu `sha256(owner_token)`. So sánh bằng `hmac.compare_digest`.
- Frontend lưu ở `localStorage` key `smarttrip:owner_tokens` dạng `{ [share_code]: owner_token }`, cùng danh sách `smarttrip:recent_trips` cho trang `/my-trips`.

### 12.3. Vòng đời
- Hết hạn sau 180 ngày (`expires_at`), xóa mềm bằng `deleted_at`. Job dọn dẹp (cron, Phase 2) hard-delete sau 30 ngày.
- `view_count` tăng bất đồng bộ (Redis `INCR trip:views:{code}`, đồng bộ về DB theo lô).

---

## 13. Redis: Cache & Rate Limit

### 13.1. Không gian key

| Key | Giá trị | TTL |
|---|---|---|
| `weather:{destination_slug}:{start_date}:{end_date}` | JSON `WeatherForecast` | 6 giờ |
| `destinations:v1` | JSON danh sách điểm đến | 24 giờ |
| `itinerary:{share_code}` | JSON `ItineraryResponse` | 1 giờ (xóa khi recalculate tại chỗ) |
| `rl:{scope}:{ip}` | Sorted set các lượt (score = epoch ms) | window + 60 s |
| `trip:views:{share_code}` | Counter | không TTL (flush định kỳ) |
| `gemini:daily:{yyyy-mm-dd}` | Counter số lần gọi Gemini toàn hệ thống | 26 giờ |

### 13.2. Rate limit
- Thuật toán **sliding window** bằng sorted set (`ZREMRANGEBYSCORE` → `ZADD` → `ZCARD` trong 1 transaction pipeline); lượt bị từ chối được `ZREM` ngay để không kéo dài thời gian bị khóa. Triển khai: `app/core/rate_limit.py`.
- IP lấy từ `X-Forwarded-For` **chỉ khi** `TRUST_PROXY_HEADERS=true`.
- Quota (cấu hình qua env):

| Scope | Giới hạn |
|---|---|
| `ai_generate` | **10 / giờ / IP** — `POST /itineraries/generate` + `recalculate?mode=ai` (`RATE_LIMIT_GENERATE_PER_HOUR`) |
| `recalc_fast` | 120 / giờ / IP — `recalculate?mode=fast` (`RATE_LIMIT_RECALC_FAST_PER_HOUR`) |
| `gemini_global_day` | `GEMINI_DAILY_LIMIT` (mặc định 2 000). Vượt mức thì chuyển thẳng sang `fallback_planner` |

- Response 429 kèm header `Retry-After` và `X-RateLimit-Remaining`.
- Redis sập: rate limit **fail-open** (ghi log cảnh báo), cache bỏ qua; hệ thống vẫn chạy.

---

## 14. Frontend

### 14.1. Trang & luồng

| Route | Loại | Mô tả |
|---|---|---|
| `/` | Server + Client island | Trang chủ Mobile-First: SSR nạp `GET /api/destinations`, render `TripForm` thao tác 1 tay + `RecentTrips` từ `localStorage` |
| `/trip/[shareCode]` | Server Component | Fetch `GET /api/itineraries/{code}` (`cache: "no-store"`), `generateMetadata` SSR động cho Zalo/Messenger/Facebook + `TripView` |
| `/trip/[shareCode]/opengraph-image` | Edge/Node `ImageResponse` | Sinh ảnh OpenGraph `1200×630` động (điểm đến, số ngày, ngân sách, chi phí dự kiến, mã `share_code`) |
| `/t/[shareCode]` | Server Redirect | Chuyển hướng sang `/trip/[shareCode]` để tương thích ngược |

**Luồng chính:** Chọn điểm đến, ngày đi – ngày về, nhóm khách, ngân sách → bấm "Tạo lịch trình" → `ProgressOverlay` đa bước (*"Đang lấy dữ liệu thời tiết..." → "Đang lọc giờ mở cửa & tuyến đường..." → "Đang cân đối ngân sách..."*) → `router.push('/trip/{share_code}')` + lưu `owner_token` & `recent_trips` vào `localStorage`.

### 14.2. Quy tắc UI/UX
- **Mobile-first** thao tác 1 tay trên điện thoại (`max-w-xl` tập trung như ứng dụng di động), không yêu cầu đăng nhập.
- Chỉ dùng icon **Lucide React** (`MapPin`, `Clock`, `Wallet`, `CloudRain`, `Sun`, `Footprints`, `Bike`, `Car`, `Lock`, `LockOpen`, `RefreshCw`, `Navigation`, `Share2`…).
- Tiền tệ: `Intl.NumberFormat('vi-VN')` kèm đơn vị `đ`. Mọi số liệu tiền tệ (`food_vnd`, `tickets_vnd`, `transit_vnd`, `accommodation_vnd`, `estimated_total_vnd`, `remaining_vnd`, `cost_delta_total_vnd`) và khoảng cách **chỉ hiển thị** từ API; Frontend tuyệt đối **không** tự tính toán.
- `BudgetHeader`: thanh tiến độ màu Xanh (`WITHIN`), Vàng (`TIGHT`), Đỏ (`OVER`); bảng phân bổ 3 nhóm (`Ăn uống`, `Vé tham quan`, `Di chuyển`, cộng thêm `Lưu trú` nếu > 0) và nút mở `BudgetSheet` điều chỉnh ngân sách mục tiêu.
- `DayTabs` + `WeatherCard`: chọn `Ngày 1`, `Ngày 2`…; đầu mỗi ngày hiển thị nhiệt độ min–max, xác suất mưa theo 3 buổi và lời khuyên trang phục/di chuyển tự động.
- `ActivityCard` + `TransitLeg`: khung giờ, tên địa điểm, badge `Trong nhà` / `Có mái che` / `Ngoài trời`, giá/người & cả nhóm, `reason_to_visit`, chặng di chuyển từ điểm trước (`km`, phương tiện, số xe, cước phí), nút **Khóa/Mở khóa** (`is_locked`), nút **Đổi điểm** (mở `AlternativesSheet` lấy từ `/api/places/alternatives`, bấm chọn thay thế ngay với `keep_unlocked: true`), và nút **Chỉ đường** (deep-link Google Maps bằng `lat,lng`).
- `StickyActionBar`: thanh cố định dưới đáy gồm nút **"Tạo lại các ô chưa khóa"** (`POST /api/itineraries/{share_code}/recalculate`) và **"Chia sẻ link nhóm"** (Web Share API / copy URL + Toast). Nếu người xem không có `owner_token` thực hiện chỉnh sửa, Backend tự động `fork` sang `share_code` mới (`201`) và Frontend điều hướng sang URL mới.
- Khả năng tiếp cận: tương phản chuẩn, `aria-label` / `aria-pressed` cho các nút thao tác, hỗ trợ đóng `BottomSheet` bằng phím `Escape`.

### 14.3. Quy ước code FE
- Mặc định là Server Component; chỉ thêm `"use client"` trên các component tương tác.
- Gọi API tập trung qua `src/lib/api.ts`. SSR dùng `API_INTERNAL_URL` (fallback `NEXT_PUBLIC_API_URL`), trình duyệt dùng `NEXT_PUBLIC_API_URL`.
- `src/lib/types.ts` khớp 1-1 với Pydantic schemas của Backend.
- TypeScript `strict: true`, không dùng `any`; `tsc --noEmit`, `next lint` và `next build` phải sạch không lỗi.

---

## 15. Cấu hình & Biến môi trường

> Giai đoạn 1 dùng **một file `.env.example` ở thư mục gốc** cho cả Docker Compose, backend và frontend. Bảng dưới là các biến chính.

### 15.1. Backend
```dotenv
APP_ENV=development                 # development | staging | production
LOG_LEVEL=INFO
PUBLIC_WEB_BASE_URL=http://localhost:3000
ALLOWED_ORIGINS=http://localhost:3000
CORS_ORIGINS=http://localhost:3000

DATABASE_URL=postgresql+asyncpg://smarttrip:smarttrip_dev_password@localhost:5432/smarttrip
DB_POOL_SIZE=10
DB_MAX_OVERFLOW=10

REDIS_URL=redis://localhost:6379/0

GEMINI_API_KEY=changeme
GEMINI_MODEL=gemini-2.5-flash
GEMINI_TIMEOUT_S=45
GEMINI_TEMPERATURE=0.4
GEMINI_THINKING_BUDGET=0
GEMINI_MAX_ATTEMPTS=2
AI_MAX_CANDIDATES=30

OPEN_METEO_BASE_URL=https://api.open-meteo.com/v1/forecast
OPEN_METEO_TIMEOUT_S=8
WEATHER_CACHE_TTL_S=21600

RATE_LIMIT_GENERATE_PER_HOUR=10
RATE_LIMIT_RECALC_FAST_PER_HOUR=120
TRUST_PROXY_HEADERS=false

TRIP_TTL_DAYS=180
```

### 15.2. Frontend
```dotenv
NEXT_PUBLIC_API_URL=http://localhost:8000/api
API_INTERNAL_URL=http://backend:8000/api
NEXT_PUBLIC_SITE_URL=http://localhost:3000
```

### 15.3. Docker Compose (dịch vụ)

| Service | Image | Port | Healthcheck |
|---|---|---|---|
| `postgres` | `postgres:16-alpine` | `${POSTGRES_PORT:-5432}` | `pg_isready` · mount `schema.sql` vào `docker-entrypoint-initdb.d` |
| `redis` | `redis:7-alpine` | `${REDIS_PORT:-6379}` | `redis-cli ping` · AOF, `maxmemory 256mb`, `volatile-lru` |
| `backend` *(thêm ở Giai đoạn 2)* | build `./backend` | 8000 | `GET /api/v1/health` |
| `frontend` *(thêm ở giai đoạn Frontend)* | build `./frontend` | 3000 | `GET /` |

> [!CAUTION]
> Không bao giờ commit file `.env` hoặc `GEMINI_API_KEY`. `.gitignore` phải chặn `.env*` (trừ `.env.example`).

---

## 16. Quy ước code, Testing & CI

### 16.1. Backend
- Format & lint: **ruff** (`ruff format`, `ruff check`), line length 100.
- Kiểu: **mypy `--strict`** cho `app/`.
- Đặt tên: module `snake_case`, class `PascalCase`, hằng số `UPPER_SNAKE`.
- Mọi hàm public có type hints và docstring ngắn.
- Không bắt `Exception` chung chung trừ ở exception handler toàn cục.
- Log dạng JSON có `request_id`. **Không** log `owner_token`, API key hay toàn bộ prompt ở production.

### 16.2. Frontend
- ESLint (`next/core-web-vitals`) + Prettier. `tsc --noEmit` phải sạch.

### 16.3. Chiến lược test

| Loại | Phạm vi | Công cụ | Yêu cầu |
|---|---|---|---|
| Unit | `geo`, `cost_calculator`, `scheduler`, `post_validator`, `budget_planner`, `share_code`, `fallback_planner` | `pytest` | Coverage **≥ 90%** cho các module này |
| Integration | SQL lọc cứng, API endpoints, rate limit | `pytest-asyncio`, `httpx.AsyncClient`, Postgres/Redis thật (Docker) | Gemini và Open-Meteo **luôn được mock** |
| Contract | Response API khớp `types/api.ts` | Snapshot JSON | — |
| E2E (Phase 2) | Tạo trip → mở link chia sẻ | Playwright | — |

**Test case bắt buộc:**
1. AI trả `place_id` không tồn tại thì bị loại, có warning `AI_INVALID_PLACE_REMOVED`.
2. AI trả `place_id` của ngày khác thì bị loại (V2).
3. Buổi mưa (`prefer_indoor`): không có địa điểm `weather_tag = 'OUTDOOR'`; điểm `INDOOR` đứng trước `COVERED`.
4. Địa điểm đóng cửa vào thứ đó không bao giờ xuất hiện.
5. `haversine_km` giữa hai điểm biết trước sai số < 0,5%; `route_distance_km = haversine × 1.3`.
6. Phương tiện: ≤ 0.8 km WALK · ≤ 3 km & ≤ 2 người MOTORBIKE · còn lại TAXI; đội xe 5 người = 1×7 chỗ, 8 người = 7+4 chỗ.
11. Quán mở qua đêm (`close < open`) khớp buổi tối; khung 23:00–04:00 không khớp buổi tối.
12. Gom cụm: quán ≤ 3.5 km; < 3 quán thì nới 6.0 km.
13. Hạ bậc: dừng ngay khi đạt ngân sách; leo thang 1 → 2 → 3; `is_locked` không bị thay; plan đầu vào không bị sửa.
14. SQL lọc cứng == bản Python trên toàn bộ dữ liệu seed (integration).
7. Bất biến `grand_total == Σ day_total + accommodation`.
8. Gemini timeout thì `generated_by = "FALLBACK"`, vẫn trả 201.
9. Ngân sách quá thấp thì 422 `BUDGET_TOO_LOW` **trước khi** gọi Gemini.
10. `share_code` khớp regex `^dl-[a-z0-9]{5}$`; DELETE với token sai trả 403.

### 16.4. Git & CI
- Nhánh: `main` (luôn deploy được), `feat/*`, `fix/*`, `chore/*`.
- Commit theo **Conventional Commits** (`feat(backend): add post validator`).
- PR phải qua CI: lint, type-check, test, build frontend.

---

## 17. Lộ trình phát triển & Definition of Done

| Phase | Nội dung | Deliverable / DoD |
|---|---|---|
| **P1 – Hạ tầng & CSDL** ✅ | Monorepo skeleton, Docker Compose (Postgres 16 + Redis 7), `.env.example`, `backend/db/schema.sql`, `backend/db/seed.py` với 3 điểm đến × 30 địa điểm | `docker compose up -d` healthy; `python db/seed.py --with-schema` pass 2 lần liên tiếp không tạo trùng |
| **P1b – Khung FastAPI** | `app/main.py`, config, DB session, Redis client, `/health`, `GET /destinations`, CI skeleton | CI xanh, `GET /destinations` trả 3 điểm đến |
| **P2 – Backend Core Services** ✅ | `core/database.py`, `core/redis.py`, `weather_service` (hourly → 3 buổi, cache 6h), `place_filter_service` (SQL + mirror), `optimizer_service` (di chuyển, gom cụm, hạ bậc) | `pytest` xanh: unit (mưa chiều, đóng T2, qua đêm, gom cụm, hạ bậc) + integration SQL == Python |
| **P3 – Toán học lõi còn lại** | `budget_planner`, `scheduler` (giờ giấc chi tiết), `post_validator` | Unit test coverage ≥ 90%, tất cả test case bắt buộc pass |
| **P3 – AI Orchestrator & REST API** ✅ | `ai_planner_service` (≤30 ứng viên, alias, `response_schema`, post-validate, rebalance, fallback), `scheduler`, `itinerary_service`, `itinerary_router`, `main.py`, rate limit 10/giờ, share_code 8 ký tự, recalculate + fork, alternatives | `pytest` xanh: unit (Gemini giả) + integration E2E REST trên DB/Redis thật |
| **P4 – Frontend Mobile-First** ✅ | Trang chủ `/` (`TripForm`, `ProgressOverlay` đa bước, `RecentTrips`), Trang chi tiết & chia sẻ `/trip/[shareCode]` (`generateMetadata` SSR động, `opengraph-image`, `BudgetHeader` + `BudgetSheet`, `DayTabs` + `WeatherCard`, `Timeline` + `ActivityCard` + `AlternativesSheet` + `StickyActionBar`), redirect `/t/[shareCode]` | `tsc --noEmit`, `next lint`, `next build` xanh; kiểm chứng E2E trên viewport di động `390×844` pass toàn bộ |
| **P5 – Production Readiness & Deployment** ✅ | `backend/Dockerfile` multi-stage (`python:3.11-slim`, non-root, `HEALTHCHECK`), `GET /health` kiểm tra PostgreSQL + Redis, CORS `ALLOWED_ORIGINS` (chặn `*` trên prod), global exception handlers tiếng Việt thân thiện, hỗ trợ TLS/Pooler cho Supabase & Upstash (`rediss://`), `DEPLOYMENT_GUIDE.md` | `docker build ./backend` thành công, container `/health` trả `200`, toàn bộ `ruff`, `mypy` và `pytest` xanh |
| **P6 – Load Testing & Tuning** | Chạy với `GEMINI_API_KEY` thật dưới tải thực tế, đo độ trễ p95 & giới hạn quota ngày | p95 ≤ 25 giây, tỷ lệ `AI_PLAN_REJECTED` < 5% |

**Definition of Done chung cho mọi tính năng:**
- [ ] Tuân thủ Mục 2 (Nguyên tắc lõi bất biến).
- [ ] Có test tương ứng và CI xanh.
- [ ] Không có secret trong code.
- [ ] Cập nhật `PROJECT_SPEC.md` nếu thay đổi contract API, schema DB hoặc quy tắc tính toán.

---

## 18. Changelog

| Phiên bản | Ngày | Thay đổi |
|---|---|---|
| 1.0.0 | 2026-12-01 | Ban hành spec đầu tiên: kiến trúc, nguyên tắc lõi, cấu trúc thư mục, data model, pipeline, API contract |
| 1.1.0 | 2026-12-01 | Giai đoạn 1: chuyển `cities` sang `destinations` (UUID + slug); `places` dùng UUID, `category`/`weather_tag`/`cost_tier` dạng ENUM viết hoa, `is_indoor` là cột generated; `day_of_week` 0 = CN; schema SQL thuần thay Alembic; 3 điểm đến seed (Đà Lạt, Đà Nẵng, Phú Quốc); alias `p01…` cho AI; API request dùng `destination_slug`, `start_date`/`end_date`, `num_travelers`, `travel_group_type`, `budget_target_vnd`; env `NEXT_PUBLIC_API_URL`. Mục 2 (nguyên tắc lõi) **không đổi**. |
| 1.2.0 | 2026-12-01 | Giai đoạn 2: thời tiết **theo giờ → 3 buổi** (`prefer_indoor` khi xác suất mưa TB ≥ 60%), cache `weather:{slug}:{start}:{end}` 6h; lọc cứng theo **(ngày, buổi)**, hỗ trợ qua đêm & `suitable_for = 'ALL'` (schema cập nhật ràng buộc); quy tắc di chuyển mới WALK ≤ 0.8 km / MOTORBIKE ≤ 3 km (≤ 2 người) / TAXI; thêm Mục 10.7 gom cụm (3.5 → 6.0 km) và 10.8 hạ bậc ngân sách 3 cấp tôn trọng `is_locked`; `core/database.py`, `core/redis.py`. Mục 2 **không đổi**. |
| 1.3.0 | 2026-12-01 | Giai đoạn 3: API chuyển sang prefix `/api` với contract mới (`trip_summary`, `days`, `weather_forecast`, `activities`, `transit_from_prev`, `slot_id`, `reason_to_visit`); recalculate (khóa slot, đổi điểm, `mode=ai|fast`, fork khi không có `owner_token`); alternatives ≤ 3 km; rate limit sliding window **10/giờ/IP**; share_code 8 ký tự; `itineraries.updated_at`; Mục 9.3 schema AI mới. Mục 2 **không đổi**. |
| 1.4.0 | 2026-12-01 | Giai đoạn 4: hoàn thiện `/frontend` Mobile-First (Next.js App Router, TypeScript strict, Tailwind CSS, Lucide React) gồm `/` (`TripForm`, `ProgressOverlay`), `/trip/[shareCode]` (`generateMetadata` SSR động, `opengraph-image`, `BudgetHeader`, `BudgetSheet`, `DayTabs`, `WeatherCard`, `Timeline`, `ActivityCard`, `AlternativesSheet`, `StickyActionBar`) và redirect `/t/[shareCode]`; bổ sung `CostBreakdownOut.{food_vnd, tickets_vnd}`, `RecalculateRequest.keep_unlocked` và đổi `share_url` sang `/trip/{share_code}` ở Backend. Mục 2 **không đổi**. |
| 1.5.0 | 2026-12-01 | Giai đoạn 5 (Production Readiness & Deployment): viết `backend/Dockerfile` multi-stage (`python:3.11-slim`, non-root, `ca-certificates`, `HEALTHCHECK` tự động theo `PORT`); bổ sung `GET /health` kiểm tra trực tiếp PostgreSQL + Redis (`200`/`503`); nâng cấp CORS đọc `ALLOWED_ORIGINS` (loại bỏ `/` thừa, chặn `*` trên production, giữ CORS header trên lỗi 500); bổ sung global exception handlers tiếng Việt thân thiện (gồm dịch lỗi Pydantic, HTTP, `SQLAlchemyError`, `TimeoutError`); tự động tương thích Supabase Pooler (`:6543` / `sslmode` / `pgbouncer`) & Upstash TLS (`rediss://`); tạo `DEPLOYMENT_GUIDE.md`. Mục 2 **không đổi**. |
