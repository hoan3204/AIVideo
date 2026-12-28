"""Các hàm tạo media cho từng phân cảnh: mock (Pillow) và real (Cloudflare / Hugging Face / HF Space / Pollinations / Imagen / Fal.ai / Replicate).

Mỗi hàm nhận `out_dir` (thư mục lưu file) và trả về tên file đã lưu trong thư mục đó.
"""
import asyncio
import colorsys
import random
import re
import textwrap
from pathlib import Path
from urllib.parse import quote

import httpx
from PIL import Image, ImageChops, ImageDraw, ImageFont

from app.core import config


class ProviderError(Exception):
    pass


def size_for(aspect: str, long_side: int = 1280) -> tuple[int, int]:
    short = round(long_side * 9 / 16)
    return (short, long_side) if aspect == "9:16" else (long_side, short)


# ---------------------------------------------------------------- MOCK ---


def _font(size: int, bold: bool = False):
    candidates = (
        ["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"]
        if bold
        else ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"]
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def render_mock_image(path: Path, index: int, prompt: str, aspect: str, label: str) -> None:
    """Vẽ ảnh gradient có số phân cảnh + prompt (chạy trong thread, không chặn event loop)."""
    w, h = size_for(aspect, 960)
    hue = (index * 47 % 360) / 360
    c1 = [int(v * 255) for v in colorsys.hls_to_rgb(hue, 0.45, 0.7)]
    c2 = [int(v * 255) for v in colorsys.hls_to_rgb((hue + 1 / 6) % 1, 0.18, 0.7)]

    # gradient chéo: dựng dải 1 chiều rồi resize để nhanh
    vert = Image.linear_gradient("L").resize((w, h))
    horiz = Image.linear_gradient("L").rotate(90).transpose(Image.Transpose.FLIP_LEFT_RIGHT).resize((w, h))
    grad = ImageChops.add(vert, horiz, scale=2)  # (x + y) / 2 -> gradient chéo
    img = Image.composite(Image.new("RGB", (w, h), tuple(c2)), Image.new("RGB", (w, h), tuple(c1)), grad)

    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    r = int(min(w, h) * 0.18)
    cx, cy = int(w * 0.75), int(h * 0.3)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 255, 255, 38))

    m = min(w, h)
    d.text((w / 2, h * 0.45), f"#{index}", font=_font(int(m * 0.22), True), fill=(255, 255, 255, 235), anchor="mm")
    d.text((w / 2, h * 0.62), f"MOCK · {label} · {aspect}", font=_font(int(m * 0.045)), fill=(255, 255, 255, 190), anchor="mm")

    wrapped = textwrap.wrap(prompt, width=48 if aspect == "16:9" else 30)[:3]
    if wrapped:
        if len(textwrap.wrap(prompt, width=48 if aspect == "16:9" else 30)) > 3:
            wrapped[-1] = wrapped[-1][:-1] + "…"
        d.multiline_text(
            (w / 2, h * 0.8), "\n".join(wrapped), font=_font(int(m * 0.035)),
            fill=(255, 255, 255, 170), anchor="mm", align="center", spacing=6,
        )

    Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB").save(path, "PNG", optimize=True)


async def mock_generate(out_dir: Path, index: int, prompt: str, aspect: str, media_type: str) -> str:
    name = f"scene_{index:03d}.png"
    label = "VIDEO" if media_type == "video" else "IMAGE"
    await asyncio.to_thread(render_mock_image, out_dir / name, index, prompt, aspect, label)
    return name


# -------------------------------------------------------- REAL: ẢNH ---

POLLINATIONS_MODEL = {"flux-pro": "flux", "imagen": "flux", "sdxl": "turbo"}


def _retry_after(resp: httpx.Response, default: int) -> int:
    if resp.headers.get("retry-after", "").isdigit():
        return int(resp.headers["retry-after"])
    m = re.search(r"[Rr]etry after (\d+)", resp.text)
    return int(m.group(1)) if m else default


