"""Cấu hình chung cho pytest.

Toàn bộ test chạy trên DB SQLite và thư mục media TẠM, ở chế độ MOCK (không gọi API thật, không cần mạng).
Biến môi trường phải được đặt TRƯỚC khi import các module của backend.

Chạy cùng bộ test trên SQL Server: đặt TEST_DATABASE_URL trỏ tới một database RIÊNG có chữ "test" trong tên
(toàn bộ bảng trong đó bị xoá và tạo lại mỗi lần chạy).
"""
import os
import sys
import tempfile
import time
import uuid
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="autovideo_test_"))
os.environ.update({
    "DATABASE_URL": os.getenv("TEST_DATABASE_URL", ""),  # trống = SQLite tạm
    "DB_PATH": str(_TMP / "test.db"),
    "MEDIA_DIR": str(_TMP / "media"),
    "APP_MODE": "mock",
    "MOCK_DELAY_SECONDS": "0",
    "GEMINI_API_KEY": "",
    "GROQ_API_KEY": "",
    "GOOGLE_API_KEY": "",
    "HF_TOKEN": "",
    "CF_USAGE_FILE": str(_TMP / "cf_usage.json"),
    "SCRIPT_LOG_FILE": str(_TMP / "script.log"),
    "JWT_SECRET": "test-secret-key-for-pytest-only-0123456789",
    "ADMIN_EMAIL": "admin@test.local",
    "ADMIN_PASSWORD": "Admin@123",
    "DAILY_TASK_QUOTA": "1000",
    "LOGIN_MAX_FAILS": "5",
})
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from app.core import database  # noqa: E402

if database.engine.dialect.name != "sqlite":
    if "test" not in (database.engine.url.database or "").lower():
        raise RuntimeError("TEST_DATABASE_URL phải trỏ tới database có chữ 'test' trong tên (dữ liệu sẽ bị xoá)")
    database.create_tables(database.engine)
    database.Base.metadata.drop_all(database.engine)

ADMIN = {"email": "admin@test.local", "password": "Admin@123"}


@pytest.fixture(scope="session")
def client():
    with TestClient(main.app) as c:  # chạy lifespan: tạo bảng + admin mặc định
        yield c


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="session")
def admin_headers(client):
    r = client.post("/api/auth/login", json=ADMIN)
    assert r.status_code == 200, r.text
    return _auth(r.json()["access_token"])


@pytest.fixture
def make_user(client):
    """Tạo nhanh 1 người dùng mới, trả về (headers, user)."""

    def _make(name: str = "Người dùng test"):
        email = f"u_{uuid.uuid4().hex[:10]}@test.local"
        r = client.post("/api/auth/register", json={"email": email, "password": "Matkhau123", "full_name": name})
        assert r.status_code == 201, r.text
        data = r.json()
        return _auth(data["access_token"]), data["user"]

    return _make


def wait_job(client, headers, job_id: str, timeout: float = 20) -> dict:
    """Chờ tác vụ nền chạy xong (job chạy trên event loop của TestClient)."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        d = client.get(f"/api/jobs/{job_id}", headers=headers).json()
        if d["status"] != "running":
            return d
        time.sleep(0.05)
    raise TimeoutError(f"Job {job_id} chưa xong sau {timeout}s")


@pytest.fixture
def run_batch(client):
    """Chạy 1 lô ảnh MOCK và chờ xong; trả về project_id."""

    def _run(headers, n: int = 3, script: dict | None = None) -> str:
        body = {"prompts": [f"prompt cảnh {i}" for i in range(1, n + 1)], "model": "mock-image",
                "media_type": "image", "aspect_ratio": "16:9", "concurrency": 2}
        if script:
            body["script"] = script
        r = client.post("/api/jobs", json=body, headers=headers)
        assert r.status_code == 200, r.text
        job = wait_job(client, headers, r.json()["job_id"])
        assert job["status"] == "done", job
        return r.json()["project_id"]

    return _run
