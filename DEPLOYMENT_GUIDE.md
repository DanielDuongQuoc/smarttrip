# DEPLOYMENT_GUIDE.md — Hướng dẫn Triển khai Thực tế Miễn phí 100%

Tài liệu hướng dẫn từng bước đưa toàn bộ hệ thống **SmartTrip AI** (Monorepo `/backend` + `/frontend`) lên môi trường Cloud thực tế với chi phí **0đ/tháng**, đầy đủ HTTPS/TLS, kiểm tra sức khỏe tự động (`GET /health`), bảo mật CORS và hiển thị thẻ Open Graph khi chia sẻ qua Zalo / Messenger / Facebook.

---

## Tổng quan Kiến trúc Cloud (100% Free Tier)

```mermaid
flowchart LR
    U["Người dùng (Điện thoại / Zalo / FB)"] -->|"HTTPS"| V["Vercel (Next.js App Router)"]
    V -->|"SSR & REST JSON (/api/*)"| R["Render Web Service (FastAPI Docker)"]
    R -->|"PostgreSQL TLS (Pooler IPv4)"| SB[("Supabase PostgreSQL 16")]
    R -->|"TLS rediss://"| UP[("Upstash Redis 7")]
    R -->|"HTTPS"| OM["Open-Meteo API"]
    R -->|"HTTPS"| GM["Google AI Studio (Gemini 2.5 Flash)"]
```

| Thành phần | Nền tảng miễn phí | Khu vực (Region) khuyến nghị | Ghi chú gói Free |
|---|---|---|---|
| **Database** | **Supabase** (PostgreSQL 16) | `Southeast Asia (Singapore)` | 500 MB lưu trữ, hỗ trợ Supavisor Pooler IPv4 + TLS |
| **Cache & Rate Limit** | **Upstash** (Serverless Redis) | `ap-southeast-1 (Singapore)` | 500.000 lệnh/tháng, hỗ trợ kết nối mã hóa `rediss://` |
| **Backend API** | **Render** (Web Service — Docker) | `Singapore (Southeast Asia)` | Build trực tiếp từ `backend/Dockerfile`, healthcheck `GET /health` |
| **Frontend Web** | **Vercel** (Next.js) | Tự động (Edge / `sin1` Singapore) | SSR `generateMetadata` + sinh ảnh Open Graph `1200×630` động |
| **AI & Thời tiết** | **Google AI Studio** + **Open-Meteo** | Toàn cầu | `gemini-2.5-flash` miễn phí + Open-Meteo không cần API key |

### Chuẩn bị trước khi bắt đầu
1. Đẩy toàn bộ thư mục gốc dự án (`smarttrip-ai/` gồm cả `/backend` và `/frontend`) lên một repository trên **GitHub** (nhánh `main`).
2. Đảm bảo **không** commit bất kỳ file `.env` hay `.env.local` nào lên GitHub.
3. Tạo miễn phí khóa `GEMINI_API_KEY` tại **Google AI Studio**: https://aistudio.google.com/apikey

---

## Bước 1: Thiết lập PostgreSQL trên Supabase & Nạp dữ liệu 3 thành phố

### 1.1. Tạo Project trên Supabase
1. Truy cập https://supabase.com → đăng nhập bằng GitHub → bấm **New project**.
2. Điền thông tin:
   - **Name**: `smarttrip-db`
   - **Database Password**: Đặt mật khẩu mạnh (chỉ nên dùng chữ cái và số `A-Z`, `a-z`, `0-9` để tránh phải URL-encode ký tự đặc biệt như `@`, `#`, `%`, `/`) và **lưu lại ngay**.
   - **Region**: Chọn **`Southeast Asia (Singapore)`** để tối ưu tốc độ truy vấn về Việt Nam.
3. Bấm **Create new project** và đợi khoảng 1–2 phút để cụm PostgreSQL 16 khởi tạo xong.

### 1.2. Lấy chuỗi kết nối IPv4 Pooler (Quan trọng)
> [!IMPORTANT]
> Kết nối trực tiếp (`db.<project-ref>.supabase.co:5432`) trên gói miễn phí của Supabase chỉ cấp địa chỉ **IPv6**, trong khi container trên Render Free sử dụng mạng **IPv4**. Vì vậy, bạn **bắt buộc dùng chuỗi kết nối Pooler** (`aws-0-ap-southeast-1.pooler.supabase.com`) để tương thích IPv4 100%.