async def pollinations_image(out_dir: Path, index: int, prompt: str, aspect: str, model: str, on_status=None,
                             seed: int | None = None) -> str:
    w, h = size_for(aspect, 1280)
    params = {
        "width": w,
        "height": h,
        "model": POLLINATIONS_MODEL.get(model, "flux"),
        "seed": seed or random.randint(1, 2**31 - 1),
        "nologo": "true",
        "private": "true",
    }
    headers = {"Authorization": f"Bearer {config.POLLINATIONS_TOKEN}"} if config.POLLINATIONS_TOKEN else {}
    url = f"https://image.pollinations.ai/prompt/{quote(prompt, safe='')}"
    max_attempts = config.POLLINATIONS_MAX_RETRIES + 1

    async with httpx.AsyncClient(timeout=180, follow_redirects=True) as client:
        for attempt in range(1, max_attempts + 1):
            resp = await client.get(url, params=params, headers=headers)
            # 402 FREE_LIMIT / 429: gói miễn phí giới hạn tốc độ theo IP -> chờ rồi thử lại
            if resp.status_code in (402, 429, 502, 503) and attempt < max_attempts:
                wait = min(_retry_after(resp, 5 * attempt), 90) + random.uniform(0.5, 2)
                if on_status:
                    on_status(f"Pollinations giới hạn tốc độ (HTTP {resp.status_code}), chờ {wait:.0f}s rồi thử lại "
                              f"({attempt}/{max_attempts - 1})")
                await asyncio.sleep(wait)
                continue
            if resp.status_code != 200:
                raise ProviderError(f"Pollinations HTTP {resp.status_code}: {resp.text[:150]}")
            ctype = resp.headers.get("content-type", "")
            if not ctype.startswith("image/"):
                raise ProviderError(f"Pollinations trả về không phải ảnh ({ctype})")
            ext = "png" if "png" in ctype else "jpg"
            name = f"scene_{index:03d}.{ext}"
            (out_dir / name).write_bytes(resp.content)
            return name
    raise ProviderError("Pollinations: hết lượt thử lại")


class QuotaError(ProviderError):
    """Nhà cung cấp từ chối vì hết hạn mức / credit (HTTP 402)."""


def _hf_size(aspect: str) -> tuple[int, int]:
    # FLUX cần cạnh chia hết cho 64; 1344x768 ≈ 16:9 (1.75)
    return (768, 1344) if aspect == "9:16" else (1344, 768)


async def hf_image(out_dir: Path, index: int, prompt: str, aspect: str, on_status=None,
                   seed: int | None = None) -> str:
    """Hugging Face Inference Providers — FLUX.1-schnell (4 bước, thường 1-3 giây/ảnh)."""
    from huggingface_hub import AsyncInferenceClient
    from huggingface_hub.errors import HfHubHTTPError

    w, h = _hf_size(aspect)
    client = AsyncInferenceClient(provider=config.HF_PROVIDER, api_key=config.HF_TOKEN,
                                  timeout=config.HF_TIMEOUT_SECONDS)
    attempts = 4
    for attempt in range(1, attempts + 1):
        try:
            img = await client.text_to_image(
                prompt, model=config.HF_IMAGE_MODEL, width=w, height=h,
                num_inference_steps=4, seed=seed or random.randint(1, 2**31 - 1),
            )
            break
        except HfHubHTTPError as e:
            code = e.response.status_code if e.response is not None else None
            if code == 402:
                raise QuotaError("Hugging Face: hết credit Inference Providers (HTTP 402) — "
                                 "nạp credit hoặc nâng cấp PRO tại huggingface.co/settings/billing") from None
            if code in (401, 403):
                raise ProviderError(f"Hugging Face: HF_TOKEN không hợp lệ hoặc thiếu quyền (HTTP {code})") from None
            if code in (429, 500, 502, 503, 504) and attempt < attempts:
                wait = 3 * attempt + random.uniform(0, 2)
                if on_status:
                    on_status(f"Hugging Face bận (HTTP {code}), thử lại sau {wait:.0f}s ({attempt}/{attempts - 1})")
                await asyncio.sleep(wait)
                continue
            raise ProviderError(f"Hugging Face HTTP {code}: {str(e).splitlines()[0][:160]}") from None
    else:  # pragma: no cover
        raise ProviderError("Hugging Face: hết lượt thử lại")
    name = f"scene_{index:03d}.jpg"
    await asyncio.to_thread(lambda: img.convert("RGB").save(out_dir / name, "JPEG", quality=92))
    return name


