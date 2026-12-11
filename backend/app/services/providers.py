"""Các hàm tạo media cho từng phân cảnh: mock (Pillow) và real (Cloudflare / Hugging Face / Pollinations / Imagen / Fal.ai / Replicate).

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


async def cloudflare_image(out_dir: Path, index: int, prompt: str, aspect: str, on_status=None,
                           seed: int | None = None) -> str:
    """Cloudflare Workers AI — @cf/black-forest-labs/flux-1-schnell (trả JSON chứa ảnh JPEG base64)."""
    import base64
    import io

    url = (f"https://api.cloudflare.com/client/v4/accounts/{config.CF_ACCOUNT_ID}"
           f"/ai/run/{config.CF_IMAGE_MODEL}")
    headers = {"Authorization": f"Bearer {config.CF_API_TOKEN}"}
    payload = {
        "prompt": prompt[:2048],  # giới hạn của model
        "steps": max(1, min(config.CF_STEPS, 8)),
    }
    # Lưu ý: flux-1-schnell trên Cloudflare KHÔNG nhận tham số "seed" (schema chỉ có prompt, steps)
    # -> gửi kèm sẽ bị HTTP 400 "Additional or unevaluated properties '/seed'". Bỏ qua seed ở đây.
    attempts = 4
    async with httpx.AsyncClient(timeout=config.CF_TIMEOUT_SECONDS) as client:
        for attempt in range(1, attempts + 1):
            try:
                resp = await client.post(url, json=payload, headers=headers)
            except httpx.TransportError as e:
                if attempt < attempts:
                    await asyncio.sleep(2 * attempt)
                    continue
                raise ProviderError(f"Cloudflare: lỗi kết nối ({e.__class__.__name__})") from None
            code = resp.status_code
            if code in (401, 403):
                raise ProviderError(f"Cloudflare: CF_API_TOKEN / CF_ACCOUNT_ID không hợp lệ hoặc thiếu quyền "
                                    f"Workers AI (HTTP {code})")
            if code == 429 and "neuron" in resp.text.lower():
                raise QuotaError("Cloudflare Workers AI: đã dùng hết hạn mức neuron miễn phí trong ngày (HTTP 429)")
            if code in (429, 500, 502, 503, 504) and attempt < attempts:
                wait = min(_retry_after(resp, 3 * attempt), 60) + random.uniform(0, 2)
                if on_status:
                    on_status(f"Cloudflare bận (HTTP {code}), thử lại sau {wait:.0f}s ({attempt}/{attempts - 1})")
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
