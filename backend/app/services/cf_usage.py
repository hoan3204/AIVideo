"""Bộ đếm neuron Cloudflare Workers AI trong ngày.

Gói miễn phí: 10.000 neuron/ngày, reset lúc 00:00 UTC = 7:00 sáng giờ Việt Nam.
Cloudflare không trả số neuron trong response nên ước lượng theo CF_NEURONS_PER_IMAGE cho mỗi ảnh thành công.
Lưu vào file JSON để khởi động lại server không mất số đã dùng.
"""
import json
import threading
from datetime import datetime, timedelta, timezone

from app.core import config

VN_TZ = timezone(timedelta(hours=7))
RESET_HOUR_VN = 7

_lock = threading.Lock()
_state: dict | None = None


def _now() -> datetime:
    return datetime.now(VN_TZ)


def day_key(now: datetime | None = None) -> str:
    """Ngày tính quota: trước 7h sáng VN vẫn thuộc "ngày hôm trước"."""
    now = (now or _now()).astimezone(VN_TZ)
    return (now - timedelta(hours=RESET_HOUR_VN)).date().isoformat()


def next_reset(now: datetime | None = None) -> datetime:
    now = (now or _now()).astimezone(VN_TZ)
    reset = now.replace(hour=RESET_HOUR_VN, minute=0, second=0, microsecond=0)
    return reset if now < reset else reset + timedelta(days=1)


def _load() -> dict:
    global _state
    if _state is None:
        try:
            _state = json.loads(config.CF_USAGE_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _state = {}
    if _state.get("day") != day_key():
        _state = {"day": day_key(), "neurons": 0.0, "images": 0, "exhausted": False}
    return _state


def _save() -> None:
    try:
        config.CF_USAGE_FILE.write_text(json.dumps(_state), encoding="utf-8")
    except OSError as e:  # không ghi được file thì vẫn đếm trong bộ nhớ
        print(f"[cf_usage] {e!r}")


def add_image(count: int = 1) -> dict:
    with _lock:
        s = _load()
        s["neurons"] = round(s["neurons"] + config.CF_NEURONS_PER_IMAGE * count, 1)
        s["images"] += count
        _save()
        return snapshot_locked(s)


def mark_exhausted() -> None:
    """Cloudflare đã báo hết neuron thật (429) -> các job sau bỏ qua Cloudflare tới lần reset."""
    with _lock:
        s = _load()
        s["exhausted"] = True
        _save()


def budget_left() -> bool:
    """Còn đủ neuron cho 1 ảnh nữa trong ngưỡng CF_DAILY_NEURON_LIMIT không."""
    with _lock:
        s = _load()
        return not s["exhausted"] and s["neurons"] + config.CF_NEURONS_PER_IMAGE <= config.CF_DAILY_NEURON_LIMIT


def snapshot_locked(s: dict) -> dict:
    return {
        "used": s["neurons"], "images": s["images"], "limit": config.CF_DAILY_NEURON_LIMIT,
        "free_quota": 10000, "per_image": config.CF_NEURONS_PER_IMAGE, "exhausted": s["exhausted"],
        "reset_at": next_reset().isoformat(),
    }


def snapshot() -> dict:
    with _lock:
        return snapshot_locked(_load())


def reset_for_tests() -> None:
    global _state
    with _lock:
        _state = {"day": day_key(), "neurons": 0.0, "images": 0, "exhausted": False}