1. Trên thanh công cụ trên cùng của Supabase Dashboard, bấm nút **Connect**.
2. Chọn tab **Connection String** → kiểu **`URI`**:
   - **Session Pooler (cổng `5432`)**: Dùng khi chạy script `seed.py` từ máy cá nhân (hỗ trợ đầy đủ advisory lock & lệnh `COPY`) và có thể dùng luôn cho Backend với `DB_POOL_SIZE=5`:
     ```text
     postgresql://postgres.<PROJECT_REF>:<YOUR_PASSWORD>@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres
     ```
   - **Transaction Pooler (cổng `6543`)**: Dành cho môi trường chịu tải nhiều kết nối ngắn hạn. Backend SmartTrip AI đã tự động nhận diện cổng `6543` để tắt prepared statement cache (`statement_cache_size=0`) và bật TLS (`ssl="require"`):
     ```text
     postgresql://postgres.<PROJECT_REF>:<YOUR_PASSWORD>@aws-0-ap-southeast-1.pooler.supabase.com:6543/postgres
     ```

### 1.3. Chạy `schema.sql` và `seed.py` để nạp 90 địa điểm lên Cloud

Bạn có thể thực hiện chỉ bằng **1 lệnh duy nhất** từ máy tính cá nhân (cờ `--with-schema` sẽ chạy `backend/db/schema.sql` trước rồi nạp toàn bộ 30 địa điểm Đà Lạt, 30 địa điểm Đà Nẵng, 30 địa điểm Phú Quốc):

**Trên Windows PowerShell:**
```powershell
cd backend
uv sync
uv run python db/seed.py --with-schema --database-url "postgresql://postgres.<PROJECT_REF>:<YOUR_PASSWORD>@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres?sslmode=require"
```

**Trên macOS / Linux (Bash):**
```bash
cd backend
uv sync
uv run python db/seed.py --with-schema --database-url "postgresql://postgres.<PROJECT_REF>:<YOUR_PASSWORD>@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres?sslmode=require"
```

> **Cách thay thế cho bước tạo bảng:** Bạn cũng có thể mở **Supabase Dashboard → SQL Editor → New query**, dán toàn bộ nội dung file `backend/db/schema.sql` và bấm **Run**, sau đó chạy `uv run python db/seed.py --database-url "..."` (bỏ cờ `--with-schema`).

### 1.4. Xác nhận kết quả nạp dữ liệu
Khi script kết thúc, màn hình console sẽ in bảng xác minh:
```text
④ Xác minh trong DB …
  slug       active indoor cats  hours closedT2 thiếu ngày
  da-lat         30     10    4    210        3          0
  da-nang        30     12    4    210        3          0
  phu-quoc       30     10    4    210        3          0
✅ Hoàn tất. Có thể chạy lại lệnh này bất cứ lúc nào (idempotent).
```
Mở **Supabase → Table Editor**, bạn sẽ thấy 4 bảng (`destinations`, `places`, `place_opening_hours`, `itineraries`) đã có đủ **3 điểm đến** và **90 địa điểm thật**.

---

## Bước 2: Thiết lập Redis trên Upstash (Chuỗi kết nối TLS `rediss://`)

1. Truy cập https://console.upstash.com → đăng nhập bằng GitHub/Google.
2. Tại tab **Redis**, bấm **Create Database** và cấu hình:
   - **Name**: `smarttrip-redis`
   - **Type**: `Regional`
   - **Region**: Chọn **`ap-southeast-1 (Singapore)`** (cùng khu vực với Supabase và Render).
   - **Plan**: Chọn **`Free`**.
   - **Eviction**: Bật **`Enable Eviction`** (để tự động dọn khóa cache cũ khi đầy bộ nhớ).
3. Bấm **Create**.
4. Trong trang **Details** của database vừa tạo, kéo xuống mục **Connect**:
   - Chọn tab **`redis-py`** (hoặc nhìn ô **Endpoint / Redis URL**).
   - Đảm bảo công tắc **TLS (SSL)** đang bật.
   - Sao chép chuỗi kết nối bắt đầu bằng **`rediss://`** (chú ý có **2 chữ `s`** biểu thị kết nối TLS):
     ```text
     rediss://default:<UPSTASH_PASSWORD>@<TEN_ENDPOINT>.upstash.io:6379
     ```
