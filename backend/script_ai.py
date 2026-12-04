"""Tạo kịch bản video bằng Google Gemini (hoặc Mock khi chưa có GEMINI_API_KEY).

Kết quả chuẩn:
    {
      "title": str,
      "source": "gemini" | "mock",
      "warning": str | None,
      "scenes": [{"scene_number": int, "narration": str, "image_prompt": str}, ...]
    }
"""
import json

from pydantic import BaseModel

import config

# id -> (nhãn tiếng Việt, mô tả giọng văn cho LLM, phong cách hình ảnh tiếng Anh dùng chung mọi cảnh)
STYLES: dict[str, tuple[str, str, str]] = {
    "storytelling": (
        "Kể chuyện",
        "warm, engaging storytelling with a clear beginning, rising tension and a satisfying ending",
        "cinematic digital painting, warm golden-hour lighting, soft depth of field, rich storybook colors",
    ),
    "science": (
        "Khoa học",
        "clear, curious and accurate science explainer that builds understanding step by step",
        "clean photorealistic 3D render, scientific visualization, cool blue and teal palette, studio lighting",
    ),
    "history": (
        "Lịch sử",
        "documentary-style historical narration, vivid but factual, with a sense of era and place",
        "historical oil painting style, muted earthy tones, dramatic chiaroscuro lighting, period-accurate details",
    ),
    "mystery": (
        "Bí ẩn",
        "suspenseful mystery narration that raises questions and slowly reveals clues",
        "dark moody cinematic still, low-key lighting, mist and shadows, desaturated teal and amber grading",
    ),
    "motivation": (
        "Truyền cảm hứng",
        "uplifting motivational voice-over with short, powerful sentences",
        "epic cinematic photography, sunrise backlight, lens flare, vibrant high-contrast colors",
    ),
    "education": (
        "Giáo dục",
        "friendly educational explainer for a general audience, simple words and concrete examples",
        "flat vector illustration, bright friendly colors, clean shapes, minimal background",
    ),
}

LANGUAGES = {"vi": "Vietnamese", "en": "English"}


def styles_public() -> list[dict]:
    return [{"id": k, "label": v[0]} for k, v in STYLES.items()]


# ----------------------------------------------------------------- Gemini ---


class _Scene(BaseModel):
    scene_number: int
    narration: str
    image_prompt: str


class _Script(BaseModel):
    title: str
    scenes: list[_Scene]


def _build_prompt(topic: str, num_scenes: int, language: str, style: str) -> str:
    _, tone, visual = STYLES[style]
    lang = LANGUAGES[language]
    return f"""You are a professional scriptwriter for short faceless YouTube/TikTok videos.

Write a video script about this topic/idea:
\"\"\"{topic}\"\"\"

Requirements:
- Exactly {num_scenes} scenes, numbered 1..{num_scenes}, forming one coherent narrative arc
  (hook in scene 1, development, a strong conclusion / call-to-action in the last scene).
- Tone: {tone}.
- "narration": the voice-over read aloud for that scene, written in {lang} ONLY,
  natural spoken language, 1-3 sentences (about 20-45 words). No scene directions, no emojis, no markdown.
- "image_prompt": ALWAYS in English, a detailed text-to-image prompt (30-60 words) describing the subject,
  setting, composition and camera shot that illustrates that narration.
  Keep characters, era and color palette consistent across all scenes and END every image_prompt with exactly
  this shared style suffix: "{visual}". Never ask for text, captions, logos or watermarks inside the image.
- "title": a catchy video title in {lang}.
"""


async def _gemini_script(topic: str, num_scenes: int, language: str, style: str) -> dict:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=config.GEMINI_API_KEY)
    models = list(dict.fromkeys([config.GEMINI_TEXT_MODEL, *config.GEMINI_TEXT_FALLBACKS]))
    errors = []
    for model in models:
        try:
            res = await client.aio.models.generate_content(
                model=model,
                contents=_build_prompt(topic, num_scenes, language, style),
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=_Script,
                    temperature=0.9,
                ),
            )
            break
        except Exception as e:  # 404 model ngừng / 503 quá tải / 429 hết quota -> thử model kế tiếp
            code = getattr(e, "code", None)
            errors.append(f"{model}: {code or e.__class__.__name__}")
            if code not in (404, 429, 500, 503):
                raise
    else:
        raise RuntimeError("Không model Gemini nào khả dụng (" + "; ".join(errors) + ")")
    parsed = res.parsed if isinstance(res.parsed, _Script) else _Script.model_validate(json.loads(res.text))
    scenes = [
        {"scene_number": i, "narration": s.narration.strip(), "image_prompt": s.image_prompt.strip()}
        for i, s in enumerate(parsed.scenes[:num_scenes], start=1)
        if s.narration.strip()
    ]
    if not scenes:
        raise ValueError("Gemini trả về kịch bản rỗng")
    warning = None
    if len(scenes) < num_scenes:
        warning = f"Gemini chỉ trả về {len(scenes)}/{num_scenes} cảnh"
    if errors:
        note = f"Đã dùng model dự phòng {model} ({'; '.join(errors)})"
        warning = f"{warning} · {note}" if warning else note
    return {"title": parsed.title.strip(), "scenes": scenes, "source": "gemini", "warning": warning, "model": model}


# ------------------------------------------------------------------- Mock ---

