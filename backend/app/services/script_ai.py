"""Tạo kịch bản video ngắn (Shorts/TikTok) bằng chuỗi LLM: Groq → Gemini → Cloudflare Workers AI → Mock.

Kết quả chuẩn:
    {
      "title": str,
      "source": "gemini" | "groq" | "cloudflare" | "mock",
      "model": str,               # (không có với mock)
      "first_token_seconds": float,  # (chỉ có với groq)
      "warning": str | None,
      "scenes": [{"scene_number": int, "narration": str, "image_prompt": str}, ...]
    }
"""
import asyncio
import json
import logging
import re
import time
from contextvars import ContextVar

from pydantic import BaseModel, Field

from app.core import config

# id -> (nhãn tiếng Việt, giọng văn cho LLM, phong cách hình ảnh tiếng Anh dùng chung mọi cảnh)
STYLES: dict[str, tuple[str, str, str]] = {
    "storytelling": (
        "Kể chuyện",
        "gripping cinematic storytelling: a character we care about, rising tension, an emotional turn and a payoff",
        "cinematic digital painting, warm golden-hour lighting, soft depth of field, rich storybook colors",
    ),
    "science": (
        "Khoa học",
        "mind-blowing science explainer: start from a counter-intuitive fact, reveal the mechanism step by step "
        "through vivid everyday analogies, scientifically accurate",
        "clean photorealistic 3D render, scientific visualization, cool blue and teal palette, studio lighting",
    ),
    "history": (
        "Lịch sử",
        "documentary-style true story told like a thriller: real people, real stakes, sense of era and place, factual",
        "historical oil painting style, muted earthy tones, dramatic chiaroscuro lighting, period-accurate details",
    ),
    "mystery": (
        "Bí ẩn",
        "suspenseful mystery / horror narration: slow-burn dread, planted clues, unanswered questions, a chilling twist",
        "dark moody cinematic still, low-key lighting, mist and shadows, desaturated teal and amber grading",
    ),
    "motivation": (
        "Truyền cảm hứng",
        "raw, honest motivational story: a painful truth, a struggle, a turning point; punchy rhythm, zero cliches",
        "epic cinematic photography, sunrise backlight, lens flare, vibrant high-contrast colors",
    ),
    "education": (
        "Giáo dục",
        "eye-opening explainer: bust a common misconception, concrete examples from daily life, simple words",
        "flat vector illustration, bright friendly colors, clean shapes, minimal background",
    ),
}

LANGUAGES = {"vi": "Vietnamese", "en": "English"}

# Nguồn của kịch bản tự viết bên ngoài (VD: Claude Web) rồi dán JSON vào app
IMPORT_SOURCE = "import"

# Kiểu kết cho cảnh cuối theo phong cách
_ENDINGS = {
    "mystery": "a TWIST: an unexpected reveal that recontextualizes everything (plant its clue in an earlier scene)",
    "storytelling": "a TWIST or emotional reversal that recontextualizes the story (plant its clue earlier)",
}
_INSIGHT_ENDING = ("a sharp, quotable INSIGHT that hits a nerve and makes viewers want to argue or share their own "
                   "experience in the comments (a twist is also fine if the topic is horror / mystery / fiction)")

SCRIPT_TOTAL_WORDS = 150  # cả kịch bản ngắn khoảng 150 chữ, chia đều cho các cảnh
MIN_SCENE_WORDS = 8  # nhiều cảnh (> 18) thì mỗi cảnh vẫn phải đủ một câu nói


def narration_range(num_scenes: int) -> tuple[int, int]:
    """Khoảng số chữ lời thoại mỗi cảnh (VD: 5 cảnh -> 25-35)."""
    target = max(MIN_SCENE_WORDS, round(SCRIPT_TOTAL_WORDS / num_scenes))
    spread = max(2, round(target / 6))
    return target - spread, target + spread


# Khung cố định của mọi image_prompt (ghép phía server -> luôn đúng cấu trúc, kể cả khi LLM viết lệch)
IMAGE_PROMPT_PREFIX = "Cinematic vertical 9:16 photo, "
IMAGE_PROMPT_SUFFIX = (", film grain, shallow depth of field, 8k, hyper-realistic, no text, no watermark, "
                       "sharp focus on face")
_HOOK_VISUAL = "surreal, extreme high-contrast"
_HOPE_GRADE = "color grade shifting from cold blue to warm golden light, hopeful glow"