5. Kiểm tra nhanh ngay trên giao diện Upstash: chuyển sang tab **CLI**, gõ `PING` → nhận kết quả `PONG`.

---

## Bước 3: Deploy Backend FastAPI lên Render (Web Service)

### 3.1. Khởi tạo Web Service từ GitHub
1. Truy cập https://dashboard.render.com → đăng nhập bằng GitHub.
2. Bấm **New +** → chọn **Web Service** → chọn **Build and deploy from a Git repository**.
3. Kết nối tới repository GitHub `smarttrip-ai` của bạn.

### 3.2. Cấu hình Build & Runtime
Điền chính xác các trường sau:

| Mục cấu hình | Giá trị | Giải thích |
|---|---|---|
| **Name** | `smarttrip-api` | Tạo domain dạng `https://smarttrip-api.onrender.com` |
| **Region** | `Singapore (Southeast Asia)` | Đặt cùng khu vực với Supabase & Upstash |
| **Branch** | `main` | Tự động deploy mỗi khi push lên `main` |
| **Root Directory** | `backend` | **Bắt buộc** để Render lấy đúng thư mục `/backend` |
| **Language / Runtime** | `Docker` | Tự động build từ `backend/Dockerfile` (multi-stage `python:3.11-slim`) |
| **Dockerfile Path** | `./Dockerfile` | Đường dẫn tương đối bên trong `backend/` |
| **Instance Type** | `Free` | 0đ/tháng |
| **Health Check Path** *(mục Advanced)* | `/health` | Kiểm tra trực tiếp kết nối PostgreSQL + Redis |

### 3.3. Khai báo Biến môi trường (Environment Variables) trên Render
Trong mục **Environment Variables**, bấm **Add Environment Variable** và nhập đầy đủ bảng sau:

| Tên biến | Giá trị cấu hình trên Production | Bắt buộc |
|---|---|---|
| `APP_ENV` | `production` | Có (tắt `/docs` công khai & siết chặt CORS) |
| `LOG_LEVEL` | `INFO` | Có |
| `DATABASE_URL` | `postgresql+asyncpg://postgres.<PROJECT_REF>:<PASSWORD>@aws-0-ap-southeast-1.pooler.supabase.com:6543/postgres` *(hoặc cổng `5432`)* | **Có** |
| `DB_POOL_SIZE` | `5` | Khuyên dùng trên gói Free |
| `DB_MAX_OVERFLOW` | `5` | Khuyên dùng trên gói Free |
| `REDIS_URL` | `rediss://default:<UPSTASH_PASSWORD>@<TEN_ENDPOINT>.upstash.io:6379` | **Có** (phải dùng `rediss://`) |
| `GEMINI_API_KEY` | `<Khóa API từ Google AI Studio>` | **Có** |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Có |
| `ALLOWED_ORIGINS` | `https://<ten-project-cua-ban>.vercel.app` *(không có dấu `/` cuối; có thể điền nhiều domain cách nhau bởi dấu phẩy)* | **Có** |
| `PUBLIC_WEB_BASE_URL` | `https://<ten-project-cua-ban>.vercel.app` *(không có dấu `/` cuối)* | **Có** (để sinh `share_url` chuẩn) |
| `TRUST_PROXY_HEADERS` | `true` | **Có** (đọc đúng IP thật của khách sau proxy Render để giới hạn 10 lượt/giờ/IP) |
| `RATE_LIMIT_GENERATE_PER_HOUR` | `10` | Tùy chọn (mặc định `10`) |
| `RATE_LIMIT_RECALC_FAST_PER_HOUR` | `120` | Tùy chọn (mặc định `120`) |
| `ALLOWED_ORIGIN_REGEX` | `^https://<ten-project-cua-ban>(-[a-z0-9-]+)?\.vercel\.app$` | Tùy chọn (cho phép cả các link Preview PR của Vercel) |

