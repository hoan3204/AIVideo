"""Đọc cấu hình từ file .env (nếu có)."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

MEDIA_DIR = BASE_DIR / "media"
MEDIA_DIR.mkdir(exist_ok=True)


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


# auto: model "mock-*" -> mock; ảnh thật -> Pollinations (miễn phí);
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

# --- Kịch bản AI (Gemini) ---
GEMINI_TEXT_MODEL = _env("GEMINI_TEXT_MODEL", "gemini-3.5-flash-lite")
# Model dự phòng khi model chính bị ngừng (404) hoặc quá tải (503/429)
GEMINI_TEXT_FALLBACKS = [m.strip() for m in _env(
    "GEMINI_TEXT_FALLBACKS", "gemini-3.5-flash,gemini-3.8-flash,gemini-flash-latest").split(",") if m.strip()]

# --- Voice (edge-tts) ---
TTS_MAX_RETRIES = int(_env("TTS_MAX_RETRIES", "3"))

# --- Ghép video (FFmpeg qua imageio-ffmpeg) ---
RENDER_FPS = int(_env("RENDER_FPS", "30"))
RENDER_CONCURRENCY = int(_env("RENDER_CONCURRENCY", "2"))
RENDER_SCENE_PADDING = float(_env("RENDER_SCENE_PADDING", "0.4"))  # giây nghỉ sau mỗi cảnh

# --- Database (SQLite) ---
DB_PATH = Path(_env("DB_PATH", str(BASE_DIR / "autovideo.db")))
