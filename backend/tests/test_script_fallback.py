"""Chuỗi dự phòng kịch bản: Gemini -> Groq -> Cloudflare Workers AI -> Mock. Không gọi mạng thật."""
import asyncio
import json

import httpx
import pytest

from app.core import config
from app.services import script_ai


@pytest.fixture
def real_keys(monkeypatch):
    monkeypatch.setattr(config, "APP_MODE", "auto")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "gemini-key")
    monkeypatch.setattr(config, "CF_ACCOUNT_ID", "acc")
    monkeypatch.setattr(config, "CF_API_TOKEN", "tok")
    monkeypatch.setattr(config, "GROQ_API_KEY", "")  # mặc định tắt Groq; test Groq tự bật


def _gemini_overloaded(monkeypatch):
    async def fake(*a, **k):
        raise script_ai.GeminiOverloaded("Không model Gemini nào khả dụng (m1: 503; m2: 503)")
    monkeypatch.setattr(script_ai, "_gemini_script", fake)


def _mock_cf(monkeypatch, handler):
    real_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient",
                        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))


SHEET = "30-year-old Vietnamese woman, short black hair, brown eyes, red raincoat, scar on chin"


def _cf_body(n):
    return {"title": "Tiêu đề", "character_sheet": SHEET, "scenes": [
        {"scene_number": i, "narration": f"Lời {i}", "action": f"action {i} in place {i}", "lighting": f"light {i}"}
        for i in range(1, n + 1)]}


@pytest.mark.parametrize("as_string", [True, False])
def test_overloaded_gemini_falls_back_to_cloudflare(monkeypatch, real_keys, as_string):
    _gemini_overloaded(monkeypatch)
    seen = {}

    def handler(req):
        seen["url"] = str(req.url)
        seen["auth"] = req.headers["authorization"]
        seen["body"] = json.loads(req.content)
        body = _cf_body(3)
        resp = "```json\n" + json.dumps(body) + "\n```" if as_string else body
        return httpx.Response(200, json={"success": True, "result": {"response": resp}})

    _mock_cf(monkeypatch, handler)
    res = asyncio.run(script_ai.generate_script("chủ đề", 3, "vi", "science"))
    assert res["source"] == "cloudflare"
    assert res["model"] == "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
    assert [s["scene_number"] for s in res["scenes"]] == [1, 2, 3]
    assert "Cloudflare" in res["warning"] and "quá tải" in res["warning"]
    assert seen["url"].endswith("/accounts/acc/ai/run/@cf/meta/llama-3.3-70b-instruct-fp8-fast")
    assert seen["auth"] == "Bearer tok"
    assert seen["body"]["response_format"]["type"] == "json_schema"


def test_cloudflare_failure_falls_back_to_mock(monkeypatch, real_keys):
    _gemini_overloaded(monkeypatch)
    _mock_cf(monkeypatch, lambda req: httpx.Response(500, text="boom"))
    res = asyncio.run(script_ai.generate_script("chủ đề", 4, "vi", "science"))
    assert res["source"] == "mock" and len(res["scenes"]) == 4
    assert "Cloudflare Workers AI thất bại" in res["warning"] and "Gemini quá tải" in res["warning"]


def test_no_cf_credentials_goes_straight_to_mock(monkeypatch, real_keys):
    monkeypatch.setattr(config, "CF_API_TOKEN", "")
    _gemini_overloaded(monkeypatch)
    _mock_cf(monkeypatch, lambda req: pytest.fail("không được gọi Cloudflare"))
    res = asyncio.run(script_ai.generate_script("chủ đề", 2, "en", "history"))
    assert res["source"] == "mock" and "CF_ACCOUNT_ID" in res["warning"]


def test_any_gemini_error_falls_through_to_next_provider(monkeypatch, real_keys):
    async def fake(*a, **k):
        raise ValueError("API key không hợp lệ")
    monkeypatch.setattr(script_ai, "_gemini_script", fake)
    _mock_cf(monkeypatch, lambda req: httpx.Response(200, json={"result": {"response": _cf_body(2)}}))
    res = asyncio.run(script_ai.generate_script("chủ đề", 2, "vi", "mystery"))
    assert res["source"] == "cloudflare" and "Gemini thất bại" in res["warning"]