> [!TIP]
> Ở lần tạo đầu tiên khi chưa có domain Vercel chính thức, bạn có thể đặt tạm `ALLOWED_ORIGINS=http://localhost:3000`. Ngay sau khi hoàn tất Bước 4 (có domain `https://...vercel.app`), hãy quay lại cập nhật `ALLOWED_ORIGINS` và `PUBLIC_WEB_BASE_URL` trên Render.

### 3.4. Triển khai & Kiểm tra Healthcheck
1. Bấm **Create Web Service** và theo dõi log build multi-stage (khoảng 1–2 phút).
2. Khi trạng thái chuyển sang **Live**, mở trình duyệt hoặc chạy lệnh kiểm tra:
   - **Kiểm tra Healthcheck (`GET /health`):**
     ```text
     https://<smarttrip-api>.onrender.com/health
     ```
     Kết quả chuẩn (HTTP `200 OK`):
     ```json
     {
       "status": "ok",
       "environment": "production",
       "services": {
         "postgresql": "up",
         "redis": "up"
       },
       "database": true,
       "redis": true,
       "ai_enabled": true
     }
     ```
   - **Kiểm tra API điểm đến (`GET /api/destinations`):**
     ```text
     https://<smarttrip-api>.onrender.com/api/destinations
     ```
     Trả về JSON gồm 3 thành phố (`da-lat`, `da-nang`, `phu-quoc`) với `place_count: 30`.

> [!NOTE]
> **Lưu ý về chế độ ngủ (Cold Start) trên Render Free:** Web Service miễn phí của Render sẽ tạm nghỉ sau 15 phút không có truy cập; request đầu tiên đánh thức container mất khoảng 25–40 giây. Nếu cần giữ ấm phục vụ buổi thuyết trình/demo, bạn có thể tạo một monitor HTTP miễn phí trên UptimeRobot hoặc cron-job.org gọi `GET https://<smarttrip-api>.onrender.com/health` mỗi 14 phút.

---

## Bước 4: Deploy Frontend Next.js lên Vercel & Kiểm tra Open Graph

### 4.1. Import dự án lên Vercel
1. Truy cập https://vercel.com/new → đăng nhập bằng GitHub.
2. Tìm repository `smarttrip-ai` và bấm **Import**.

### 4.2. Cấu hình Monorepo cho `/frontend`
- **Project Name**: `smarttrip-ai` (tạo domain dạng `https://smarttrip-ai.vercel.app`)
- **Framework Preset**: `Next.js` (Vercel tự nhận diện)
- **Root Directory**: Bấm nút **Edit** → chọn thư mục **`frontend`** → bấm **Continue** *(bắt buộc!)*.

### 4.3. Thiết lập Biến môi trường trên Vercel
Mở mục **Environment Variables** và thêm 3 biến sau cho cả `Production`, `Preview` và `Development`:

| Tên biến | Giá trị | Vai trò |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | `https://<smarttrip-api>.onrender.com/api` | URL để trình duyệt người dùng gọi REST API *(nhớ có `/api` ở cuối, không có dấu `/` sau `api`)* |
| `API_INTERNAL_URL` | `https://<smarttrip-api>.onrender.com/api` | URL để Next.js Server Components nạp dữ liệu SSR & sinh thẻ `generateMetadata` |
| `NEXT_PUBLIC_SITE_URL` | `https://<ten-project-cua-ban>.vercel.app` | Base URL để Next.js tạo đường dẫn tuyệt đối cho `og:url` và ảnh `og:image` |

1. Bấm **Deploy** và đợi khoảng 1 phút cho tới khi Vercel báo hoàn tất.
2. Sao chép domain thực tế mà Vercel cấp (VD: `https://smarttrip-ai-xyz.vercel.app`).
3. **Đồng bộ ngược lại sang Render & Vercel:**
   - Mở **Render → `smarttrip-api` → Environment**: cập nhật `ALLOWED_ORIGINS` và `PUBLIC_WEB_BASE_URL` thành đúng `https://smarttrip-ai-xyz.vercel.app` → bấm **Save Changes**.
   - Nếu domain Vercel khác với giá trị dự kiến ban đầu trong `NEXT_PUBLIC_SITE_URL`, cập nhật lại `NEXT_PUBLIC_SITE_URL` trong **Vercel → Settings → Environment Variables** và bấm **Redeploy**.