def _crop_to_aspect(img: Image.Image, aspect: str) -> Image.Image:
    """Cắt giữa ảnh về đúng tỉ lệ 16:9 / 9:16 (Cloudflare FLUX chỉ trả ảnh vuông)."""
    w, h = img.size
    target = 9 / 16 if aspect == "9:16" else 16 / 9
    if w / h > target:  # quá rộng -> cắt bớt 2 bên
        nw = round(h * target)
        left = (w - nw) // 2
        return img.crop((left, 0, left + nw, h))
    nh = round(w / target)
    top = (h - nh) // 2
    return img.crop((0, top, w, top + nh))


_SEMAPHORES: dict[tuple, asyncio.Semaphore] = {}


def _limiter(name: str, size: int) -> asyncio.Semaphore:
    """Semaphore dùng chung toàn server (theo event loop) để giới hạn số request cùng lúc tới 1 nhà cung cấp."""
    key = (name, id(asyncio.get_running_loop()))
    sem = _SEMAPHORES.get(key)
    if sem is None:
        sem = _SEMAPHORES[key] = asyncio.Semaphore(size)
    return sem


# Mã lỗi Cloudflare: 4006 = hết neuron miễn phí trong ngày; 3040 = hết capacity tạm thời; 3036/971 = rate limit
_CF_DAILY_CODES = {4006}


def cf_is_daily_quota(resp: httpx.Response) -> bool:
    """429 do hết neuron trong ngày (chuyển engine) hay chỉ do gọi quá nhanh (chờ rồi thử lại)."""
    text = resp.text.lower()
    try:
        codes = {e.get("code") for e in (resp.json().get("errors") or []) if isinstance(e, dict)}
    except (ValueError, AttributeError):
        codes = set()
    if codes & _CF_DAILY_CODES:
        return True
    return "neuron" in text or "daily free allocation" in text or "daily limit" in text


