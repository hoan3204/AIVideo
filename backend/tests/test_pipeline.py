"""Kiểm thử luồng nghiệp vụ chính ở chế độ MOCK: kịch bản -> lô ảnh -> dự án -> thống kê, hạn mức."""
from app.core import config


def test_script_mock(client, make_user):
    h, _ = make_user()
    r = client.post("/api/script", json={"topic": "Lịch sử Hà Nội", "num_scenes": 4, "language": "vi", "style": "history"}, headers=h)
    assert r.status_code == 200
    d = r.json()
    assert d["source"] == "mock" and len(d["scenes"]) == 4
    assert all(s["narration"] and s["image_prompt"] for s in d["scenes"])


def test_script_validation(client, make_user):
    h, _ = make_user()
    assert client.post("/api/script", json={"topic": "ab"}, headers=h).status_code == 422
    assert client.post("/api/script", json={"topic": "abc", "num_scenes": 99}, headers=h).status_code == 422


def test_job_validation(client, make_user):
    h, _ = make_user()
    assert client.post("/api/jobs", json={"prompts": ["  ", ""]}, headers=h).status_code == 422
    assert client.post("/api/jobs", json={"prompts": ["x"], "aspect_ratio": "4:3"}, headers=h).status_code == 422
    assert client.post("/api/jobs", json={"prompts": ["x"], "concurrency": 0}, headers=h).status_code == 422


def test_batch_creates_project_with_script(client, make_user, run_batch):
    h, user = make_user()
    script = {"title": "Video thử nghiệm", "topic": "Mèo", "language": "vi", "style": "education",
              "source": "mock", "narrations": ["Lời 1", "Lời 2", "Lời 3"]}
    pid = run_batch(h, n=3, script=script)
    d = client.get(f"/api/projects/{pid}", headers=h).json()
    assert d["title"] == "Video thử nghiệm" and d["user_id"] == user["id"]
    assert d["scene_count"] == 3 and d["media_count"] == 3 and d["narration_count"] == 3
    assert [s["narration"] for s in d["scenes"]] == ["Lời 1", "Lời 2", "Lời 3"]
    assert all(s["media_url"] and s["media_status"] == "done" for s in d["scenes"])
    # file media được phục vụ tĩnh
    assert client.get(d["scenes"][0]["media_url"]).status_code == 200


def test_rename_and_delete_project(client, make_user, run_batch):
    h, _ = make_user()
    pid = run_batch(h, n=1)
    assert client.patch(f"/api/projects/{pid}", json={"title": "Tên mới"}, headers=h).json()["title"] == "Tên mới"
    assert client.patch(f"/api/projects/{pid}", json={"title": ""}, headers=h).status_code == 422
    assert client.delete(f"/api/projects/{pid}", headers=h).status_code == 200
    assert client.get(f"/api/projects/{pid}", headers=h).status_code == 404
    assert not (config.MEDIA_DIR / pid).exists()


def test_invalid_project_id(client, make_user):
    h, _ = make_user()
    assert client.get("/api/projects/../../etc", headers=h).status_code in (400, 404)
    assert client.get("/api/projects/abc-def", headers=h).status_code == 400
    assert client.post("/api/render", json={"project_id": "../x"}, headers=h).status_code == 422


def test_render_without_audio_reports_error(client, make_user, run_batch):
    from conftest import wait_job

    h, _ = make_user()
    pid = run_batch(h, n=1)
    r = client.post("/api/render", json={"project_id": pid}, headers=h)
    assert r.status_code == 200
    job = wait_job(client, h, r.json()["job_id"])
    assert job["status"] == "error"  # chưa có voice -> không có gì để ghép


def test_task_runs_and_user_stats(client, make_user, run_batch):
    h, _ = make_user()
    run_batch(h, n=2)
    run_batch(h, n=3)
    st = client.get("/api/auth/me/stats", headers=h).json()
    assert st["projects"] == 2 and st["generated_scenes"] == 5
    assert st["tasks_by_kind"]["media"]["done"] == 2
    assert len(st["recent_tasks"]) == 2
    assert all(t["status"] == "done" and t["duration_seconds"] is not None for t in st["recent_tasks"])
    assert sum(d["media"] for d in st["per_day"]) == 2
    assert client.get("/api/auth/me", headers=h).json()["quota"]["used_24h"] == 2


def test_admin_stats(client, admin_headers, make_user, run_batch):
    h, _ = make_user()
    run_batch(h, n=1)
    st = client.get("/api/admin/stats", headers=admin_headers).json()
    assert st["users"] >= 2 and st["projects"] >= 1
    assert len(st["per_day"]) == 14
    tasks = client.get("/api/admin/tasks?limit=5", headers=admin_headers).json()
    assert 0 < len(tasks) <= 5 and tasks[0]["user_email"]


def test_daily_quota(client, make_user, run_batch, monkeypatch):
    monkeypatch.setattr(config, "DAILY_TASK_QUOTA", 2)
    h, _ = make_user()
    run_batch(h, n=1)
    run_batch(h, n=1)
    r = client.post("/api/jobs", json={"prompts": ["x"], "model": "mock-image"}, headers=h)
    assert r.status_code == 429
    assert client.get("/api/auth/me", headers=h).json()["quota"]["remaining"] == 0


def test_admin_has_no_quota(client, admin_headers, run_batch, monkeypatch):
    monkeypatch.setattr(config, "DAILY_TASK_QUOTA", 1)
    run_batch(admin_headers, n=1)
    run_batch(admin_headers, n=1)