### 4.4. Kiểm chứng Luồng Người dùng & Thẻ Open Graph khi chia sẻ Link
1. **Tạo lịch trình thực tế:**
   - Truy cập `https://<ten-project-cua-ban>.vercel.app` trên điện thoại.
   - Chọn **Đà Lạt**, 3 ngày, **Cặp đôi**, ngân sách `5.000.000đ` → bấm **Tạo lịch trình**.
   - Trình duyệt điều hướng tới trang `/trip/dl-xxxxx`. Thử các nút **Khóa**, **Đổi điểm**, **Điều chỉnh ngân sách** và **Tạo lại các ô chưa khóa**.
2. **Kiểm tra trực tiếp ảnh Open Graph động (`1200×630`):**
   - Mở tab mới truy cập:
     ```text
     https://<ten-project-cua-ban>.vercel.app/trip/<ma_share_code>/opengraph-image
     ```
   - Trình duyệt sẽ hiển thị tấm thẻ ảnh PNG `1200×630` mang tên điểm đến, số ngày, ngân sách mục tiêu và tổng chi phí dự kiến của chuyến đi.
3. **Kiểm tra thẻ Meta SSR bằng dòng lệnh:**
   ```bash
   curl -s https://<ten-project-cua-ban>.vercel.app/trip/<ma_share_code> | grep -E "og:title|og:description|og:image"
   ```
   Bạn sẽ thấy đầy đủ các thẻ được render sẵn từ phía Server:
   - `og:title`: `"Lịch trình Đà Lạt 3 ngày - Ngân sách 5.000.000đ"`
   - `og:description`: `"… · 2 người (Cặp đôi) · Điểm nhấn: … · Dự kiến …đ"`
   - `og:image`: `"https://<ten-project-cua-ban>.vercel.app/trip/<ma_share_code>/opengraph-image"`
4. **Kiểm tra hiển thị thực tế trên Zalo, Messenger & Facebook:**
   - Mở công cụ **Facebook Sharing Debugger** (https://developers.facebook.com/tools/debug/) hoặc https://www.opengraph.xyz, dán link `https://<ten-project-cua-ban>.vercel.app/trip/<ma_share_code>` để xem trước bản preview.
   - Bấm nút **"Chia sẻ link nhóm"** ở thanh dưới cùng ứng dụng và gửi vào nhóm **Zalo** hoặc **Messenger**: khung chat sẽ tự động hiện tiêu đề động, mô tả điểm nhấn và ảnh bìa lịch trình.

---

## Bước 5: Xử lý sự cố thường gặp (Troubleshooting)

| Triệu chứng | Nguyên nhân phổ biến | Cách khắc phục |
|---|---|---|
| Trình duyệt báo lỗi `Access to fetch ... has been blocked by CORS policy` | `ALLOWED_ORIGINS` trên Render sai chính tả, thiếu `https://`, hoặc thừa dấu `/` cuối | Sửa `ALLOWED_ORIGINS=https://ten-app.vercel.app` (không có `/` cuối) trên Render và chờ container khởi động lại |
| `/health` trả `503` với `"postgresql": "down"` | Dùng nhầm Direct Host IPv6 của Supabase (`db.<ref>.supabase.co`) hoặc sai mật khẩu DB | Đổi `DATABASE_URL` sang URI của **Supavisor Pooler** (`aws-0-ap-southeast-1.pooler.supabase.com:6543` hoặc `:5432`) |
| `/health` trả `503` với `"redis": "down"` | Dùng `redis://` thay vì `rediss://` với Upstash | Đảm bảo `REDIS_URL` bắt đầu bằng **`rediss://`** (có TLS) |
| Frontend trên Vercel báo `404` khi gọi `/api/destinations` | Quên hậu tố `/api` trong `NEXT_PUBLIC_API_URL` hoặc `API_INTERNAL_URL` | Đặt `NEXT_PUBLIC_API_URL=https://<render-domain>.onrender.com/api` rồi **Redeploy** trên Vercel (biến `NEXT_PUBLIC_*` được nhúng lúc build) |
| Đổi ngân sách xong nhưng gửi lại link lên Facebook/Zalo vẫn hiện số tiền cũ | Crawler của mạng xã hội cache thẻ Open Graph theo URL | Vào Facebook Sharing Debugger bấm **Scrape Again** hoặc chia sẻ bằng mã mới được fork |