async def cloudflare_image(out_dir: Path, index: int, prompt: str, aspect: str, on_status=None,
                           seed: int | None = None) -> str:
    """Cloudflare Workers AI — @cf/black-forest-labs/flux-1-schnell (trả JSON chứa ảnh JPEG base64)."""
    import base64
    import io

    from app.services import cf_usage

    url = (f"https://api.cloudflare.com/client/v4/accounts/{config.CF_ACCOUNT_ID}"
           f"/ai/run/{config.CF_IMAGE_MODEL}")
    headers = {"Authorization": f"Bearer {config.CF_API_TOKEN}"}
    payload = {
        "prompt": prompt[:2048],  # giới hạn của model
        "steps": max(1, min(config.CF_STEPS, 8)),
    }
    # Lưu ý: flux-1-schnell trên Cloudflare KHÔNG nhận tham số "seed" (schema chỉ có prompt, steps)
    # -> gửi kèm sẽ bị HTTP 400 "Additional or unevaluated properties '/seed'". Bỏ qua seed ở đây.
    attempts = 4           # lỗi máy chủ (5xx) / kết nối
    rate_attempts = 8      # 429 "gọi quá nhanh": chờ rồi thử lại Cloudflare, KHÔNG chuyển engine
    errors = rate_hits = 0
    async with httpx.AsyncClient(timeout=config.CF_TIMEOUT_SECONDS) as client:
        while True:
            async with _limiter("cloudflare", config.CF_MAX_CONCURRENCY):
                try:
                    resp = await client.post(url, json=payload, headers=headers)
                except httpx.TransportError as e:
                    errors += 1
                    if errors < attempts:
                        resp = None
                    else:
                        raise ProviderError(f"Cloudflare: lỗi kết nối ({e.__class__.__name__})") from None
            if resp is None:
                await asyncio.sleep(2 * errors)
                continue
            code = resp.status_code
            if code in (401, 403):
                raise ProviderError(f"Cloudflare: CF_API_TOKEN / CF_ACCOUNT_ID không hợp lệ hoặc thiếu quyền "
                                    f"Workers AI (HTTP {code})")
            if code == 429 and cf_is_daily_quota(resp):
                cf_usage.mark_exhausted()
                raise QuotaError("Cloudflare Workers AI: đã dùng hết 10.000 neuron miễn phí trong ngày "
                                 "(HTTP 429, reset lúc 7h sáng giờ VN)")
            if code == 429:
                rate_hits += 1
                if rate_hits >= rate_attempts:
                    raise ProviderError(f"Cloudflare: vẫn bị giới hạn tốc độ sau {rate_hits} lần chờ (HTTP 429): "
                                        f"{resp.text[:120]}")
                wait = min(_retry_after(resp, 4 * rate_hits), 45) + random.uniform(0.5, 2)
                if on_status:
                    on_status(f"Cloudflare báo gọi quá nhanh (HTTP 429, chưa hết neuron) → chờ {wait:.0f}s "
                              f"rồi thử lại Cloudflare ({rate_hits}/{rate_attempts - 1})")
                await asyncio.sleep(wait)
                continue
            if code in (500, 502, 503, 504):
                errors += 1
                if errors < attempts:
                    wait = min(_retry_after(resp, 3 * errors), 60) + random.uniform(0, 2)
                    if on_status:
                        on_status(f"Cloudflare bận (HTTP {code}), thử lại sau {wait:.0f}s ({errors}/{attempts - 1})")
                    await asyncio.sleep(wait)
                    continue
            if code != 200:
                raise ProviderError(f"Cloudflare HTTP {code}: {resp.text[:160]}")
            break

    try:
        data = resp.json()
        b64 = (data.get("result") or {}).get("image")
    except ValueError:
        b64 = None
    if not b64:
        raise ProviderError(f"Cloudflare không trả về ảnh: {resp.text[:160]}")

    def _save() -> str:
        img = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
        name = f"scene_{index:03d}.jpg"
        _crop_to_aspect(img, aspect).save(out_dir / name, "JPEG", quality=92)
        return name

    name = await asyncio.to_thread(_save)
    cf_usage.add_image()
    return name


# ------------------------------------------- Hugging Face Space (Gradio) ---


class HFSpaceQuotaError(QuotaError):
    """ZeroGPU của Space báo hết hạn mức GPU cho tài khoản / IP."""


_hf_space_client = None
_hf_space_blocked_until = 0.0  # time.monotonic(): đang hết ZeroGPU quota -> không gọi lại tới mốc này
_hf_space_block_msg = ""


def _hf_space_size(aspect: str) -> tuple[int, int]:
    # Space FLUX.1-schnell nhận 256..2048, bước 32 -> 768x1344 (≈ 9:16) / 1344x768 (≈ 16:9)
    return (768, 1344) if aspect == "9:16" else (1344, 768)


def _parse_quota_wait(msg: str) -> int | None:
    """Đọc thời gian chờ trong thông báo ZeroGPU, vd. 'Try again in 0:12:34' / 'retry in 754 seconds'."""
    m = re.search(r"(\d+):(\d{2}):(\d{2})", msg)
    if m:
        h, mi, s = map(int, m.groups())
        return h * 3600 + mi * 60 + s
    m = re.search(r"(\d+)\s*(seconds|second|s)\b", msg)
    return int(m.group(1)) if m and "again" in msg.lower() else None


def hf_space_quota_message(msg: str) -> bool:
    low = msg.lower()
    return ("quota" in low and ("gpu" in low or "zerogpu" in low)) or "exceeded your gpu" in low


def _hf_space_connect():
    """Tạo (1 lần) Client tới Space — chậm vì phải tải cấu hình API của Space."""
    global _hf_space_client
    if _hf_space_client is None:
        import inspect

        from gradio_client import Client

        kwargs = {"verbose": False}
        params = inspect.signature(Client).parameters
        if config.HF_TOKEN:
            kwargs["token" if "token" in params else "hf_token"] = config.HF_TOKEN
        _hf_space_client = Client(config.HF_SPACE_ID, **kwargs)
    return _hf_space_client


