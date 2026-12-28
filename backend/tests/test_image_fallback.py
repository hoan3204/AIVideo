"""Chuỗi dự phòng ảnh: Cloudflare → Hugging Face Space → báo lỗi (không gọi mạng thật)."""
import asyncio
from datetime import datetime

import httpx
import pytest

from app.core import config
from app.services import cf_usage, jobs, providers


# ------------------------------------------------------ phân biệt 429 ---
def _resp(code: int, body: dict | str) -> httpx.Response:
    if isinstance(body, dict):
        return httpx.Response(code, json=body)
    return httpx.Response(code, text=body)


def test_cf_429_daily_quota_detected():
    r = _resp(429, {"success": False, "errors": [{"code": 4006, "message": "you have used up your daily free "
                                                  "allocation of 10,000 neurons, please upgrade"}]})
    assert providers.cf_is_daily_quota(r)


def test_cf_429_rate_limit_is_not_quota():
    assert not providers.cf_is_daily_quota(_resp(429, {"errors": [{"code": 3040, "message": "Capacity temporarily exceeded"}]}))
    assert not providers.cf_is_daily_quota(_resp(429, "Too Many Requests"))


def test_hf_space_quota_message():
    assert providers.hf_space_quota_message("You have exceeded your GPU quota (60s requested vs. 12s left). Try again in 0:14:30")
    assert providers._parse_quota_wait("Try again in 0:14:30") == 870
    assert not providers.hf_space_quota_message("Connection reset by peer")


# ---------------------------------------------------- bộ đếm neuron ---
def test_cf_day_resets_at_7am_vietnam():
    vn = cf_usage.VN_TZ
    assert cf_usage.day_key(datetime(2026, 12, 16, 6, 59, tzinfo=vn)) == "2026-12-15"
    assert cf_usage.day_key(datetime(2026, 12, 16, 7, 0, tzinfo=vn)) == "2026-12-16"
    assert cf_usage.next_reset(datetime(2026, 12, 16, 6, 0, tzinfo=vn)).hour == 7


def test_cf_budget_threshold(monkeypatch):
    cf_usage.reset_for_tests()
    monkeypatch.setattr(config, "CF_DAILY_NEURON_LIMIT", 100)
    monkeypatch.setattr(config, "CF_NEURONS_PER_IMAGE", 40)
    assert cf_usage.budget_left()
    cf_usage.add_image()
    assert cf_usage.budget_left()  # 40 + 40 <= 100
    cf_usage.add_image()
    assert not cf_usage.budget_left()  # 80 + 40 > 100
    assert cf_usage.snapshot()["used"] == 80
    cf_usage.reset_for_tests()


# ------------------------------------------------------ chuỗi dự phòng ---
@pytest.fixture
def real_cf(client, monkeypatch):
    """Giả lập cấu hình có Cloudflare + HF_TOKEN; các provider bị thay bằng hàm giả."""
    monkeypatch.setattr(config, "APP_MODE", "auto")
    monkeypatch.setattr(config, "CF_ACCOUNT_ID", "acc")
    monkeypatch.setattr(config, "CF_API_TOKEN", "tok")
    monkeypatch.setattr(config, "HF_TOKEN", "hf_x")
    cf_usage.reset_for_tests()
    calls = {"cloudflare": [], "hf-space": [], "pollinations": []}

    async def fake_space(out_dir, index, prompt, aspect, on_status=None, seed=None):
        calls["hf-space"].append((index, seed))
        return f"scene_{index:03d}.jpg"

    async def no_pollinations(*a, **k):
        calls["pollinations"].append(a)
        raise AssertionError("Pollinations không còn trong chuỗi dự phòng")

    monkeypatch.setattr(providers, "hf_space_image", fake_space)
    monkeypatch.setattr(providers, "pollinations_image", no_pollinations)
    monkeypatch.setattr(jobs.project_store, "set_scene_media", lambda *a, **k: None)
    yield calls
    cf_usage.reset_for_tests()


def _run_job(model="cf-flux-schnell", n=4) -> jobs.Job:
    job = jobs.Job(prompts=[f"p{i}" for i in range(n)], model=model, media_type="image",
                   aspect_ratio="9:16", concurrency=2, seed=1234)
    asyncio.run(job._run())
    return job


def _messages(job) -> str:
    return "\n".join(e["message"] for e in job.logs)


def test_cloudflare_quota_switches_to_hf_space(real_cf, monkeypatch):
    async def cf(out_dir, index, *a, **k):
        real_cf["cloudflare"].append(index)
        if index >= 2:
            raise providers.QuotaError("Cloudflare Workers AI: đã dùng hết 10.000 neuron miễn phí trong ngày")
        return f"scene_{index:03d}.jpg"

    monkeypatch.setattr(providers, "cloudflare_image", cf)
    job = _run_job()
    assert all(s["status"] == "done" for s in job.scenes.values())
    assert real_cf["hf-space"] and all(seed == 1234 for _, seed in real_cf["hf-space"])  # giữ seed chung
    assert "sang Hugging Face Space" in _messages(job)
    assert not real_cf["pollinations"]


def test_cloudflare_rate_limit_does_not_switch(real_cf, monkeypatch):
    async def cf(out_dir, index, *a, **k):  # cloudflare_image tự chờ & thử lại khi chỉ là 429 gọi nhanh
        return f"scene_{index:03d}.jpg"

    monkeypatch.setattr(providers, "cloudflare_image", cf)
    job = _run_job()
    assert not real_cf["hf-space"]
    assert "Cloudflare Workers AI" in _messages(job)


def test_neuron_threshold_switches_before_calling_cloudflare(real_cf, monkeypatch):
    monkeypatch.setattr(config, "CF_DAILY_NEURON_LIMIT", 10)

    async def cf(*a, **k):
        raise AssertionError("không được gọi Cloudflare khi đã đạt ngưỡng neuron")

    monkeypatch.setattr(providers, "cloudflare_image", cf)
    job = _run_job()
    assert len(real_cf["hf-space"]) == 4
    assert "neuron hôm nay" in _messages(job)


def test_hf_space_quota_stops_retrying(real_cf, monkeypatch):
    monkeypatch.setattr(config, "CF_DAILY_NEURON_LIMIT", 0)
    space_calls = []

    async def space_quota(out_dir, index, *a, **k):
        space_calls.append(index)
        raise providers.HFSpaceQuotaError("Hugging Face Space: hết hạn mức GPU (ZeroGPU quota)")

    monkeypatch.setattr(providers, "hf_space_image", space_quota)
    job = _run_job(n=6)
    assert all(s["status"] == "error" for s in job.scenes.values())
    assert len(space_calls) <= 2  # chỉ các luồng đang chạy dở; các cảnh sau báo lỗi ngay
    assert _messages(job).count("ZeroGPU quota") >= 1


def test_hf_space_model_forced(real_cf, monkeypatch):
    async def cf(*a, **k):
        raise AssertionError("ép HF Space thì không gọi Cloudflare")

    monkeypatch.setattr(providers, "cloudflare_image", cf)
    job = _run_job(model="hf-space-flux")
    assert len(real_cf["hf-space"]) == 4
    assert "Hugging Face Space (miễn phí)" in _messages(job)