SYSTEM_PROMPT = """You are an elite short-form scriptwriter and cinematographer. Your faceless YouTube Shorts /
TikTok videos routinely reach millions of views because they stop the scroll in the first 3 seconds, hold attention
to the final second and make people comment. You write for the EAR (voice-over) and direct every frame.

WORK IN THIS ORDER
STEP 1 — "character_sheet" (English, 25-45 words, written BEFORE any scene): the ONE fixed main character, as a
comma-separated visual description: age, gender, ethnicity, hair (color, length, style), eye color, face details,
exact outfit with colors, one unmistakable distinctive mark (scar, tattoo, accessory...). No actions, no setting,
no lighting. Every image of the video reuses this text verbatim, so it must describe the person completely.
STEP 2 — write the scenes.

NARRATION ("narration")
1. Scene 1 = THE HOOK: open cold with a shocking statement, a psychological paradox or a dramatic in-medias-res
   moment that opens a curiosity loop. The first sentence must hit hard on its own: short, concrete, specific.
   FORBIDDEN in any language: greetings, channel intros, "have you ever wondered", "did you know", "today we will",
   "in this video", "let's explore", "welcome". In Vietnamese this explicitly bans: "Xin chào",
   "Chào mừng các bạn", "Hôm nay chúng ta", "Trong video này", "Có bao giờ bạn tự hỏi", "Bạn có biết",
   "Hãy cùng tìm hiểu", "Bạn đã bao giờ".
2. Middle scenes = ONE continuous story: each scene picks up where the previous one stopped and adds a new turn —
   a reveal, a reversal, higher stakes, a shift in emotion. Everyday words full of images and feeling. Never a dry
   list of facts, never textbook or moralizing phrasing.
3. Last scene = THE PAYOFF: an unexpected twist (horror / mystery / fiction) or a line that hits the heart and makes
   people comment. No "like and subscribe", no "thanks for watching", no recap.
4. EVERY scene respects the words-per-scene range given in the request (count them). SHORT sentences — mostly 4-10 words,
   punchy rhythm. No scene directions, emojis, hashtags or markdown. Never invent fake statistics for real topics.

VISUALS (English) — for each scene give two fields; the app assembles the final image prompt as
"Cinematic vertical 9:16 photo, <character_sheet>, <action>, <lighting>, film grain, shallow depth of field, ..."
- "action": 15-35 words — what the character DOES in THIS scene and WHERE: specific action, facial expression,
  location, props, camera framing — built around a STRONG VISUAL METAPHOR for the narration's meaning (e.g. a face
  cracking like porcelain, a shadow walking away on its own, a clock melting in her hands). Do NOT restate the
  character's looks. NEVER repeat the same action or the same location in two scenes.
- "lighting": 8-20 words — lighting and color palette matching the scene's EMOTION (dread = cold cyan + hard
  shadows, tension = red neon rim light, grief = desaturated blue rain light...).
- Scene 1 must be the most SHOCKING, strangest image of the whole video: surreal, extreme high contrast.
- The last scene's lighting must shift from COLD to WARM tones to leave a feeling of hope.
- Never ask for text, captions, logos or watermarks.

Before answering, silently verify: character_sheet complete; no forbidden opener; every narration
within the requested word range, in short sentences; no two scenes share an action or location;
scene 1 surreal and high-contrast; last scene cold-to-warm."""


def styles_public() -> list[dict]:
    return [{"id": k, "label": v[0]} for k, v in STYLES.items()]


class _Scene(BaseModel):
    scene_number: int
    narration: str = Field(description="Voice-over, short sentences, within the requested word range")
    action: str = Field(description="English: action + location + strong visual metaphor, unique to this scene")
    lighting: str = Field(description="English: lighting and colors matching the scene's emotion")


class _Script(BaseModel):
    title: str
    character_sheet: str = Field(description="English fixed character description written before the scenes")
    scenes: list[_Scene]


class ScriptValidationError(ValueError):
    """LLM trả về JSON sai cấu trúc / thiếu trường -> được phép gọi lại."""


def _scene_map(num_scenes: int) -> str:
    if num_scenes == 1:
        return "- Scene 1: hook AND payoff in one scene."
    if num_scenes == 2:
        return "- Scene 1: the hook.\n- Scene 2: development that lands the payoff."
    return (f"- Scene 1: the hook.\n- Scenes 2-{num_scenes - 1}: the body (escalating turns).\n"
            f"- Scene {num_scenes}: the payoff.")


def _build_prompt(topic: str, num_scenes: int, language: str, style: str) -> str:
    _, tone, visual = STYLES[style]
    lang = LANGUAGES[language]
    low, high = narration_range(num_scenes)
    return f"""Write a viral short-video script about this topic / idea:
\"\"\"{topic}\"\"\"

- First write "character_sheet", then exactly {num_scenes} scenes, numbered 1..{num_scenes}:
{_scene_map(num_scenes)}
- Tone / genre: {tone}.
- Ending type for the last scene: {_ENDINGS.get(style, _INSIGHT_ENDING)}.
- "narration": written in {lang} ONLY, {low}-{high} words per scene, short sentences. Keep the whole script
  short: about {SCRIPT_TOTAL_WORDS} words of narration in total.
- "character_sheet", "action", "lighting": English only. Visual mood reference for the lighting: {visual}.
- "title": a curiosity-gap title in {lang}, under 70 characters, no emojis, no hashtags.
"""


_JSON_SHAPE = (
    '\nReturn ONLY a JSON object of the form {"title": "...", "character_sheet": "...", "scenes": '
    '[{"scene_number": 1, "narration": "...", "action": "...", "lighting": "..."}, ...]} '
    "with no markdown and no extra text."
)


def _clean_part(text: str) -> str:
    return " ".join(text.split()).strip(" ,.;")