def test_real_mode_raises_when_all_providers_fail(monkeypatch, real_keys):
    monkeypatch.setattr(config, "APP_MODE", "real")
    _gemini_overloaded(monkeypatch)
    _mock_cf(monkeypatch, lambda req: httpx.Response(500, text="boom"))
    with pytest.raises(RuntimeError, match="Cloudflare"):
        asyncio.run(script_ai.generate_script("chủ đề", 2, "vi", "science"))


def _groq_reply(body):
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": json.dumps(body)}}]})


def test_overloaded_gemini_falls_back_to_groq_before_cloudflare(monkeypatch, real_keys):
    monkeypatch.setattr(config, "GROQ_API_KEY", "gsk-test")
    _gemini_overloaded(monkeypatch)
    seen = {}

    def handler(req):
        assert "groq.com" in str(req.url), "Groq phải được gọi trước Cloudflare"
        seen["auth"] = req.headers["authorization"]
        seen["body"] = json.loads(req.content)
        return _groq_reply(_cf_body(3))

    _mock_cf(monkeypatch, handler)
    res = asyncio.run(script_ai.generate_script("chủ đề", 3, "vi", "mystery"))
    assert res["source"] == "groq" and res["model"] == "llama-3.3-70b-versatile"
    assert "Groq AI" in res["warning"] and "quá tải" in res["warning"]
    assert seen["auth"] == "Bearer gsk-test"
    assert seen["body"]["model"] == "llama-3.3-70b-versatile"
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert seen["body"]["messages"][0]["role"] == "system"
    assert "Chào mừng các bạn" in seen["body"]["messages"][0]["content"]  # danh sách câu mở đầu bị cấm


def test_groq_retired_model_uses_fallback(monkeypatch, real_keys):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "GROQ_API_KEY", "gsk-test")
    monkeypatch.setattr(config, "GROQ_TEXT_FALLBACKS", ["openai/gpt-oss-120b"])
    models = []

    def handler(req):
        models.append(json.loads(req.content)["model"])
        if models[-1] == "llama-3.3-70b-versatile":
            return httpx.Response(404, json={"error": {"code": "model_not_found"}})
        return _groq_reply(_cf_body(2))

    _mock_cf(monkeypatch, handler)
    res = asyncio.run(script_ai.generate_script("chủ đề", 2, "vi", "science"))
    assert models == ["llama-3.3-70b-versatile", "openai/gpt-oss-120b"]
    assert res["source"] == "groq" and res["model"] == "openai/gpt-oss-120b"
    assert "đã ngừng llama-3.3-70b-versatile" in res["warning"]


def test_groq_failure_falls_back_to_cloudflare(monkeypatch, real_keys):
    monkeypatch.setattr(config, "GROQ_API_KEY", "gsk-test")
    _gemini_overloaded(monkeypatch)

    def handler(req):
        if "groq.com" in str(req.url):
            return httpx.Response(429, text="rate limited")
        return httpx.Response(200, json={"result": {"response": _cf_body(2)}})

    _mock_cf(monkeypatch, handler)
    res = asyncio.run(script_ai.generate_script("chủ đề", 2, "vi", "science"))
    assert res["source"] == "cloudflare"
    assert "Groq AI thất bại" in res["warning"] and "429" in res["warning"]


def test_groq_only_key_is_used_without_gemini(monkeypatch, real_keys):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "GROQ_API_KEY", "gsk-test")
    _mock_cf(monkeypatch, lambda req: _groq_reply(_cf_body(2)))
    assert script_ai.active_engine() == "groq"
    res = asyncio.run(script_ai.generate_script("chủ đề", 2, "en", "history"))
    assert res["source"] == "groq" and "thất bại" not in (res["warning"] or "")


def _parsed(n=3, **over):
    body = _cf_body(n)
    for k, v in over.items():
        body[k] = v
    return script_ai._Script.model_validate(body)


