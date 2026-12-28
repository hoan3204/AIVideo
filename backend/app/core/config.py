"""Đọc cấu hình từ file .env (nếu có)."""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# Console Windows (cp1258/cp1252) không in được tiếng Việt -> print() ném UnicodeEncodeError lúc khởi động
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

BASE_DIR = Path(__file__).resolve().parents[2]  # thư mục backend/ (chứa .env, media/, autovideo.db)
load_dotenv(BASE_DIR / ".env")


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


MEDIA_DIR = Path(_env("MEDIA_DIR", str(BASE_DIR / "media")))
MEDIA_DIR.mkdir(parents=True, exist_ok=True)


# auto: model "mock-*" -> mock; ảnh thật -> Cloudflare → Hugging Face Space (miễn phí);
#       video thật -> Fal.ai/Replicate nếu có key, không có key thì tự lùi về mock.
# mock: luôn giả lập.   real: luôn gọi API thật (báo lỗi nếu thiếu key).
APP_MODE = _env("APP_MODE", "auto").lower()

MAX_CONCURRENCY = int(_env("MAX_CONCURRENCY", "16"))
MOCK_DELAY_SECONDS = float(_env("MOCK_DELAY_SECONDS", "2"))

# --- Ảnh ---
POLLINATIONS_TOKEN = _env("POLLINATIONS_TOKEN")  # không bắt buộc
# Gói miễn phí: ~1 ảnh / 45s / IP -> tự chờ & thử lại
POLLINATIONS_MAX_RETRIES = int(_env("POLLINATIONS_MAX_RETRIES", "20"))
GEMINI_API_KEY = _env("GEMINI_API_KEY") or _env("GOOGLE_API_KEY")
# Hugging Face Inference Providers (FLUX.1-schnell: 4 bước suy luận, rất nhanh)
HF_TOKEN = _env("HF_TOKEN") or _env("HUGGINGFACE_API_KEY")
HF_IMAGE_MODEL = _env("HF_IMAGE_MODEL", "black-forest-labs/FLUX.1-schnell")
HF_PROVIDER = _env("HF_PROVIDER", "auto")  # auto | fal-ai | wavespeed | ...
HF_TIMEOUT_SECONDS = int(_env("HF_TIMEOUT_SECONDS", "120"))
IMAGEN_MODEL = _env("IMAGEN_MODEL", "imagen-4.0-generate-001")
# Cloudflare Workers AI (FLUX.1-schnell, gói miễn phí 10.000 neuron/ngày)
CF_ACCOUNT_ID = _env("CF_ACCOUNT_ID")
CF_API_TOKEN = _env("CF_API_TOKEN")
CF_IMAGE_MODEL = _env("CF_IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell")
CF_STEPS = int(_env("CF_STEPS", "4"))  # 1-8
CF_TIMEOUT_SECONDS = int(_env("CF_TIMEOUT_SECONDS", "120"))
# Số request ảnh gửi Cloudflare cùng lúc (toàn server) — nhiều hơn dễ dính 429 "gọi quá nhanh"
CF_MAX_CONCURRENCY = max(1, int(_env("CF_MAX_CONCURRENCY", "2")))
# Bộ đếm neuron trong ngày (reset 0h UTC = 7h sáng giờ VN): đạt ngưỡng này thì tự chuyển sang HF Space
CF_DAILY_NEURON_LIMIT = float(_env("CF_DAILY_NEURON_LIMIT", "9000"))
# Ước lượng neuron cho 1 ảnh flux-1-schnell 1024x1024: 4 tile 512² x 4.8 + steps x 9.6 (bảng giá Workers AI)
CF_NEURONS_PER_IMAGE = float(_env("CF_NEURONS_PER_IMAGE", str(4 * 4.8 + max(1, min(CF_STEPS, 8)) * 9.6)))
CF_USAGE_FILE = Path(_env("CF_USAGE_FILE", str(BASE_DIR / ".cf_usage.json")))
# Hugging Face Space (Gradio, ZeroGPU miễn phí) — gọi qua gradio_client, dùng HF_TOKEN để tính quota theo tài khoản
HF_SPACE_ID = _env("HF_SPACE_ID", "black-forest-labs/FLUX.1-schnell")
HF_SPACE_API = _env("HF_SPACE_API", "/infer")
HF_SPACE_CONCURRENCY = max(1, int(_env("HF_SPACE_CONCURRENCY", "1")))
HF_SPACE_TIMEOUT_SECONDS = int(_env("HF_SPACE_TIMEOUT_SECONDS", "300"))
# Sau khi hết ZeroGPU quota: không gọi lại Space trong khoảng này (nếu thông báo lỗi không nói rõ thời gian chờ)
HF_SPACE_QUOTA_COOLDOWN = int(_env("HF_SPACE_QUOTA_COOLDOWN", "900"))