def compose_image_prompt(character_sheet: str, action: str, lighting: str) -> str:
    """Cinematic vertical 9:16 photo, <sheet>, <action>, <lighting>, film grain, ... (cấu trúc cố định)."""
    parts = [p for p in (_clean_part(character_sheet), _clean_part(action), _clean_part(lighting)) if p]
    return IMAGE_PROMPT_PREFIX + ", ".join(parts) + IMAGE_PROMPT_SUFFIX


class GeminiOverloaded(RuntimeError):
    """Gemini quá tải / quá giờ / tạm không khả dụng (503, 429, 500...) -> chuyển sang Cloudflare."""


# 404 = model bị gỡ / sai tên (lỗi tức thì, ~0.1s) -> thử model Gemini kế tiếp.
_GEMINI_GONE = 404
# Quá tải / hết quota / lỗi máy chủ -> bỏ qua MỌI model Gemini còn lại, chuyển ngay sang Cloudflare.
# (Các model Gemini dùng chung hạ tầng: model chính đã 503 thì model dự phòng thường cũng 503, chỉ làm chờ thêm.)
_GEMINI_TRANSIENT = (429, 500, 502, 503, 504)


# ------------------------------------------------------------------ Log ---
# Mỗi lần tạo kịch bản ghi 1 dòng: model nào viết, mất bao giây, model nào bị bỏ qua và vì sao.
log = logging.getLogger("autovideo.script")
if not log.handlers:
    log.setLevel(logging.INFO)
    log.propagate = False
    _console = logging.StreamHandler()
    _console.setFormatter(logging.Formatter("[script] %(message)s"))
    log.addHandler(_console)
    if config.SCRIPT_LOG_FILE:
        try:
            _path = config.BASE_DIR / config.SCRIPT_LOG_FILE  # đường dẫn tương đối tính từ backend/
            _path.parent.mkdir(parents=True, exist_ok=True)
            _file = logging.FileHandler(_path, encoding="utf-8")
            _file.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S"))
            log.addHandler(_file)
        except OSError as e:  # thư mục chỉ đọc... -> vẫn còn log ra console
            print(f"[script] không ghi được {config.SCRIPT_LOG_FILE}: {e!r}")

# Danh sách model bị bỏ qua trong lần tạo hiện tại: [(model, lý do, số giây đã chờ)]
_skipped: ContextVar[list | None] = ContextVar("script_skipped", default=None)


def _skip(model: str, reason: str, started: float) -> None:
    trace = _skipped.get()
    if trace is not None:
        trace.append((model, reason, time.monotonic() - started))


def _norm_text(t: str) -> str:
    return re.sub(r"[^\w ]", "", " ".join(t.lower().split()))


def _finalize(parsed: _Script, num_scenes: int, source: str, label: str) -> dict:
    """Kiểm tra JSON của LLM; thiếu trường / thiếu cảnh / trùng hành động -> ScriptValidationError (gọi lại)."""
    title, sheet = parsed.title.strip().strip('"'), _clean_part(parsed.character_sheet)
    missing = [name for name, v in (("title", title), ("character_sheet", sheet)) if not v]
    if missing:
        raise ScriptValidationError(f"{label} thiếu trường {', '.join(missing)}")
    raw = parsed.scenes[:num_scenes]
    if len(raw) < num_scenes:
        raise ScriptValidationError(f"{label} chỉ trả về {len(raw)}/{num_scenes} cảnh")
    for k, sc in enumerate(raw, start=1):
        empty = [f for f in ("narration", "action", "lighting") if not getattr(sc, f).strip()]
        if empty:
            raise ScriptValidationError(f"{label}: cảnh {k} thiếu {', '.join(empty)}")
    actions = [_norm_text(sc.action) for sc in raw]
    dup = next((k + 1 for k, a in enumerate(actions) if a in actions[:k]), None)
    if dup:
        raise ScriptValidationError(f"{label}: cảnh {dup} lặp lại hành động/bối cảnh của cảnh trước")

    scenes = []
    for k, sc in enumerate(raw, start=1):
        action, lighting = _clean_part(sc.action), _clean_part(sc.lighting)
        if k == 1 and not re.search(r"surreal|high[- ]contrast", f"{action} {lighting}", re.I):
            lighting = f"{lighting}, {_HOOK_VISUAL}"  # cảnh 1: hình ảnh gây sốc nhất
        if k == num_scenes and num_scenes > 1 and not re.search(r"cold.{0,40}warm", lighting, re.I):
            lighting = f"{lighting}, {_HOPE_GRADE}"  # cảnh cuối: lạnh -> ấm, cảm giác hy vọng
        scenes.append({"scene_number": k, "narration": " ".join(sc.narration.split()),
                       "image_prompt": compose_image_prompt(sheet, action, lighting)})
    low, high = narration_range(num_scenes)
    off = [str(sc["scene_number"]) for sc in scenes
           if not low - 3 <= len(sc["narration"].split()) <= high + 5]
    warning = (f"Lời thoại cảnh {', '.join(off)} ngoài khoảng {low}-{high} từ"
               if off else None)
    return {"title": title, "character_sheet": sheet, "scenes": scenes, "source": source, "warning": warning}