def test_image_prompt_follows_fixed_structure():
    out = script_ai._finalize(_parsed(3), 3, "groq", "Groq")
    assert out["character_sheet"] == SHEET
    p1, p2, p3 = (s["image_prompt"] for s in out["scenes"])
    for k, p in enumerate((p1, p2, p3), start=1):
        assert p.startswith(f"Cinematic vertical 9:16 photo, {SHEET}, action {k} in place {k}, light {k}")
        assert p.endswith(", film grain, shallow depth of field, 8k, hyper-realistic, no text, no watermark, "
                          "sharp focus on face")
    assert "surreal" in p1 and "high-contrast" in p1          # cảnh 1 gây sốc nhất
    assert "cold blue to warm golden" in p3                    # cảnh cuối lạnh -> ấm
    assert "surreal" not in p2 and "warm golden" not in p2


@pytest.mark.parametrize("over, msg", [
    ({"character_sheet": "  "}, "character_sheet"),
    ({"title": ""}, "title"),
])
def test_missing_fields_are_rejected(over, msg):
    with pytest.raises(script_ai.ScriptValidationError, match=msg):
        script_ai._finalize(_parsed(2, **over), 2, "Groq", "Groq")


def test_too_few_scenes_and_duplicate_actions_are_rejected():
    with pytest.raises(script_ai.ScriptValidationError, match="1/3"):
        script_ai._finalize(_parsed(1), 3, "groq", "Groq")
    body = _cf_body(3)
    body["scenes"][2]["action"] = "Action 1 in place 1."
    with pytest.raises(script_ai.ScriptValidationError, match="cảnh 3 lặp lại"):
        script_ai._finalize(script_ai._Script.model_validate(body), 3, "groq", "Groq")


def test_invalid_json_is_retried_up_to_two_times(monkeypatch, real_keys):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "GROQ_API_KEY", "gsk-test")
    replies = ["không phải JSON", json.dumps({"title": "T", "scenes": []})]
    calls = []

    def handler(req):
        calls.append(1)
        if replies:
            return httpx.Response(200, json={"choices": [{"message": {"content": replies.pop(0)}}]})
        return _groq_reply(_cf_body(2))

    _mock_cf(monkeypatch, handler)
    res = asyncio.run(script_ai.generate_script("chủ đề", 2, "vi", "science"))
    assert len(calls) == 3 and res["source"] == "groq"
    assert "đã tự gọi lại" in res["warning"]


def test_gives_up_after_three_invalid_answers(monkeypatch, real_keys):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "GROQ_API_KEY", "gsk-test")
    monkeypatch.setattr(config, "CF_API_TOKEN", "")
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"title": "T"}'}}]})

    _mock_cf(monkeypatch, handler)
    res = asyncio.run(script_ai.generate_script("chủ đề", 2, "vi", "science"))
    assert len(calls) == 3 and res["source"] == "mock"
    assert "sau 3 lần" in res["warning"]


def test_off_length_narration_is_flagged():
    body = _cf_body(1)
    body["scenes"][0]["narration"] = "Quá ngắn."
    out = script_ai._finalize(script_ai._Script.model_validate(body), 1, "groq", "Groq")
    assert "ngoài khoảng 25-35 từ" in out["warning"]


@pytest.mark.parametrize("language", ["vi", "en"])
def test_mock_script_follows_hook_and_length_rules(language):
    res = script_ai.mock_script("chủ đề", 10, language, "mystery")
    first = res["scenes"][0]["narration"].lower()
    for banned in ("chào", "bạn có bao giờ", "have you ever", "welcome"):
        assert banned not in first
    for s in res["scenes"]:
        assert 25 <= len(s["narration"].split()) <= 35, s["narration"]


def test_gemini_all_models_503_raises_overloaded(monkeypatch, real_keys):
    from google import genai

    class Err503(Exception):
        code = 503

    class FakeModels:
        async def generate_content(self, **kw):
            raise Err503("UNAVAILABLE")

    class FakeClient:
        def __init__(self, **kw):
            self.aio = type("A", (), {"models": FakeModels()})()

    monkeypatch.setattr(genai, "Client", FakeClient)
    with pytest.raises(script_ai.GeminiOverloaded):
        asyncio.run(script_ai._gemini_script("x", 2, "vi", "science"))
