# SmartTrip AI

Web tạo lịch trình du lịch tự túc, tự động cân đối theo **ngân sách, thời tiết và giờ mở cửa**.
- Tài liệu kiến trúc chuẩn: [PROJECT_SPEC.md](PROJECT_SPEC.md)
- Hướng dẫn deploy miễn phí 100% (Supabase + Upstash + Render + Vercel): [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md)

## Giai đoạn 1: Hạ tầng & CSDL

### Yêu cầu
- Docker Desktop (Compose v2)
- Python 3.11+ (để chạy seed từ máy host)

### 1. Cấu hình môi trường
```powershell
Copy-Item .env.example .env        # bash: cp .env.example .env
```
> Nếu máy đã có PostgreSQL chạy sẵn ở cổng 5432, hãy đổi **cả hai chỗ** trong `.env`:
> `POSTGRES_PORT=5433` và `DATABASE_URL=...@localhost:5433/smarttrip`.

### 2. Khởi động PostgreSQL 16 + Redis 7
```powershell
docker compose up -d --wait
docker compose ps
```
`backend/db/schema.sql` được nạp **tự động** khi volume Postgres được tạo lần đầu.

### 3. Seed dữ liệu (90 địa điểm thật: Đà Lạt, Đà Nẵng, Phú Quốc)
```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\python -m pip install "asyncpg>=0.29"   # bash: .venv/bin/python -m pip ...
.\.venv\Scripts\python db\seed.py --with-schema
```
| Lệnh | Tác dụng |
|---|---|
| `python db/seed.py` | Seed toàn bộ (idempotent, chạy lại bao nhiêu lần cũng được) |
| `python db/seed.py --with-schema` | Chạy `schema.sql` (idempotent) rồi seed |
| `python db/seed.py --only da-lat` | Chỉ seed một điểm đến |
| `python db/seed.py --dry-run` | Chỉ kiểm tra dữ liệu, không cần DB |

### 4. Kiểm tra nhanh
```powershell
docker exec -it smarttrip-postgres psql -U smarttrip -d smarttrip -c "SELECT d.slug, COUNT(p.*) FROM destinations d JOIN places p ON p.destination_id = d.id GROUP BY d.slug;"
docker exec -it smarttrip-redis redis-cli ping
```

### Dừng / xóa dữ liệu
```powershell
docker compose down        # dừng, giữ dữ liệu
docker compose down -v     # dừng và XÓA volume (DB sẽ khởi tạo lại từ schema.sql)
```

## Giai đoạn 2: Backend Core Services

| Module | Vai trò |
|---|---|
| `app/core/database.py` | SQLAlchemy 2.0 async engine, `get_session()`, `session_scope()` |
| `app/core/redis.py` | `redis.asyncio` client, `get_redis()` |
| `app/services/weather_service.py` | Open-Meteo hourly → 3 buổi, `prefer_indoor` khi mưa TB ≥ 60%, cache 6h |
| `app/services/place_filter_service.py` | Lọc cứng theo (ngày, buổi) bằng SQL + bản mirror Python |
| `app/services/optimizer_service.py` | Khoảng cách ×1.3, phương tiện & cước, gom cụm, hạ bậc ngân sách |

### Chạy test
```powershell
cd backend
uv sync                                   # cài deps (hoặc: pip install -e . không áp dụng — dùng uv)
uv run pytest -v                          # unit test (không cần DB/Internet); integration tự skip nếu không có DB

# Kèm test tích hợp trên DB đã seed:
$env:TEST_DATABASE_URL="postgresql+asyncpg://smarttrip:smarttrip_dev_password@localhost:5432/smarttrip"
uv run pytest -v                          # hoặc chỉ integration: uv run pytest -m integration -v
uv run pytest -m "not integration" -q     # chỉ unit test
```

## Giai đoạn 3: AI Orchestrator & REST API

```powershell
cd backend
# (tùy chọn) điền GEMINI_API_KEY trong .env; để trống -> dùng planner deterministic
uv run uvicorn app.main:app --reload --port 8000
# Swagger UI: http://localhost:8000/docs
```

| Method | Path | Ghi chú |
|---|---|---|
| GET | `/health` (và `/api/health`) | Kiểm tra kết nối trực tiếp PostgreSQL + Redis (`200` / `503`) |
| GET | `/api/destinations` | Điểm đến đang kích hoạt |
| POST | `/api/itineraries/generate` | 10 lượt / giờ / IP — trả `share_code` 8 ký tự + `owner_token` |
| GET | `/api/itineraries/{share_code}` | Xem / chia sẻ |
| POST | `/api/itineraries/{share_code}/recalculate` | Header `X-Owner-Token` để sửa tại chỗ (không có -> fork) |
| GET | `/api/places/alternatives?share_code=&slot_id=` | 4–5 điểm thay thế ≤ 3 km |

Ví dụ:
```powershell
$body = '{"destination_slug":"da-lat","start_date":"2026-12-20","end_date":"2026-12-21","num_travelers":2,"travel_group_type":"COUPLE","budget_target_vnd":4000000}'
Invoke-RestMethod -Method Post http://localhost:8000/api/itineraries/generate -ContentType "application/json" -Body $body
```

## Giai đoạn 4: Frontend Mobile-First (Next.js App Router)

Giao diện di động không cần đăng nhập trong thư mục `frontend/`:
- **Trang chủ (`/`)**: Chọn điểm đến (`Đà Lạt`, `Đà Nẵng`, `Phú Quốc`), ngày đi – ngày về, nhóm du khách, số người, thanh kéo ngân sách VNĐ và hiệu ứng Loading đa bước.
- **Trang chi tiết & chia sẻ (`/trip/[shareCode]`)**:
  - `generateMetadata` SSR động + ảnh OpenGraph `1200×630` tự động hiển thị tiêu đề/mô tả khi gửi qua Zalo, Messenger, Facebook.
  - Header ngân sách (Xanh / Vàng / Đỏ), phân bổ 3 nhóm (`Ăn uống`, `Vé tham quan`, `Di chuyển`) và Bottom Sheet điều chỉnh ngân sách mục tiêu.
  - Tabs từng ngày kèm thẻ thời tiết & lời khuyên trang phục/di chuyển.
  - Timeline hoạt động kèm chặng di chuyển, nút **Khóa/Mở khóa**, **Đổi điểm** (Bottom Sheet từ `/api/places/alternatives`) và **Chỉ đường** Google Maps.
  - Thanh hành động cố định dưới đáy: **"Tạo lại các ô chưa khóa"** và **"Chia sẻ link nhóm"** (kèm route rút gọn `/t/[shareCode]`).

### Chạy bằng Node.js 20+ trên máy host
```powershell
cd frontend
Copy-Item .env.example .env.local
npm install
npm run dev
# Mở trình duyệt: http://localhost:3000
```

### Kiểm tra kiểu, lint & build production
```powershell
cd frontend
npm run typecheck
npm run lint
npm run build
npm run start
```

### Chạy qua Docker (khi máy chưa cài Node.js)
> Đảm bảo Backend đang lắng nghe `--host 0.0.0.0 --port 8000`.
```powershell
docker build -t smarttrip-frontend ./frontend
docker run --rm -p 3000:3000 `
  -e API_INTERNAL_URL=http://host.docker.internal:8000/api `
  -e NEXT_PUBLIC_API_URL=http://localhost:8000/api `
  -e NEXT_PUBLIC_SITE_URL=http://localhost:3000 `
  smarttrip-frontend
```