def _join_warning(*parts: str | None) -> str | None:
    parts = [p for p in parts if p]
    return " · ".join(parts) if parts else None


async def _gemini_script(topic: str, num_scenes: int, language: str, style: str) -> dict:
    from google import genai
    from google.genai import types

    # attempts=1: SDK không tự gọi lại khi 503/429 (kể cả lỗi kết nối) -> chuyển nhà cung cấp ngay
    client = genai.Client(api_key=config.GEMINI_API_KEY,
                          http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1)))
    models = list(dict.fromkeys([config.GEMINI_TEXT_MODEL, *config.GEMINI_TEXT_FALLBACKS]))
    errors = []
    for model in models:
        started = time.monotonic()
        try:
            res = await asyncio.wait_for(client.aio.models.generate_content(
                model=model,
                contents=_build_prompt(topic, num_scenes, language, style),
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    response_mime_type="application/json",
                    response_schema=_Script,
                    temperature=0.9,
                ),
            ), config.GEMINI_TIMEOUT_SECONDS)
            break
        except asyncio.TimeoutError:  # phản hồi quá chậm -> coi như quá tải, bỏ qua các model Gemini còn lại
            reason = f"quá {config.GEMINI_TIMEOUT_SECONDS}s"
            errors.append(f"{model}: {reason}")
            _skip(model, reason, started)
            raise GeminiOverloaded("Gemini quá tải (" + "; ".join(errors) + ")") from None
        except Exception as e:
            code = getattr(e, "code", None)
            reason = f"HTTP {code}" if code else e.__class__.__name__
            errors.append(f"{model}: {reason}")
            _skip(model, reason, started)
            if code == _GEMINI_GONE:  # model bị gỡ / sai tên -> thử model Gemini kế tiếp
                continue
            if code in _GEMINI_TRANSIENT:  # 503 / 429 / 5xx -> không thử model Gemini khác, sang Cloudflare luôn
                raise GeminiOverloaded("Gemini quá tải (" + "; ".join(errors) + ")") from None
            raise
    else:
        raise GeminiOverloaded("Không model Gemini nào khả dụng (" + "; ".join(errors) + ")")
    parsed = res.parsed if isinstance(res.parsed, _Script) else _Script.model_validate(_extract_json(res.text or "", "Gemini"))
    out = _finalize(parsed, num_scenes, "gemini", "Gemini")
    note = f"Đã dùng model dự phòng {model} ({'; '.join(errors)})" if errors else None
    out["warning"] = _join_warning(out["warning"], note)
    out["model"] = model
    return out


# ---------------------------------------------------- JSON helpers ---


def _extract_json(text: str, label: str = "LLM") -> dict:
    """Lấy object JSON từ câu trả lời của LLM (chịu được ```json ... ``` hoặc chữ thừa xung quanh)."""
    text = text.strip()
    try:
        return json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ScriptValidationError(f"{label} không trả về JSON hợp lệ") from None
        try:
            return json.loads(text[start:end + 1])
        except ValueError as e:
            raise ScriptValidationError(f"{label} trả về JSON lỗi cú pháp ({e})") from None


# ------------------------------------------------------------------- Groq ---

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def _groq_model_gone(resp) -> bool:
    """Model bị Groq gỡ / ngừng cung cấp -> thử model dự phòng kế tiếp."""
    return resp.status_code == 404 or (resp.status_code == 400 and "decommission" in resp.text)


# Định dạng theo dòng thay cho JSON: tên trường JSON lặp lại ở mỗi cảnh tốn quá nhiều token so với trần 400.
GROQ_SYSTEM_PROMPT = """You write viral faceless YouTube Shorts / TikTok voice-over scripts.
- Scene 1 is a shocking hook. FORBIDDEN: greetings, channel intros, "did you know", "have you ever wondered",
  "Xin chào", "Chào mừng các bạn", "Hôm nay chúng ta", "Trong video này", "Bạn có biết", "Có bao giờ bạn tự hỏi".
- Then ONE continuous story: each scene adds a new turn. Short spoken sentences, everyday words, no dry lists.
- The last scene is a twist or a sharp insight. No recap, no "like and subscribe". Never invent statistics.
- Every scene shows a DIFFERENT action and place, as a strong visual metaphor. Scene 1 is the most surreal image;
  the last scene's light goes from cold to warm.
Answer in EXACTLY this plain-text format (no markdown, no extra text, one line per scene):
TITLE: <title>
CHARACTER: <the fixed main character in ENGLISH: age, hair, outfit, one distinctive mark; 12-18 words>
1 | <narration> | <ENGLISH: action and place> | <ENGLISH: light and colors>
2 | ..."""


def _groq_prompt(topic: str, num_scenes: int, language: str, style: str) -> str:
    _, tone, _ = STYLES[style]
    low, high = narration_range(num_scenes)
    action = "6-10" if num_scenes <= 6 else "4-6"
    sentences = max(1, round((low + high) / 20))  # nêu số câu: chỉ nêu số chữ thì model hay viết ngắn một nửa
    return f"""Topic / idea: \"\"\"{topic}\"\"\"
Tone: {tone}.
Exactly {num_scenes} scenes. Title (under 70 characters) and narration in {LANGUAGES[language]} ONLY.
The WHOLE script is short: about {SCRIPT_TOTAL_WORDS} words of narration in total, {low}-{high} words per scene.
Action: {action} words. Light: 2-4 words. Be compact and always finish scene {num_scenes}.
LENGTH IS CRITICAL: each narration has {sentences} full sentence(s) of 8-12 words, never fewer than {low} words.
A shorter narration is a failure."""