def _hf_space_predict(prompt: str, seed: int, w: int, h: int):
    client = _hf_space_connect()
    job = client.submit(prompt=prompt, seed=seed, randomize_seed=False, width=w, height=h,
                        num_inference_steps=4, api_name=config.HF_SPACE_API)
    return job.result(timeout=config.HF_SPACE_TIMEOUT_SECONDS)


async def hf_space_image(out_dir: Path, index: int, prompt: str, aspect: str, on_status=None,
                         seed: int | None = None) -> str:
    """Hugging Face Space FLUX.1-schnell (ZeroGPU, miễn phí theo quota GPU của tài khoản HF_TOKEN)."""
    global _hf_space_blocked_until, _hf_space_block_msg, _hf_space_client
    import time

    try:
        import gradio_client  # noqa: F401
    except ImportError:
        raise ProviderError("Thiếu thư viện gradio_client (pip install gradio_client) để gọi Hugging Face Space") from None

    if time.monotonic() < _hf_space_blocked_until:
        left = int(_hf_space_blocked_until - time.monotonic())
        raise HFSpaceQuotaError(f"{_hf_space_block_msg} — bỏ qua, chưa gọi lại Space (còn ~{left // 60} phút)")

    w, h = _hf_space_size(aspect)
    seed = seed or random.randint(1, 2**31 - 1)
    attempts = 3
    async with _limiter("hf-space", config.HF_SPACE_CONCURRENCY):
        for attempt in range(1, attempts + 1):
            if time.monotonic() < _hf_space_blocked_until:  # luồng khác vừa dính quota khi mình chờ
                raise HFSpaceQuotaError(_hf_space_block_msg)
            try:
                result = await asyncio.to_thread(_hf_space_predict, prompt, seed, w, h)
                break
            except Exception as e:  # gradio_client ném AppError / ValueError / httpx lỗi tuỳ phiên bản
                msg = str(e) or e.__class__.__name__
                if hf_space_quota_message(msg):
                    wait = _parse_quota_wait(msg) or config.HF_SPACE_QUOTA_COOLDOWN
                    _hf_space_blocked_until = time.monotonic() + wait
                    _hf_space_block_msg = ("Hugging Face Space: hết hạn mức GPU (ZeroGPU quota) của tài khoản HF — "
                                           f"chờ ~{max(1, wait // 60)} phút hoặc nâng cấp PRO")
                    raise HFSpaceQuotaError(f"{_hf_space_block_msg}. Chi tiết: {msg.splitlines()[0][:160]}") from None
                low = msg.lower()
                if "unauthorized" in low or ("invalid" in low and "token" in low):
                    raise ProviderError(f"Hugging Face Space: HF_TOKEN không hợp lệ ({msg[:120]})") from None
                if attempt < attempts:
                    _hf_space_client = None  # kết nối hỏng / Space vừa khởi động lại -> tạo lại client
                    wait = 5 * attempt + random.uniform(0, 2)
                    if on_status:
                        on_status(f"Hugging Face Space lỗi ({msg.splitlines()[0][:100]}), thử lại sau {wait:.0f}s "
                                  f"({attempt}/{attempts - 1})")
                    await asyncio.sleep(wait)
                    continue
                raise ProviderError(f"Hugging Face Space: {msg.splitlines()[0][:160]}") from None

    path = result[0] if isinstance(result, (list, tuple)) else result
    if isinstance(path, dict):  # một số phiên bản trả {"path": ..., "url": ...}
        path = path.get("path") or path.get("url")
    if not path or not Path(str(path)).is_file():
        raise ProviderError(f"Hugging Face Space không trả về ảnh: {str(result)[:160]}")

    def _save() -> str:
        img = Image.open(str(path)).convert("RGB")
        name = f"scene_{index:03d}.jpg"
        _crop_to_aspect(img, aspect).save(out_dir / name, "JPEG", quality=92)
        return name

    return await asyncio.to_thread(_save)