# --- Video ---
VIDEO_PROVIDER = _env("VIDEO_PROVIDER", "auto").lower()  # auto | fal | replicate
FAL_KEY = _env("FAL_KEY")
REPLICATE_API_TOKEN = _env("REPLICATE_API_TOKEN")

# Ánh xạ model ở frontend -> endpoint của nhà cung cấp (ghi đè được qua .env)
FAL_MODELS = {
    "veo": _env("FAL_MODEL_VEO", "fal-ai/veo3/fast"),
    "kling": _env("FAL_MODEL_KLING", "fal-ai/kling-video/v2.1/standard/text-to-video"),
    "runway": _env("FAL_MODEL_RUNWAY", "fal-ai/minimax/hailuo-02/standard/text-to-video"),
}
REPLICATE_MODELS = {
    "veo": _env("REPLICATE_MODEL_VEO", "google/veo-3-fast"),
    "kling": _env("REPLICATE_MODEL_KLING", "kwaivgi/kling-v1.6-standard"),
    "runway": _env("REPLICATE_MODEL_RUNWAY", "minimax/video-01"),
}

VIDEO_TIMEOUT_SECONDS = int(_env("VIDEO_TIMEOUT_SECONDS", "900"))


def video_provider() -> str | None:
    """Trả về 'fal' | 'replicate' | None tuỳ theo key đang có."""
    if VIDEO_PROVIDER == "fal":
        return "fal" if FAL_KEY else None
    if VIDEO_PROVIDER == "replicate":
        return "replicate" if REPLICATE_API_TOKEN else None
    if FAL_KEY:
        return "fal"
    if REPLICATE_API_TOKEN:
        return "replicate"
    return None

# --- Kịch bản AI: Groq (mặc định) -> Gemini Flash-Lite -> Cloudflare -> Mock ---
# Groq: miễn phí, rất nhanh — https://console.groq.com/keys
GROQ_API_KEY = _env("GROQ_API_KEY")
# Groq không còn model Llama sinh văn bản (kiểm tra 12/2026); Qwen trả token đầu nhanh nhất và tắt được suy luận
GROQ_TEXT_MODEL = _env("GROQ_TEXT_MODEL", "qwen/qwen3.8-27b")
# Model dự phòng khi model chính bị Groq ngừng cung cấp (404 / decommissioned)
GROQ_TEXT_FALLBACKS = [m.strip() for m in _env(
    "GROQ_TEXT_FALLBACKS", "openai/gpt-oss-20b").split(",") if m.strip()]
GROQ_MAX_TOKENS = int(_env("GROQ_MAX_TOKENS", "400"))
GROQ_TIMEOUT_SECONDS = float(_env("GROQ_TIMEOUT_SECONDS", "10"))  # quá hạn -> sang Gemini
# Dự phòng #1 khi Groq lỗi: Gemini Flash-Lite
GEMINI_TEXT_MODEL = _env("GEMINI_TEXT_MODEL", "gemini-3.5-flash-lite")
# Model dự phòng khi model chính bị ngừng (404) hoặc quá tải (503/429)
GEMINI_TEXT_FALLBACKS = [m.strip() for m in _env(
    "GEMINI_TEXT_FALLBACKS", "gemini-3.5-flash").split(",") if m.strip()]
