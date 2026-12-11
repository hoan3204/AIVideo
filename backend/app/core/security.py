"""Băm mật khẩu (bcrypt), phát hành/kiểm tra JWT và chống dò mật khẩu.

Không phụ thuộc database để dễ kiểm thử độc lập.
"""
import re
import threading
import time
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.core import config

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ------------------------------------------------------------ mật khẩu ---


def hash_password(password: str) -> str:
    # bcrypt chỉ dùng 72 byte đầu; giới hạn độ dài ở tầng validate (max 72 ký tự ASCII / ít hơn nếu có dấu)
    return bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt(rounds=12)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:72], password_hash.encode("ascii"))
    except ValueError:  # hash hỏng / sai định dạng
        return False


def password_problem(password: str) -> str | None:
    """Chính sách mật khẩu: >= 8 ký tự, có chữ và số. Trả về thông báo lỗi hoặc None."""
    if len(password) < 8:
        return "Mật khẩu phải có ít nhất 8 ký tự"
    if len(password.encode("utf-8")) > 72:
        return "Mật khẩu quá dài (tối đa 72 byte)"
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Mật khẩu phải có cả chữ và số"
    return None


# ----------------------------------------------------------------- JWT ---


def create_access_token(user_id: int, role: str, minutes: int | None = None) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=minutes if minutes is not None else config.JWT_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, config.JWT_SECRET, algorithm=config.JWT_ALGORITHM)


def decode_token(token: str) -> int | None:
    """Trả về user_id nếu token hợp lệ và chưa hết hạn, ngược lại None."""
    try:
        payload = jwt.decode(token, config.JWT_SECRET, algorithms=[config.JWT_ALGORITHM])
        return int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        return None


# ------------------------------------------------- chống dò mật khẩu ---


class LoginLimiter:
    """Đếm số lần đăng nhập sai theo (IP, email) trong bộ nhớ; vượt ngưỡng -> khoá tạm thời."""

    def __init__(self, max_fails: int, window_seconds: int):
        self.max_fails = max_fails
        self.window = window_seconds
        self._fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> list[float]:
        items = [t for t in self._fails.get(key, []) if now - t < self.window]
        if items:
            self._fails[key] = items
        else:
            self._fails.pop(key, None)
        return items

    def retry_after(self, key: str) -> int:
        """Số giây phải chờ (0 = được phép thử)."""
        with self._lock:
            now = time.monotonic()
            items = self._recent(key, now)
            if len(items) < self.max_fails:
                return 0
            return max(1, int(self.window - (now - items[0])))

    def fail(self, key: str) -> None:
        with self._lock:
            self._fails.setdefault(key, []).append(time.monotonic())

    def reset(self, key: str) -> None:
        with self._lock:
            self._fails.pop(key, None)


login_limiter = LoginLimiter(config.LOGIN_MAX_FAILS, config.LOGIN_LOCK_SECONDS)