def _parse_lines(text: str) -> _Script:
    """Đọc định dạng TITLE / CHARACTER / "n | lời thoại | hành động | ánh sáng"; dòng cụt thì bỏ qua."""
    title = sheet = ""
    scenes = []
    for line in text.splitlines():
        line = line.strip().strip("*").strip()
        head, _, rest = line.partition(":")
        if head.strip().upper() == "TITLE":
            title = rest.strip()
        elif head.strip().upper() == "CHARACTER":
            sheet = rest.strip()
        else:
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) == 4 and cells[0].rstrip(".").isdigit():
                scenes.append(_Scene(scene_number=int(cells[0].rstrip(".")), narration=cells[1],
                                     action=cells[2], lighting=cells[3]))
    return _Script(title=title, character_sheet=sheet, scenes=scenes)


async def _groq_stream(client, payload: dict, headers: dict) -> tuple[object, str, str | None, float | None]:
    """Gọi Groq ở chế độ streaming. Trả về (response, nội dung, finish_reason, giây tới token đầu tiên)."""
    started = time.monotonic()
    text, finish, first = [], None, None
    async with client.stream("POST", GROQ_URL, json=payload, headers=headers) as resp:
        if resp.status_code != 200:
            await resp.aread()
            return resp, "", None, None
        async for line in resp.aiter_lines():
            data = line.removeprefix("data:").strip()
            if not line.startswith("data:") or data == "[DONE]":
                continue
            event = json.loads(data)
            if event.get("error"):  # lỗi xảy ra giữa chừng, khi HTTP 200 đã gửi đi rồi
                raise RuntimeError(f"Groq lỗi khi đang stream: {str(event['error'])[:160]}")
            for choice in event.get("choices") or []:
                piece = (choice.get("delta") or {}).get("content")
                if piece:
                    if first is None:
                        first = time.monotonic() - started
                    text.append(piece)
                finish = choice.get("finish_reason") or finish
    return resp, "".join(text), finish, first


async def _groq_script(topic: str, num_scenes: int, language: str, style: str) -> dict:
    """Sinh kịch bản trên Groq (API tương thích OpenAI): streaming, tối đa GROQ_MAX_TOKENS token."""
    import httpx

    messages = [
        {"role": "system", "content": GROQ_SYSTEM_PROMPT},
        {"role": "user", "content": _groq_prompt(topic, num_scenes, language, style)},
    ]
    headers = {"Authorization": f"Bearer {config.GROQ_API_KEY}"}
    models = list(dict.fromkeys([config.GROQ_TEXT_MODEL, *config.GROQ_TEXT_FALLBACKS]))
    gone = []
    async with httpx.AsyncClient(timeout=config.GROQ_TIMEOUT_SECONDS) as client:
        for model in models:
            started = time.monotonic()
            payload = {
                "model": model,
                "messages": messages,
                "temperature": 0.7,
                "max_completion_tokens": config.GROQ_MAX_TOKENS,
                "stream": True,
            }
            # Token suy luận cũng tính vào trần -> tắt (Qwen) hoặc để mức thấp nhất (gpt-oss)
            if model.startswith("qwen/"):
                payload["reasoning_effort"] = "none"
            elif model.startswith("openai/gpt-oss"):
                payload["reasoning_effort"] = "low"
            try:  # giới hạn TỔNG thời gian: timeout của httpx chỉ tính giữa hai lần nhận dữ liệu
                resp, content, finish, first = await asyncio.wait_for(
                    _groq_stream(client, payload, headers), config.GROQ_TIMEOUT_SECONDS)
            except asyncio.TimeoutError:
                raise RuntimeError(f"Groq: quá {config.GROQ_TIMEOUT_SECONDS}s") from None
            if _groq_model_gone(resp):
                gone.append(model)
                _skip(model, f"đã bị Groq ngừng (HTTP {resp.status_code})", started)
                continue
            break
        else:
            raise RuntimeError(f"Groq: không model nào khả dụng ({', '.join(gone)}) — kiểm tra GROQ_TEXT_MODEL")
    if resp.status_code == 401:
        raise RuntimeError("Groq: GROQ_API_KEY không hợp lệ (HTTP 401)")
    if resp.status_code == 429:
        raise RuntimeError("Groq: vượt giới hạn tốc độ / quota miễn phí (HTTP 429)")
    if resp.status_code != 200:
        raise RuntimeError(f"Groq HTTP {resp.status_code}: {resp.text[:160]}")
    parsed = _parse_lines(content)
    if finish == "length" and len(parsed.scenes) < num_scenes:
        # RuntimeError (không phải lỗi định dạng): không gọi lại Groq cho tốn hạn mức token/phút, sang Gemini luôn
        raise RuntimeError(f"Groq chạm trần {config.GROQ_MAX_TOKENS} token, mới xong "
                           f"{len(parsed.scenes)}/{num_scenes} cảnh")
    out = _finalize(parsed, num_scenes, "groq", "Groq")
    out["model"] = model
    out["first_token_seconds"] = round(first, 2) if first is not None else None
    if gone:
        out["warning"] = _join_warning(f"Groq đã ngừng {', '.join(gone)} → dùng {model}", out["warning"])
    return out