# Thời gian chờ tối đa cho Gemini; quá hạn / 503 / 429 -> bỏ qua mọi model Gemini còn lại, sang Cloudflare ngay.
# (Không dùng gemini-3.8-flash: model suy luận, mất 100–225 giây cho một kịch bản.)
GEMINI_TIMEOUT_SECONDS = float(_env("GEMINI_TIMEOUT_SECONDS", "12"))
# Log mỗi lần tạo kịch bản (model nào viết, mất bao giây, model nào bị bỏ qua); để trống = chỉ in ra console
SCRIPT_LOG_FILE = _env("SCRIPT_LOG_FILE", str(BASE_DIR / "logs" / "script.log"))
# Dự phòng #2: LLM trên Cloudflare Workers AI (dùng chung CF_ACCOUNT_ID / CF_API_TOKEN)
CF_TEXT_MODEL = _env("CF_TEXT_MODEL", "@cf/meta/llama-3.3-70b-instruct-fp8-fast")

# --- Voice (edge-tts) ---
TTS_MAX_RETRIES = int(_env("TTS_MAX_RETRIES", "5"))
# edge-tts mặc định chờ 60s khi dịch vụ im lặng -> cắt sớm để thử lại nhanh (1 cảnh thường xong trong < 10s)
TTS_RECEIVE_TIMEOUT = int(_env("TTS_RECEIVE_TIMEOUT", "20"))

# --- Ghép video (FFmpeg qua imageio-ffmpeg) ---
RENDER_FPS = int(_env("RENDER_FPS", "30"))
RENDER_CONCURRENCY = int(_env("RENDER_CONCURRENCY", "2"))
RENDER_SCENE_PADDING = float(_env("RENDER_SCENE_PADDING", "0.4"))  # giây nghỉ sau mỗi cảnh
# Thư viện nhạc nền / SFX / lớp phủ (bụi, mưa) cho preset "Viral Shorts": assets/music/<thư mục>/*.mp3,
# assets/sfx/<thư mục>/whoosh*.mp3 + boom*.mp3, assets/overlays/*.mp4 (blend kiểu screen)
ASSETS_DIR = Path(_env("ASSETS_DIR", str(BASE_DIR / "assets")))

# --- Database ---
# DATABASE_URL có giá trị -> dùng CSDL đó (SQL Server); để trống -> SQLite dự phòng ở DB_PATH
DB_PATH = Path(_env("DB_PATH", str(BASE_DIR / "autovideo.db")))
SQLITE_URL = f"sqlite:///{DB_PATH.as_posix()}"
DATABASE_URL = _env("DATABASE_URL") or SQLITE_URL

# --- Xác thực & phân quyền ---
def _jwt_secret() -> str:
    """Lấy JWT_SECRET từ .env; nếu trống thì sinh 1 lần và lưu vào backend/.jwt_secret (không commit)."""
    secret = _env("JWT_SECRET")
    if secret:
        return secret
    f = BASE_DIR / ".jwt_secret"
    if f.is_file() and f.read_text(encoding="utf-8").strip():
        return f.read_text(encoding="utf-8").strip()
    import secrets

    secret = secrets.token_urlsafe(48)
    f.write_text(secret, encoding="utf-8")
    return secret


JWT_SECRET = _jwt_secret()
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(_env("JWT_EXPIRE_MINUTES", str(60 * 24)))  # 1 ngày

# Tài khoản quản trị được tạo tự động ở lần chạy đầu (nếu chưa có admin nào)
ADMIN_EMAIL = _env("ADMIN_EMAIL", "admin@autovideo.local").lower()
ADMIN_PASSWORD = _env("ADMIN_PASSWORD", "Admin@123")

# Hạn mức: số tác vụ (ảnh/video, voice, ghép video) mỗi người dùng được chạy trong 1 ngày; 0 = không giới hạn
DAILY_TASK_QUOTA = int(_env("DAILY_TASK_QUOTA", "30"))
# Chống dò mật khẩu: khoá đăng nhập tạm thời sau N lần sai trong cửa sổ thời gian
LOGIN_MAX_FAILS = int(_env("LOGIN_MAX_FAILS", "5"))
LOGIN_LOCK_SECONDS = int(_env("LOGIN_LOCK_SECONDS", "300"))
ALLOW_REGISTER = _env("ALLOW_REGISTER", "true").lower() in ("1", "true", "yes")

CORS_ORIGINS = [o.strip() for o in _env(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]
