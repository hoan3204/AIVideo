"""Tạo bộ nhận diện kênh "Trạm Kể Chuyện": 3 avatar 800x800 + banner 2560x1440 (Pollinations + Pillow).

Chạy:  backend\\.venv\\Scripts\\python branding\\make_branding.py [avatar|banner]
"""
import asyncio
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "_raw"
sys.path.insert(0, str(ROOT.parent / "backend"))
import providers  # noqa: E402

CHANNEL = "Trạm Kể Chuyện"
AVATARS = {
    "avatar_1.png": "Iconic YouTube channel logo, a glowing golden lantern floating above an open ancient book with "
                    "magical stardust particles, deep midnight blue background, Pixar and Studio Ghibli inspired "
                    "lighting, vibrant contrast, centered composition, no text, 8k",
    "avatar_2.png": "Sleek modern digital art icon, glowing neon amber and cyan soundwaves forming a heart inside a "
                    "vintage radio, dark moody background, volumetric lighting, ultra sharp, centered for circular "
                    "crop, no text",
    "avatar_3.png": "Cinematic close-up illustration of a tiny glowing paper boat sailing on a starry night river under "
                    "a giant golden crescent moon, rich vibrant colors, dreamy atmosphere, centered composition, no text",
}
BANNER_PROMPT = (
    "Wide panoramic night landscape, sky full of bright stars and milky way, warm golden glowing paper lanterns "
    "floating along the distant horizon over calm hills and a quiet lake reflection, deep midnight blue tones, "
    "cinematic, dreamy, highly detailed, no text"
)
BANNER = (2560, 1440)
SAFE = (1546, 423)       # vùng hiển thị trên mọi thiết bị
WATERMARK_TRIM = 0.06    # Pollinations (không token) chèn chữ "pollinations.ai" ở góc dưới phải


def generate(prompt: str, index: int, size: tuple[int, int]) -> Image.Image:
    """Gọi provider Pollinations có sẵn với kích thước tuỳ chọn."""
    RAW.mkdir(exist_ok=True)
    providers.size_for = lambda *_: size  # provider chỉ có sẵn khung 16:9 / 9:16
    name = asyncio.run(providers.pollinations_image(RAW, index, prompt, "16:9", "flux-pro", on_status=print))
    return Image.open(RAW / name).convert("RGB")


def sharpen(img: Image.Image) -> Image.Image:
    return img.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))


def make_avatars() -> None:
    for i, (fname, prompt) in enumerate(AVATARS.items(), start=1):
        img = generate(prompt, i, (1024, 1024))
        w, h = img.size
        side = int(min(w, h) * (1 - 2 * WATERMARK_TRIM))  # crop center, bỏ viền chứa watermark
        left, top = (w - side) // 2, (h - side) // 2
        out = img.crop((left, top, left + side, top + side)).resize((800, 800), Image.LANCZOS)
        sharpen(out).save(ROOT / fname)
        print(f"{fname}: {w}x{h} -> crop {side}x{side} -> 800x800")


def _font(size: int):
    for f in ("C:/Windows/Fonts/timesbd.ttf", "C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf"):
        if Path(f).exists():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def make_banner() -> None:
    W, H = BANNER
    src = generate(BANNER_PROMPT, 10, (1920, 1080))
    sw, sh = src.size
    # Bỏ viền watermark nhưng giữ tỉ lệ, rồi phóng phủ kín 2560x1440
    cw, ch = int(sw * (1 - 2 * WATERMARK_TRIM)), int(sh * (1 - 2 * WATERMARK_TRIM))
    src = src.crop(((sw - cw) // 2, (sh - ch) // 2, (sw - cw) // 2 + cw, (sh - ch) // 2 + ch))
    scale = max(W / cw, H / ch)
    src = src.resize((round(cw * scale), round(ch * scale)), Image.LANCZOS)
    x0, y0 = (src.width - W) // 2, (src.height - H) // 2
    bg = sharpen(src.crop((x0, y0, x0 + W, y0 + H)))

    # Làm tối nhẹ phần ngoài vùng an toàn để mắt dồn vào dải giữa
    cx, cy = W / 2, H / 2
    sx0, sy0, sx1, sy1 = cx - SAFE[0] / 2, cy - SAFE[1] / 2, cx + SAFE[0] / 2, cy + SAFE[1] / 2
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([sx0 - 80, sy0 - 120, sx1 + 80, sy1 + 120], radius=200, fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(160))
    dark = Image.blend(bg, Image.new("RGB", (W, H), (4, 8, 24)), 0.45)
    bg = Image.composite(bg, dark, mask)

    # Tên kênh có quầng sáng vàng, nằm gọn trong vùng an toàn
    font = _font(150)
    l, t, r, b = ImageDraw.Draw(bg).textbbox((0, 0), CHANNEL, font=font)
    tw, th = r - l, b - t
    assert tw < SAFE[0] - 100 and th < SAFE[1] - 100, "Tên kênh vượt vùng an toàn"
    pos = (cx - tw / 2 - l, cy - th / 2 - t)
    halo = Image.new("L", (W, H), 0)
    ImageDraw.Draw(halo).text(pos, CHANNEL, font=font, fill=255)
    for blur, strength, color in ((40, 0.9, (10, 14, 40)), (16, 0.85, (255, 170, 60))):
        g = halo.filter(ImageFilter.GaussianBlur(blur)).point(lambda v, s=strength: int(v * s))
        bg = Image.composite(Image.new("RGB", (W, H), color), bg, g)
    ImageDraw.Draw(bg).text(pos, CHANNEL, font=font, fill=(255, 238, 200))
    bg.save(ROOT / "banner.png")

    # Ảnh xem trước có khung vùng an toàn (chỉ để kiểm tra, không upload)
    prev = bg.copy()
    ImageDraw.Draw(prev).rectangle([sx0, sy0, sx1, sy1], outline=(0, 255, 120), width=6)
    prev.resize((1280, 720), Image.LANCZOS).save(ROOT / "banner_safe_area_preview.png")
    print(f"banner.png: nguồn {sw}x{sh} -> 2560x1440, vùng an toàn {SAFE[0]}x{SAFE[1]}")


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what in ("all", "avatar"):
        make_avatars()
    if what in ("all", "banner"):
        make_banner()
    if what == "all" and os.name == "nt":
        os.startfile(ROOT)