# ------------------------------------------------- Cloudflare Workers AI ---


async def _cloudflare_script(topic: str, num_scenes: int, language: str, style: str) -> dict:
    """Sinh kịch bản bằng Llama 3.3 70B trên Cloudflare Workers AI (JSON mode)."""
    import httpx

    model = config.CF_TEXT_MODEL
    url = f"https://api.cloudflare.com/client/v4/accounts/{config.CF_ACCOUNT_ID}/ai/run/{model}"
    headers = {"Authorization": f"Bearer {config.CF_API_TOKEN}"}
    schema = {  # schema phẳng (không $ref) cho JSON mode của Workers AI
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "character_sheet": {"type": "string"},
            "scenes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "scene_number": {"type": "integer"},
                        "narration": {"type": "string"},
                        "action": {"type": "string"},
                        "lighting": {"type": "string"},
                    },
                    "required": ["scene_number", "narration", "action", "lighting"],
                },
            },
        },
        "required": ["title", "character_sheet", "scenes"],
    }
    payload = {
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT + "\nAlways answer with valid JSON only."},
            {"role": "user", "content": _build_prompt(topic, num_scenes, language, style) + _JSON_SHAPE},
        ],
        "response_format": {"type": "json_schema", "json_schema": schema},
        "max_tokens": min(8192, 500 + 300 * num_scenes),
        "temperature": 0.8,
    }
    async with httpx.AsyncClient(timeout=config.CF_TIMEOUT_SECONDS) as client:
        resp = await client.post(url, json=payload, headers=headers)
    if resp.status_code in (401, 403):
        raise RuntimeError(f"Cloudflare: CF_API_TOKEN / CF_ACCOUNT_ID không hợp lệ hoặc thiếu quyền Workers AI "
                           f"(HTTP {resp.status_code})")
    if resp.status_code != 200:
        raise RuntimeError(f"Cloudflare HTTP {resp.status_code}: {resp.text[:160]}")
    result = (resp.json().get("result") or {}).get("response")
    # JSON mode có thể trả về object đã parse sẵn hoặc chuỗi JSON
    data = result if isinstance(result, dict) else _extract_json(str(result or ""), "Cloudflare")
    out = _finalize(_Script.model_validate(data), num_scenes, "cloudflare", "Cloudflare")
    out["model"] = model
    return out


# ------------------------------------------------------------------- Mock ---

_MOCK_VI = {
    "hook": "Thứ bạn tưởng mình hiểu rõ nhất về {topic} lại chính là điều sai lầm nhất. Và sự thật phía sau "
            "khiến cả những người trong cuộc cũng phải lặng im.",
    "middle": [
        "Mọi chuyện bắt đầu từ một chi tiết nhỏ đến mức chẳng ai để ý. Nhưng chính chi tiết ấy đã âm thầm đẩy "
        "{topic} đi theo một hướng không ai lường trước.",
        "Lúc đầu, mọi thứ trông hoàn toàn bình thường. Rồi từng dấu vết lạ bắt đầu xuất hiện, rời rạc và khó hiểu, "
        "như những mảnh ghép bị ai đó cố tình giấu đi.",
        "Và rồi biến cố ập đến. Những gì người ta tin tưởng suốt nhiều năm bỗng lung lay, buộc tất cả phải nhìn lại "
        "{topic} bằng một đôi mắt hoàn toàn khác.",
        "Giữa lúc tưởng như bế tắc, một ý tưởng liều lĩnh xuất hiện. Không ai tin nó sẽ thành công, nhưng đó lại là "
        "cánh cửa duy nhất vẫn còn hé mở.",
        "Nhìn kỹ hơn một chút, bạn sẽ thấy đằng sau vẻ ngoài quen thuộc là cả một cỗ máy tinh vi, nơi mỗi bánh răng "
        "nhỏ đều giữ một bí mật riêng.",
        "Những con người đứng sau câu chuyện này hiếm khi được nhắc tên. Họ làm việc lặng lẽ, chấp nhận hy sinh, để lại "
        "dấu vết mà rất lâu sau mới có người nhận ra.",
        "Có một sự thật ít ai dám nói ra: thứ quyết định kết cục không phải những điều lớn lao, mà là những lựa chọn "
        "nhỏ bé tưởng như vô nghĩa.",
        "Từ đó, sức ảnh hưởng của {topic} lan rộng như vết dầu loang, len lỏi vào cuộc sống của hàng triệu người mà "
        "chính họ cũng không hề hay biết.",
    ],
    "climax": "Rồi khoảnh khắc quyết định đến, nhanh và lạnh như một nhát cắt. Mọi mảnh ghép rời rạc bỗng khớp lại, "
              "và bức tranh hiện ra khác xa những gì ta từng nghĩ.",
    "outro": "Hóa ra điều đáng sợ nhất về {topic} chưa bao giờ là những gì ta đã biết, mà là những gì ta vẫn đang tin. "
             "Còn bạn, bạn đang tin vào điều gì?",
    "title": "Sự thật không ai kể về {topic}",
}

