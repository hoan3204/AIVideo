# AutoVideo Studio — Hệ thống sản xuất video tự động bằng AI

Người dùng nhập **một chủ đề**. Hệ thống tự viết kịch bản nhiều cảnh, tạo ảnh hoặc video AI cho từng cảnh, đọc lời thoại kèm phụ đề, rồi ghép thành **một video MP4 hoàn chỉnh** để đăng YouTube, TikTok hoặc Reels.

Mục lục:
1. [Tính năng](#1-tính-năng)
2. [Kiến trúc](#2-kiến-trúc)
3. [Luồng xử lý chính](#3-luồng-xử-lý-chính)
4. [Thiết kế cơ sở dữ liệu](#4-thiết-kế-cơ-sở-dữ-liệu)
5. [Phân quyền & bảo mật](#5-phân-quyền--bảo-mật)
6. [Danh sách API](#6-danh-sách-api)
7. [Cài đặt & chạy](#7-cài-đặt--chạy)
8. [Cấu hình `.env`](#8-cấu-hình-env)
9. [Kiểm thử](#9-kiểm-thử)
10. [Hạn chế & hướng phát triển](#10-hạn-chế--hướng-phát-triển)

---

## 1. Tính năng

| Nhóm | Chức năng |
|---|---|
| **Kịch bản AI** | Sinh kịch bản ngắn (khoảng 150 chữ) gồm N cảnh bằng Groq, tự chuyển sang Gemini Flash-Lite khi Groq lỗi (6 phong cách, tiếng Việt và tiếng Anh). Mỗi cảnh gồm lời thoại và prompt hình ảnh. Có model dự phòng khi model chính lỗi 404/429/503, và tự dùng kịch bản mẫu khi không có API key. |
| **Ảnh / video hàng loạt** | Tạo song song nhiều cảnh (giới hạn số luồng bằng `asyncio.Semaphore`). Nhà cung cấp: Cloudflare Workers AI & Hugging Face FLUX.1-schnell, Pollinations, Google Imagen; video qua Fal.ai và Replicate (Veo, Kling, Hailuo). Khi hết credit thì tự chuyển nhà cung cấp. |
| **Giọng đọc** | Text-to-speech bằng edge-tts (giọng Việt và Anh, chỉnh được tốc độ). Tạo phụ đề SRT khớp từng từ dựa trên word-boundary. |
| **Hậu kỳ** | Dùng FFmpeg ghép ảnh/video với audio. Có hiệu ứng chuyển động Ken Burns, phụ đề burn-in, xuất 16:9 hoặc 9:16, và kèm file SRT tổng. |
| **Realtime** | Tiến độ từng cảnh và log được đẩy qua WebSocket. Hỗ trợ dừng tác vụ giữa chừng. |
| **Quản lý dự án** | Lưu lịch sử dự án vào SQL Server (SQLite làm dự phòng). Mở lại dự án để làm tiếp, đổi tên, xoá, xem video. |
| **Tài khoản** | Đăng ký, đăng nhập (JWT), hồ sơ, đổi mật khẩu. Mỗi người dùng có kho dự án riêng. |
| **Hạn mức** | Mỗi người dùng được chạy tối đa N tác vụ trong 24 giờ (cấu hình được); admin không bị giới hạn. |
| **Thống kê** | Người dùng xem thống kê cá nhân. Admin xem toàn hệ thống: biểu đồ tác vụ theo ngày, tỉ lệ thành công, thời gian ghép trung bình, model dùng nhiều nhất. |
| **Quản trị** | Danh sách người dùng, khoá và mở khoá tài khoản, cấp hoặc thu hồi quyền admin, nhật ký tác vụ. |

## 2. Kiến trúc

```mermaid
flowchart LR
    U[Trình duyệt] -->|HTTP :5173| FE[Frontend<br/>React 19 · Vite · Tailwind 4]
    FE -->|REST + JWT /api| BE[Backend<br/>Python · FastAPI]
    FE <-->|WebSocket /ws/jobs?token=| BE
    BE -->|SQLAlchemy 2| DB[(SQL Server<br/>dự phòng: SQLite)]
    BE -->|file| MD[/media/&lt;project_id&gt;/]
    BE -->|HTTPS| GM[Google Gemini<br/>kịch bản · Imagen]
    BE -->|HTTPS| IMG[Hugging Face FLUX<br/>Pollinations]
    BE -->|HTTPS| VID[Fal.ai / Replicate<br/>Veo · Kling · Hailuo]
    BE -->|WebSocket| TTS[Microsoft Edge TTS]
    BE -->|subprocess| FF[FFmpeg]
```

### Cấu trúc thư mục backend

```
backend/
├── main.py                 # Điểm khởi động: tạo app, lifespan, CORS, gắn các router
├── copy_db.py              # Chép dữ liệu hai chiều SQLite ↔ SQL Server
├── app/
│   ├── core/               # Hạ tầng dùng chung
│   │   ├── config.py       #   đọc .env
│   │   ├── database.py     #   kết nối SQL Server / SQLite, tạo bảng, tạo admin mặc định
│   │   └── security.py     #   bcrypt, JWT, chống dò mật khẩu
│   ├── models.py           # Bảng ORM: users, projects, scenes, task_runs
│   ├── stores/             # Tầng truy cập dữ liệu
│   │   ├── project_store.py
│   │   ├── user_store.py
│   │   └── task_store.py   #   nhật ký tác vụ, hạn mức, thống kê
│   ├── services/           # Nghiệp vụ
│   │   ├── jobs.py         #   BaseTask / JobManager: tác vụ nền song song + sự kiện realtime
│   │   ├── script_ai.py    #   kịch bản Groq → Gemini
│   │   ├── providers.py    #   nhà cung cấp ảnh/video AI
│   │   ├── voice.py        #   edge-tts + phụ đề
│   │   ├── render.py       #   ghép video
│   │   └── ff.py           #   gọi FFmpeg
│   └── api/                # Tầng giao tiếp (REST + WebSocket)
│       ├── deps.py         #   xác thực, phân quyền, hạn mức, quyền sở hữu
│       ├── schemas.py      #   schema Pydantic cho request
│       ├── auth.py         #   /api/auth/*
│       ├── admin.py        #   /api/admin/*
│       ├── studio.py       #   /api/script, /api/voice, /api/render
│       ├── jobs.py         #   /api/jobs, /ws/jobs/{id}
│       └── projects.py     #   /api/projects
└── tests/                  # pytest
```

Luồng phụ thuộc đi một chiều: `api` → `services` → `stores` → `models` / `core`.

| Thành phần | File | Vai trò |
|---|---|---|
| API & WebSocket | `app/api/*.py` | Định tuyến, validate dữ liệu (Pydantic), kiểm tra quyền sở hữu |
| Xác thực | `app/api/auth.py`, `app/api/deps.py`, `app/core/security.py` | Đăng ký/đăng nhập, JWT, bcrypt, chống dò mật khẩu, hạn mức |
| Quản trị | `app/api/admin.py` | Thống kê, quản lý người dùng, nhật ký tác vụ |
| Tác vụ nền | `app/services/jobs.py` | `BaseTask` / `JobManager`: chạy song song, phát sự kiện, dừng, ghi `task_runs` |
| Kịch bản | `app/services/script_ai.py` | Gọi Gemini với JSON schema, model dự phòng, kịch bản mẫu |
| Nhà cung cấp AI | `app/services/providers.py` | Ảnh và video từ nhiều nhà cung cấp, retry và chờ khi bị rate limit |
| Giọng đọc | `app/services/voice.py` | edge-tts, căn phụ đề theo từ |
| Hậu kỳ | `app/services/render.py`, `app/services/ff.py` | Dựng từng đoạn, nối, burn phụ đề, đo thời lượng |
| Dữ liệu | `app/models.py`, `app/stores/`, `app/core/database.py` | ORM, truy vấn, migration, tạo admin mặc định |
| Giao diện | `frontend/src/` | `App.jsx`, `auth.jsx`, `api.js`, `components/*Panel.jsx` |

## 3. Luồng xử lý chính

### 3.1. Từ chủ đề đến video

```mermaid
sequenceDiagram
    actor U as Người dùng
    participant FE as Frontend
    participant BE as Backend
    participant AI as Gemini / FLUX / TTS
    participant FF as FFmpeg
    U->>FE: Nhập chủ đề, số cảnh, phong cách
    FE->>BE: POST /api/script (JWT)
    BE->>AI: Gemini (JSON schema)
    BE-->>FE: N cảnh {narration, image_prompt}
    FE->>BE: POST /api/jobs {prompts, script}
    BE->>BE: Kiểm tra hạn mức · tạo projects + scenes · task_runs(running)
    BE-->>FE: job_id
    FE->>BE: WS /ws/jobs/{job_id}?token=
    par Song song K luồng
        BE->>AI: Tạo ảnh cảnh i
        BE-->>FE: {type: scene, index, progress, media_url}
    end
    BE-->>FE: {type: job, status: done} · task_runs(done)
    FE->>BE: POST /api/voice {project_id, items}
    BE->>AI: edge-tts từng cảnh -> mp3 + SRT
    FE->>BE: POST /api/render {project_id, aspect, subtitles, motion}
    BE->>FF: Dựng đoạn từng cảnh -> concat -> final_video.mp4
    BE-->>FE: {type: result, video_url, duration}
```

### 3.2. Đăng nhập & gọi API

```mermaid
sequenceDiagram
    participant FE as Frontend
    participant BE as Backend
    participant DB as SQL Server
    FE->>BE: POST /api/auth/login {email, password}
    BE->>BE: Kiểm tra số lần sai (IP + email)
    BE->>DB: SELECT users WHERE email
    BE->>BE: bcrypt.checkpw
    alt Sai mật khẩu
        BE-->>FE: 401 (sai quá 5 lần -> 429 + Retry-After)
    else Đúng
        BE-->>FE: {access_token (JWT HS256, 24h), user}
    end
    FE->>BE: GET /api/projects  (Authorization: Bearer ...)
    BE->>BE: Giải mã JWT -> user · tài khoản còn hoạt động?
    BE->>DB: SELECT projects WHERE user_id = :me
```

### 3.3. Vòng đời một tác vụ nền

`running` → `done` | `stopped` | `error`. Mỗi lần chạy ghi một dòng `task_runs` lúc bắt đầu và cập nhật khi kết thúc (số cảnh thành công/lỗi, thời lượng). Nếu server tắt giữa chừng thì lần khởi động sau sẽ đánh dấu các tác vụ dở dang là `stopped`.

## 4. Thiết kế cơ sở dữ liệu

```mermaid
erDiagram
    users ||--o{ projects : "sở hữu"
    users ||--o{ task_runs : "chạy"
    projects ||--o{ scenes : "gồm"
    users {
        int id PK
        string email UK
        string password_hash "bcrypt"
        string full_name
        string role "user | admin"
        bool is_active
        datetime created_at
        datetime last_login_at
    }
    projects {
        string id PK "= thư mục media"
        int user_id FK
        string title
        text topic
        string language
        string style
        string script_source "gemini | mock | manual"
        string media_type "image | video"
        string model
        string aspect_ratio
        string voice
        string final_video_path
        string final_srt_path
        float final_duration
        datetime created_at
        datetime updated_at
    }
    scenes {
        int id PK
        string project_id FK
        int index "UNIQUE(project_id, index)"
        text image_prompt
        text narration
        string media_path
        string media_status "pending | done | error"
        string audio_path
        string srt_path
        float audio_duration
    }
    task_runs {
        string id PK "= job_id"
        int user_id FK
        string project_id "không FK: giữ lịch sử khi xoá dự án"
        string kind "media | voice | render"
        string detail
        string status
        int scene_count
        int ok_count
        int error_count
        datetime started_at
        datetime finished_at
        float duration_seconds
    }
```

- Xoá dự án thì các cảnh bị xoá theo (`ON DELETE CASCADE`; với SQLite phải bật `PRAGMA foreign_keys`), kèm toàn bộ thư mục `media/<id>/`.
- Cột chứa chữ do người dùng hoặc AI viết có kiểu `NVARCHAR` (SQLAlchemy `Unicode`/`UnicodeText`) để giữ đủ dấu tiếng Việt. Thời gian lưu theo UTC, kiểu `DATETIMEOFFSET`.
- SQL Server bật `READ_COMMITTED_SNAPSHOT`, nên truy vấn đọc không phải chờ tác vụ nền đang ghi. SQLite dùng chế độ `WAL` cho cùng mục đích.
- Ảnh, audio và video nằm trong `media/`; database chỉ lưu đường dẫn.
- **Migration tự động**: với file SQLite tạo trước khi có tính năng đăng nhập, lúc khởi động hệ thống sẽ thêm cột `projects.user_id`, tạo admin mặc định và gán các dự án cũ cho admin.

## 5. Phân quyền & bảo mật

| Vai trò | Quyền |
|---|---|
| Khách | Chỉ trang đăng nhập/đăng ký và `GET /api/health` |
| `user` | Tạo kịch bản, ảnh/video, voice, ghép video **trên dự án của mình**; xem thống kê cá nhân; bị giới hạn N tác vụ / 24 giờ |
| `admin` | Toàn bộ quyền của user, xem mọi dự án (`?all=true`), không giới hạn hạn mức, truy cập `/api/admin/*` |

Các biện pháp đã áp dụng:
- Mật khẩu băm bằng **bcrypt** (cost 12). Chính sách mật khẩu: tối thiểu 8 ký tự, có cả chữ và số.
- **JWT HS256** có hạn dùng. Khoá ký lấy từ `.env`, hoặc tự sinh và lưu vào `backend/.jwt_secret`. Token giả mạo, hết hạn hoặc dùng thuật toán `none` đều bị từ chối.
- Tài khoản bị khoá thì token cũ mất hiệu lực ngay, vì mỗi request đều kiểm tra `is_active`.
- **Chống dò mật khẩu**: sai 5 lần thì khoá 5 phút theo cặp (IP, email), trả `429` kèm `Retry-After`.
- **Kiểm tra quyền sở hữu** ở mọi endpoint project/job/voice/render. Truy cập dữ liệu của người khác nhận `404`, nên không lộ việc dữ liệu đó có tồn tại.
- WebSocket xác thực bằng `?token=`. Kênh `/ws` chung chỉ dành cho admin.
- Admin không thể tự hạ quyền hay tự khoá mình, và hệ thống luôn giữ ít nhất một admin đang hoạt động.
- Validate đầu vào bằng Pydantic. `project_id` chỉ chấp nhận chữ và số, chống path traversal.
- API key của nhà cung cấp AI chỉ nằm ở backend (`.env` không được commit).

## 6. Danh sách API

Tài liệu tương tác (Swagger) có tại **http://localhost:8000/docs** khi backend đang chạy.

| Method | Endpoint | Quyền | Mô tả |
|---|---|---|---|
| POST | `/api/auth/register` | công khai | Đăng ký, trả token |
| POST | `/api/auth/login` | công khai | Đăng nhập |
| GET / PATCH | `/api/auth/me` | user | Hồ sơ và hạn mức / sửa họ tên |
| POST | `/api/auth/change-password` | user | Đổi mật khẩu |
| GET | `/api/auth/me/stats` | user | Thống kê cá nhân và 20 tác vụ gần nhất |
| POST | `/api/script` | user | Sinh kịch bản AI |
| POST | `/api/jobs` | user + hạn mức | Tạo ảnh/video hàng loạt |
| GET | `/api/jobs`, `/api/jobs/{id}` | chủ job | Trạng thái job |
| POST | `/api/jobs/{id}/stop` | chủ job | Dừng job |
| POST | `/api/voice` | chủ dự án + hạn mức | Tạo giọng đọc và phụ đề |
| POST | `/api/render` | chủ dự án + hạn mức | Ghép video cuối |
| GET | `/api/projects[?all=true]` | user (admin: all) | Danh sách dự án |
| GET / PATCH / DELETE | `/api/projects/{id}` | chủ dự án | Chi tiết / đổi tên / xoá |
| GET | `/api/admin/stats?days=14` | admin | Thống kê hệ thống |
| GET | `/api/admin/users` | admin | Danh sách người dùng |
| PATCH | `/api/admin/users/{id}` | admin | Đổi vai trò, khoá/mở khoá |
| GET | `/api/admin/tasks?limit=50` | admin | Nhật ký tác vụ |
| WS | `/ws/jobs/{id}?token=` | chủ job | Sự kiện realtime: `log`, `scene`, `result`, `job` |

## 7. Cài đặt & chạy

Yêu cầu: Python 3.12 trở lên, Node.js 20 trở lên. Không cần cài FFmpeg riêng vì `imageio-ffmpeg` đã kèm sẵn.

```bash
# Backend
cd backend
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # điền GEMINI_API_KEY, HF_TOKEN... (có thể bỏ trống để chạy Mock)
uvicorn main:app --reload --port 8000

# Frontend (terminal khác)
cd frontend
npm install
npm run dev                       # http://localhost:5173
```

Lần chạy đầu, hệ thống tạo tài khoản admin **`admin@autovideo.local` / `Admin@123`** (đổi được qua `ADMIN_EMAIL`, `ADMIN_PASSWORD`). Hãy đổi mật khẩu sau khi đăng nhập.

**Chạy demo không cần API key**: đặt `APP_MODE=mock` (hoặc chọn model "Mock"). Khi đó kịch bản dùng bản mẫu và ảnh được vẽ bằng Pillow. Phần voice (edge-tts) và ghép video (FFmpeg) vẫn chạy thật.

### Cơ sở dữ liệu

Để trống `DATABASE_URL` thì backend chạy bằng SQLite (`backend/autovideo.db`), không cần cài gì thêm. Để dùng SQL Server:

1. Cài SQL Server (bản Express là đủ) và [ODBC Driver 17 for SQL Server](https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server).
2. Bỏ dấu `#` ở dòng `DATABASE_URL` trong `backend/.env` (mẫu có sẵn trong `.env.example`). Database và các bảng được tạo tự động ở lần chạy đầu.
3. Có dữ liệu SQLite cũ thì chép sang **trước** khi khởi động backend:

```bash
npm run db:to-sqlserver     # autovideo.db -> SQL Server
npm run db:to-sqlite        # SQL Server -> autovideo.db (cập nhật bản dự phòng)
```

Hai CSDL **không tự đồng bộ**. Lệnh chép thay thế toàn bộ dữ liệu ở đích: nó hỏi lại, sao lưu đích vào `backend/backups/`, rồi so khớp từng dòng trước khi commit. Hãy tắt backend khi chạy.

Khi SQL Server gặp sự cố: thêm `#` trước dòng `DATABASE_URL` rồi khởi động lại backend, hệ thống chạy bằng SQLite với dữ liệu của lần `db:to-sqlite` gần nhất. Dòng log `[db] Đang dùng ...` cho biết đang dùng CSDL nào.

## 8. Cấu hình `.env`

Xem đầy đủ trong `backend/.env.example`. Các nhóm chính:

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `APP_MODE` | `auto` | `auto` / `mock` / `real` |
| `GROQ_API_KEY` | — | Kịch bản AI (nhà cung cấp mặc định) |
| `GEMINI_API_KEY` | — | Kịch bản dự phòng (Gemini Flash-Lite) và ảnh Imagen |
| `CF_ACCOUNT_ID`, `CF_API_TOKEN` | — | Ảnh FLUX.1-schnell qua Cloudflare Workers AI (model mặc định) |
| `HF_TOKEN` | — | Ảnh FLUX.1-schnell qua Hugging Face |
| `FAL_KEY` / `REPLICATE_API_TOKEN` | — | Video AI |
| `JWT_SECRET` | tự sinh | Khoá ký JWT |
| `JWT_EXPIRE_MINUTES` | `1440` | Thời hạn phiên đăng nhập |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | `admin@autovideo.local` / `Admin@123` | Admin mặc định |
| `DAILY_TASK_QUOTA` | `30` | Số tác vụ mỗi user trong 24 giờ (0 = không giới hạn) |
| `LOGIN_MAX_FAILS` / `LOGIN_LOCK_SECONDS` | `5` / `300` | Chống dò mật khẩu |
| `ALLOW_REGISTER` | `true` | Cho phép tự đăng ký |
| `DATABASE_URL` | trống (= SQLite) | Chuỗi kết nối SQL Server |
| `DB_PATH` / `MEDIA_DIR` | `autovideo.db` / `media` | File SQLite / thư mục ảnh, audio, video |

## 9. Kiểm thử

```bash
cd backend
pip install -r requirements-dev.txt
python -m pytest            # 121 test, khoảng 1 phút, không cần mạng hay API key
```

Bộ test chạy trên DB SQLite và thư mục media **tạm**, ở chế độ Mock. Muốn chạy trên SQL Server thì đặt `TEST_DATABASE_URL` trỏ tới một database riêng có chữ `test` trong tên (dữ liệu trong đó bị xoá mỗi lần chạy).

Các file chính:

| File | Nội dung | Số test |
|---|---|---|
| `tests/test_security.py` | bcrypt, chính sách mật khẩu, JWT (hết hạn, giả mạo, `alg=none`), bộ đếm đăng nhập sai | 15 |
| `tests/test_auth.py` | Đăng ký (trùng email, dữ liệu sai, không tự nâng quyền), đăng nhập, khoá sau 5 lần sai, endpoint bắt buộc token, hồ sơ, đổi mật khẩu | 11 |
| `tests/test_permissions.py` | Cách ly dữ liệu giữa người dùng (project, job, WebSocket), quyền admin, khoá tài khoản, cấp/thu quyền, không tự hạ quyền | 10 |
| `tests/test_pipeline.py` | Kịch bản Mock, validate job, chạy lô ảnh end-to-end, gắn lời thoại, đổi tên/xoá dự án, `project_id` không hợp lệ, render khi chưa có voice, thống kê, hạn mức 24 giờ | 11 |
| `tests/test_database.py` | Giữ dấu tiếng Việt, chép dữ liệu hai chiều, huỷ khi chép lỗi, nâng cấp file SQLite cũ | 6 |

## 10. Hạn chế & hướng phát triển

- File trong `/media` được phục vụ tĩnh, chỉ bảo vệ bằng tên thư mục ngẫu nhiên 12 ký tự hex. Có thể nâng cấp lên URL có chữ ký và thời hạn.
- Job đang chạy chỉ nằm trong bộ nhớ của một tiến trình. Muốn chạy nhiều máy thì cần hàng đợi (Celery/RQ với Redis).
- SQL Server Express giới hạn 10 GB mỗi database, đủ dùng vì media lưu ngoài database.
- Hướng phát triển: đăng trực tiếp lên YouTube/TikTok qua OAuth, nhạc nền tự động, sửa và tạo lại từng cảnh, mẫu video theo ngành, ước tính chi phí API cho mỗi video.
