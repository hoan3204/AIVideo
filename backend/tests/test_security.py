"""Kiểm thử đơn vị cho module security (không cần server)."""
import time

import jwt
import pytest

from app.core import config, security


def test_hash_and_verify_password():
    h = security.hash_password("Matkhau123")
    assert h != "Matkhau123" and h.startswith("$2")
    assert security.verify_password("Matkhau123", h)
    assert not security.verify_password("matkhau123", h)


def test_verify_password_with_broken_hash_returns_false():
    assert security.verify_password("abc", "không-phải-bcrypt") is False


def test_same_password_gives_different_hashes():
    assert security.hash_password("Matkhau123") != security.hash_password("Matkhau123")


@pytest.mark.parametrize("pw, ok", [
    ("short1", False),          # < 8 ký tự
    ("chiconchu", False),       # không có số
    ("12345678", False),        # không có chữ
    ("Matkhau123", True),
    ("a1" + "x" * 80, False),   # > 72 byte
])
def test_password_policy(pw, ok):
    assert (security.password_problem(pw) is None) is ok


def test_token_roundtrip():
    token = security.create_access_token(42, "user")
    assert security.decode_token(token) == 42


def test_expired_token_is_rejected():
    token = security.create_access_token(42, "user", minutes=-1)
    assert security.decode_token(token) is None


def test_tampered_token_is_rejected():
    forged = jwt.encode({"sub": "1", "role": "admin"}, "khoa-sai-dai-hon-32-byte-de-khong-canh-bao", algorithm="HS256")
    assert security.decode_token(forged) is None
    assert security.decode_token("abc.def.ghi") is None
    assert security.decode_token("") is None


def test_token_signed_with_none_algorithm_is_rejected():
    forged = jwt.encode({"sub": "1"}, key=None, algorithm="none")
    assert security.decode_token(forged) is None


def test_login_limiter_locks_and_resets():
    lim = security.LoginLimiter(max_fails=3, window_seconds=60)
    for _ in range(3):
        assert lim.retry_after("k") == 0
        lim.fail("k")
    assert lim.retry_after("k") > 0
    assert lim.retry_after("khac") == 0  # khoá theo từng khoá riêng
    lim.reset("k")
    assert lim.retry_after("k") == 0


def test_login_limiter_window_expires():
    lim = security.LoginLimiter(max_fails=1, window_seconds=0.1)
    lim.fail("k")
    assert lim.retry_after("k") > 0
    time.sleep(0.15)
    assert lim.retry_after("k") == 0


def test_jwt_secret_is_configured():
    assert len(config.JWT_SECRET) >= 32