_MOCK_EN = {
    "hook": "The one thing you are sure you understand about {topic} is exactly what you got wrong. And the truth "
            "behind it silenced even the people who were there.",
    "middle": [
        "It all started with a detail so small that nobody noticed it. Yet that tiny detail quietly pushed {topic} "
        "in a direction no one saw coming.",
        "At first everything looked perfectly normal. Then strange traces began to appear at night, scattered and confusing, "
        "like puzzle pieces someone had deliberately hidden away from us.",
        "Then the blow landed. Everything people had trusted for years started to crack, forcing them to see {topic} "
        "through completely different, frightened eyes. Nothing felt safe anymore.",
        "Just when it all seemed hopeless, a reckless idea appeared. Nobody believed it could work, but it was the "
        "only door still left open in the dark.",
        "Look a little closer and you will see that behind the familiar surface hides an intricate machine, where "
        "every tiny gear keeps a secret of its own.",
        "The people behind this story are rarely named. They worked in silence, made real sacrifices, and left marks "
        "that took years for anyone to notice.",
        "Here is the truth few dare to say out loud: the ending is never decided by the big moments, but by tiny "
        "choices that seemed meaningless.",
        "From there, the influence of {topic} spread like oil on water, seeping into the lives of millions of people "
        "who never even noticed.",
    ],
    "climax": "Then the decisive moment hit, fast and cold like a blade. Every scattered piece suddenly clicked into "
              "place, and the picture looked nothing like we imagined.",
    "outro": "The scariest thing about {topic} was never what we already know, it is what we still choose to believe. "
             "So tell me, what do you believe?",
    "title": "The Truth Nobody Tells You About {topic}",
}

_MOCK_SHEET = ("27-year-old Vietnamese woman, shoulder-length black hair with a white streak, dark brown eyes, "
               "thin scar on left eyebrow, olive green field jacket over a black turtleneck, silver compass pendant")

# (action, lighting) — mỗi cảnh một hành động + bối cảnh khác nhau
_MOCK_VISUALS = [
    ("standing in a flooded library as hundreds of open books float upward around her like birds, "
     "staring straight into camera in shock, low-angle wide shot", "harsh white top light, deep black shadows"),
    ("kneeling on a cracked desert road, brushing sand off a tiny glowing door buried in the ground, close-up",
     "dusty amber side light, long shadows"),
    ("walking through a narrow night market where every lantern turns its face to watch her, tracking shot",
     "red neon rim light, tense magenta haze"),
    ("pressing her palm against a frozen window while her reflection moves a second too late, medium close-up",
     "cold cyan moonlight, frost glow"),
    ("climbing a spiral staircase that dissolves into paper behind each step, over-the-shoulder shot",
     "flickering candle light, warm orange against blue darkness"),
    ("holding a cracked hourglass in a silent subway car full of empty coats, extreme close-up on her eyes",
     "sickly green fluorescent light, hard contrast"),
    ("standing on a rooftop in heavy rain, letting go of a red string tied to a kite shaped like a heart, wide shot",
     "desaturated blue rain light, soft grief"),
    ("running across a bridge of floating lanterns above a dark river, side tracking shot",
     "golden lantern glow, deep navy shadows"),
    ("facing a giant mirror in an abandoned theater where her reflection finally smiles back, low-angle shot",
     "single spotlight, dramatic chiaroscuro"),
    ("sitting at the edge of a cliff at dawn, opening the compass pendant as light pours out of it, wide shot",
     "cold blue night melting into warm sunrise gold"),
]


def mock_script(topic: str, num_scenes: int, language: str, style: str) -> dict:
    t = _MOCK_VI if language == "vi" else _MOCK_EN
    n = max(1, num_scenes)
    scenes = []
    for i in range(1, n + 1):
        if i == 1:
            text, vis = t["hook"], _MOCK_VISUALS[0]
        elif i == n:
            text, vis = t["outro"], _MOCK_VISUALS[-1]
        elif i == n - 1 and n >= 4:
            text, vis = t["climax"], _MOCK_VISUALS[-2]
        else:
            k = (i - 2) % len(t["middle"])
            text, vis = t["middle"][k], _MOCK_VISUALS[1 + k % (len(_MOCK_VISUALS) - 3)]
        action, lighting = vis
        if i == 1:
            lighting = f"{lighting}, {_HOOK_VISUAL}"
        scenes.append({
            "scene_number": i,
            "narration": text.format(topic=topic),
            "image_prompt": compose_image_prompt(_MOCK_SHEET, action, lighting),
        })
    return {"title": t["title"].format(topic=topic), "character_sheet": _MOCK_SHEET, "scenes": scenes,
            "source": "mock", "warning": None}


# ------------------------------------------------------------------- API ---