_MOCK_VI = {
    "hook": "Bạn có bao giờ tự hỏi điều gì thực sự ẩn sau {topic}? Câu trả lời có thể sẽ khiến bạn bất ngờ.",
    "middle": [
        "Mọi chuyện bắt đầu từ những điều rất giản dị. Ít ai ngờ rằng {topic} lại có khởi đầu khiêm tốn đến vậy.",
        "Theo thời gian, những chi tiết đầu tiên dần hé lộ. Mỗi bước tiến đều mở ra một góc nhìn mới về {topic}.",
        "Nhưng con đường ấy không hề bằng phẳng. Những thử thách lớn đã xuất hiện và buộc mọi thứ phải thay đổi.",
        "Chính trong khó khăn, những ý tưởng táo bạo nhất ra đời. Đây là lúc {topic} bước sang một trang mới.",
        "Hãy nhìn kỹ hơn một chút. Đằng sau bề ngoài quen thuộc là cả một hệ thống tinh vi và đầy bất ngờ.",
        "Nhiều người đã góp sức, âm thầm nhưng bền bỉ. Mỗi người để lại một dấu ấn riêng trong câu chuyện này.",
        "Có một sự thật ít ai biết: những chi tiết nhỏ nhất lại thường quyết định kết quả lớn nhất.",
        "Từ đó, ảnh hưởng của {topic} lan rộng, chạm đến đời sống của hàng triệu người.",
    ],
    "climax": "Và rồi khoảnh khắc quyết định đã đến, thay đổi hoàn toàn cách chúng ta nhìn nhận về {topic}.",
    "outro": "Câu chuyện về {topic} vẫn đang tiếp diễn. Nếu thấy hay, hãy theo dõi kênh để khám phá thêm nhé!",
    "title": "Bí mật đằng sau {topic}",
}

_MOCK_EN = {
    "hook": "Have you ever wondered what really lies behind {topic}? The answer might surprise you.",
    "middle": [
        "It all started with something surprisingly simple. Few people realize how humble the beginnings of {topic} were.",
        "Over time, the first clues began to appear. Every step forward revealed a new side of {topic}.",
        "But the road was never smooth. Huge challenges appeared and forced everything to change.",
        "In the middle of those struggles, the boldest ideas were born. This is where {topic} turned a new page.",
        "Look a little closer. Behind the familiar surface hides an intricate and surprising system.",
        "Many people contributed, quietly but persistently. Each of them left a unique mark on this story.",
        "Here is a fact few people know: the smallest details often decide the biggest outcomes.",
        "From there, the influence of {topic} spread far and wide, touching millions of lives.",
    ],
    "climax": "Then the decisive moment arrived, completely changing the way we see {topic}.",
    "outro": "The story of {topic} is still being written. If you enjoyed this, follow for more discoveries!",
    "title": "The Secret Behind {topic}",
}

_MOCK_SHOTS = [
    "Wide establishing shot introducing the world of",
    "Close-up detail shot revealing the origins of",
    "Medium shot of people at work, building the story of",
    "Dramatic low-angle shot showing a turning point for",
    "Over-the-shoulder shot exploring the hidden mechanics of",
    "Group portrait of the people behind",
    "Macro shot of a tiny but crucial detail related to",
    "Aerial view showing the wide impact of",
    "Epic hero shot of the decisive moment of",
    "Peaceful closing wide shot, looking toward the future of",
]


def mock_script(topic: str, num_scenes: int, language: str, style: str) -> dict:
    t = _MOCK_VI if language == "vi" else _MOCK_EN
    visual = STYLES[style][2]
    n = max(1, num_scenes)
    scenes = []
    for i in range(1, n + 1):
        if i == 1:
            text, shot = t["hook"], _MOCK_SHOTS[0]
        elif i == n:
            text, shot = t["outro"], _MOCK_SHOTS[-1]
        elif i == n - 1 and n >= 4:
            text, shot = t["climax"], _MOCK_SHOTS[-2]
        else:
            k = (i - 2) % len(t["middle"])
            text, shot = t["middle"][k], _MOCK_SHOTS[1 + k % (len(_MOCK_SHOTS) - 2)]
        scenes.append({
            "scene_number": i,
            "narration": text.format(topic=topic),
            "image_prompt": (
                f'{shot} "{topic}", consistent main characters and setting, scene {i} of {n}, '
                f"highly detailed, no text, {visual}"
            ),
        })
    return {"title": t["title"].format(topic=topic), "scenes": scenes, "source": "mock", "warning": None}


# ------------------------------------------------------------------- API ---


async def generate_script(topic: str, num_scenes: int, language: str, style: str) -> dict:
    topic = " ".join(topic.split())
    if style not in STYLES:
        style = "storytelling"
    if language not in LANGUAGES:
        language = "vi"
    if config.APP_MODE == "mock" or not config.GEMINI_API_KEY:
        res = mock_script(topic, num_scenes, language, style)
        res["warning"] = "Chưa có GEMINI_API_KEY trong .env → đang dùng kịch bản MẪU (Mock)."
        return res
    try:
        return await _gemini_script(topic, num_scenes, language, style)
    except Exception as e:  # lỗi mạng / quota / key sai: vẫn trả kịch bản mẫu để quy trình không bị chặn
        if config.APP_MODE == "real":
            raise
        res = mock_script(topic, num_scenes, language, style)
        res["warning"] = f"Gọi Gemini thất bại ({str(e)[:160]}) → dùng kịch bản MẪU (Mock)."
        return res