async def imagen_image(out_dir: Path, index: int, prompt: str, aspect: str) -> str:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=config.GEMINI_API_KEY)
    res = await client.aio.models.generate_images(
        model=config.IMAGEN_MODEL,
        prompt=prompt,
        config=types.GenerateImagesConfig(number_of_images=1, aspect_ratio=aspect),
    )
    if not res.generated_images:
        raise ProviderError("Imagen không trả về ảnh (có thể bị bộ lọc an toàn chặn)")
    name = f"scene_{index:03d}.png"
    (out_dir / name).write_bytes(res.generated_images[0].image.image_bytes)
    return name


# ------------------------------------------------------- REAL: VIDEO ---


async def _download(client: httpx.AsyncClient, url: str, path: Path) -> None:
    async with client.stream("GET", url) as r:
        r.raise_for_status()
        with path.open("wb") as f:
            async for chunk in r.aiter_bytes(1 << 16):
                f.write(chunk)


async def fal_video(out_dir: Path, index: int, prompt: str, aspect: str, model: str, on_status=None) -> str:
    app = config.FAL_MODELS.get(model) or config.FAL_MODELS["veo"]
    headers = {"Authorization": f"Key {config.FAL_KEY}"}
    async with httpx.AsyncClient(timeout=60, headers=headers, follow_redirects=True) as client:
        r = await client.post(f"https://queue.fal.run/{app}", json={"prompt": prompt, "aspect_ratio": aspect})
        if r.status_code >= 400:
            raise ProviderError(f"Fal.ai HTTP {r.status_code}: {r.text[:200]}")
        sub = r.json()
        status_url, response_url = sub["status_url"], sub["response_url"]

        loop = asyncio.get_running_loop()
        deadline = loop.time() + config.VIDEO_TIMEOUT_SECONDS
        last = None
        while True:
            if loop.time() > deadline:
                raise ProviderError("Fal.ai: quá thời gian chờ")
            st = (await client.get(status_url)).json()
            status = st.get("status")
            if status != last and on_status:
                on_status(f"Fal.ai: {status}")
                last = status
            if status == "COMPLETED":
                break
            if status in ("ERROR", "FAILED"):
                raise ProviderError(f"Fal.ai thất bại: {st}")
            await asyncio.sleep(3)

        out = (await client.get(response_url)).json()
        video_url = (out.get("video") or {}).get("url")
        if not video_url:
            raise ProviderError(f"Fal.ai không trả về video: {str(out)[:200]}")
        name = f"scene_{index:03d}.mp4"
        await _download(client, video_url, out_dir / name)
        return name


async def replicate_video(out_dir: Path, index: int, prompt: str, aspect: str, model: str, on_status=None) -> str:
    ref = config.REPLICATE_MODELS.get(model) or config.REPLICATE_MODELS["veo"]
    headers = {"Authorization": f"Bearer {config.REPLICATE_API_TOKEN}"}
    async with httpx.AsyncClient(timeout=60, headers=headers, follow_redirects=True) as client:
        r = await client.post(
            f"https://api.replicate.com/v1/models/{ref}/predictions",
            json={"input": {"prompt": prompt, "aspect_ratio": aspect}},
        )
        if r.status_code >= 400:
            raise ProviderError(f"Replicate HTTP {r.status_code}: {r.text[:200]}")
        pred = r.json()

        loop = asyncio.get_running_loop()
        deadline = loop.time() + config.VIDEO_TIMEOUT_SECONDS
        last = None
        while pred["status"] not in ("succeeded", "failed", "canceled"):
            if loop.time() > deadline:
                await client.post(pred["urls"]["cancel"])
                raise ProviderError("Replicate: quá thời gian chờ")
            if pred["status"] != last and on_status:
                on_status(f"Replicate: {pred['status']}")
                last = pred["status"]
            await asyncio.sleep(3)
            pred = (await client.get(pred["urls"]["get"])).json()

        if pred["status"] != "succeeded":
            raise ProviderError(f"Replicate {pred['status']}: {pred.get('error')}")
        output = pred["output"]
        video_url = output[0] if isinstance(output, list) else output
        name = f"scene_{index:03d}.mp4"
        await _download(client, video_url, out_dir / name)
        return name