def _providers() -> list[tuple[str, str, object]]:
    """Các nhà cung cấp LLM đã cấu hình, theo thứ tự ưu tiên: (source, nhãn, hàm sinh)."""
    out = []
    if config.GROQ_API_KEY:
        out.append(("groq", "Groq AI", _groq_script))
    if config.GEMINI_API_KEY:
        out.append(("gemini", "Gemini", _gemini_script))
    if config.CF_ACCOUNT_ID and config.CF_API_TOKEN:
        out.append(("cloudflare", "Cloudflare Workers AI", _cloudflare_script))
    return out


def active_engine() -> str:
    """Nguồn sẽ được thử đầu tiên (hiển thị trên giao diện)."""
    if config.APP_MODE == "mock":
        return "mock"
    providers = _providers()
    return providers[0][0] if providers else "mock"


def _missing_hint() -> str | None:
    missing = [name for name, ok in (
        ("GROQ_API_KEY", config.GROQ_API_KEY),
        ("GEMINI_API_KEY", config.GEMINI_API_KEY),
        ("CF_ACCOUNT_ID / CF_API_TOKEN", config.CF_ACCOUNT_ID and config.CF_API_TOKEN),
    ) if not ok]
    return f"chưa cấu hình {', '.join(missing)}" if missing else None


VALIDATION_RETRIES = 2  # JSON lỗi / thiếu trường -> gọi lại tối đa 2 lần (tổng 3 lần) rồi mới sang nguồn kế tiếp


async def _with_retries(generate, label: str, topic: str, num_scenes: int, language: str, style: str) -> dict:
    errors = []
    for attempt in range(1, VALIDATION_RETRIES + 2):
        started = time.monotonic()
        try:
            res = await generate(topic, num_scenes, language, style)
        except ValueError as e:  # gồm ScriptValidationError, lỗi parse JSON, lỗi schema của pydantic
            errors.append(str(e).splitlines()[0][:140])
            _skip(f"{label} (lần {attempt})", f"kết quả không hợp lệ: {errors[-1]}", started)
            continue
        if errors:
            res["warning"] = _join_warning(
                f"{label} trả về kết quả không hợp lệ {len(errors)} lần, đã tự gọi lại ({errors[-1]})", res["warning"])
        return res
    raise ScriptValidationError(f"Kết quả không hợp lệ sau {len(errors)} lần gọi: {errors[-1]}")


async def generate_script(topic: str, num_scenes: int, language: str, style: str) -> dict:
    trace = []
    token = _skipped.set(trace)
    started = time.monotonic()
    res = None
    try:
        res = await _generate_script(topic, num_scenes, language, style)
        return res
    finally:
        _skipped.reset(token)
        _log_run(topic, num_scenes, res, trace, time.monotonic() - started)


def _log_run(topic: str, num_scenes: int, res: dict | None, trace: list, elapsed: float) -> None:
    skipped = "; ".join(f"{m} ({why}, {t:.1f}s)" for m, why, t in trace) or "không"
    writer = f"{res['source']}/{res.get('model', 'mock')}" if res else "THẤT BẠI"
    if res and res.get("first_token_seconds") is not None:
        writer += f" (token đầu {res['first_token_seconds']:.2f}s)"
    log.info('%.2fs | viết bởi: %s | bỏ qua: %s | %d cảnh | "%s"', elapsed, writer, skipped, num_scenes, topic[:60])


async def _generate_script(topic: str, num_scenes: int, language: str, style: str) -> dict:
    topic = " ".join(topic.split())
    if style not in STYLES:
        style = "storytelling"
    if language not in LANGUAGES:
        language = "vi"
    providers = [] if config.APP_MODE == "mock" else _providers()
    if not providers:
        res = mock_script(topic, num_scenes, language, style)
        res["warning"] = ("Chưa có GROQ_API_KEY / GEMINI_API_KEY / CF_API_TOKEN trong .env → đang dùng kịch bản "
                          "MẪU (Mock).")
        return res

    # Chuỗi dự phòng: Groq -> Gemini -> Cloudflare; nhà cung cấp nào lỗi / quá tải thì chuyển sang cái kế tiếp
    failures = []
    for source, label, generate in providers:
        started = time.monotonic()
        try:
            res = await _with_retries(generate, label, topic, num_scenes, language, style)
        except Exception as e:
            reason = "quá tải" if isinstance(e, GeminiOverloaded) else "thất bại"
            failures.append(f"{label} {reason} ({str(e)[:160]})")
            if not isinstance(e, (GeminiOverloaded, ScriptValidationError)):  # lỗi chưa ghi theo từng model
                _skip(source, str(e)[:160], started)
            continue
        if failures:
            res["warning"] = _join_warning(
                f"{'; '.join(failures)} → đã sinh kịch bản bằng {label} ({res['model']})", res["warning"])
        return res

    fail = "; ".join([*failures, _missing_hint() or ""]).strip("; ")
    if config.APP_MODE == "real":
        raise RuntimeError(fail)
    res = mock_script(topic, num_scenes, language, style)
    res["warning"] = f"{fail} → dùng kịch bản MẪU (Mock)."
    return res
