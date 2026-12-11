"""Ghép video kiểu "Viral Shorts" (YouTube Shorts / TikTok) bằng FFmpeg — mỗi hiệu ứng có công tắc riêng.

Chỉ dùng khi bật ít nhất một tuỳ chọn mới; tắt hết thì RenderTask (render.py) chạy pipeline cũ như trước.

Pipeline cho media/{project_id}/render/:
  1. Âm thanh từng cảnh: cắt khoảng lặng đầu/cuối, tăng tốc (atempo ≤ 1,15x) nếu tổng > 60s -> voice_XXX.wav
  2. Lập dòng thời gian: mỗi cảnh = 1 đoạn hình dài D_k, cảnh sau gối lên cảnh trước T giây (xfade)
  3. Hình từng cảnh (song song): chia shot 1,5-2,5s với các khung khác nhau, hook frame, camera shake + punch-in
     -> seg_XXX.mp4 (không tiếng)
  4. Lượt cuối: xfade theo cảm xúc, film grain + vignette + letterbox + lớp bụi (screen), phụ đề .ass
     2-4 chữ/lần + chữ hook + thanh tiến trình; trộn giọng + nhạc nền (sidechain ducking) + whoosh/boom
"""
import asyncio
import json
import math
import random
import re
import shutil
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from app.core import config
from app.services import ff, providers
from app.services.render import VIDEO_EXT, RenderTask, SIZES
from app.services.voice import cues_to_srt, parse_srt
from app.stores import project_store

MAX_TOTAL_SECONDS = 59.5   # giữ video dưới 60 giây
MAX_TEMPO = 1.15           # tăng tốc giọng tối đa
HOOK_FRAME_SECONDS = 0.5   # 0,5s đầu: ảnh mạnh nhất, đứng yên, không fade
SHAKE_SECONDS = 0.5        # camera shake tắt dần trong 0,5s
PUNCH_ZOOM = 1.1           # punch-in 1,1x
SHOT_MIN, SHOT_MAX = 1.5, 2.5
SPLIT_ABOVE = 3.0          # cảnh dài hơn 3s mới chia shot
END_PADDING = 0.6          # giữ hình sau câu cuối
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac"}
OVERLAY_EXT = {".mp4", ".mov", ".webm", ".mkv"}

# Xfade theo cảm xúc của cảnh SAU: sốc -> flash trắng / glitch; buồn -> fade đen; còn lại -> zoom-blur / whip pan
TRANSITIONS = {
    "shock": ["fadewhite", "pixelize"],
    "sad": ["fadeblack"],
    "neutral": ["zoomin", "smoothleft"],
}
TRANSITION_LABEL = {"fadewhite": "flash trắng", "pixelize": "glitch", "zoomin": "zoom-blur",
                    "smoothleft": "whip pan", "fadeblack": "fade đen"}

_SHOCK_WORDS = (
    "bỗng", "đột nhiên", "bất ngờ", "hét", "máu", "chết", "kinh hoàng", "sốc", "giật mình", "nổ", "sự thật",
    "biến mất", "hoảng", "rợn", "ma ", "xác", "thét", "vỡ", "suddenly", "scream", "blood", "dead", "death", "shock",
    "truth", "vanish", "explode", "terrified", "horror", "gone",
)
_SAD_WORDS = (
    "buồn", "nước mắt", "cô đơn", "mất đi", "nhớ", "im lặng", "lặng lẽ", "chia ly", "khóc", "tiếc", "đau",
    "vĩnh biệt", "quá cố", "lạnh lẽo", "sad", "tears", "alone", "lonely", "lost", "grief", "cry", "miss", "silence",
    "goodbye", "regret",
)
# từ khoá tô vàng trong phụ đề (âm tiết tiếng Việt / từ tiếng Anh)
_KEYWORDS = {
    "chết", "máu", "bí", "mật", "thật", "sợ", "ma", "kinh", "hoàng", "vĩnh", "viễn", "duy", "nhất", "tuyệt",
    "hét", "sốc", "nguy", "hiểm", "triệu", "tỷ", "phản", "bội", "tổn", "thương", "gương", "biến", "lừa",
    "never", "truth", "secret", "dead", "death", "blood", "only", "last", "forever", "nobody", "everything", "nothing",
    "first", "million", "billion", "danger", "fear", "scream", "real", "always",
}


# ------------------------------------------------------------ tuỳ chọn ---


@dataclass
class RenderOptions:
    shots: bool = False          # 1. chia nhỏ cảnh thành shot 1,5-2,5s
    transitions: bool = False    # 2. xfade theo cảm xúc
    viral_subs: bool = False     # 3. phụ đề 2-4 chữ, tô vàng từ khoá
    fx: bool = False             # 4. film grain, vignette, letterbox, bụi/mưa (screen)
    shake: bool = False          # 5. camera shake + punch-in ở hook và twist
    audio_mix: bool = False      # 6. nhạc nền ducking + whoosh/boom
    trim_silence: bool = False   # 7. cắt khoảng lặng + giữ < 60s
    hook_frame: bool = False     # 8. 0,5s đầu: ảnh mạnh nhất + chữ hook lớn
    progress_bar: bool = False   # 9. thanh tiến trình mép trên
    music_dir: str | None = None  # thư mục con trong assets/music ("" = thư mục gốc, None = không nhạc)
    sfx_dir: str | None = None    # thư mục con trong assets/sfx (None = SFX tổng hợp sẵn)

    FLAGS = ("shots", "transitions", "viral_subs", "fx", "shake", "audio_mix", "trim_silence", "hook_frame",
             "progress_bar")

    @property
    def advanced(self) -> bool:
        return any(getattr(self, f) for f in self.FLAGS)

    def enabled(self) -> list[str]:
        return [f for f in self.FLAGS if getattr(self, f)]


# ------------------------------------------------------- thư viện assets ---


def _files(folder: Path, exts: set[str]) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(f for f in folder.iterdir() if f.is_file() and f.suffix.lower() in exts)


def list_asset_dirs(kind: str) -> list[dict]:
    """Các thư mục chọn được trên giao diện: assets/<kind>/ (nếu có file) và từng thư mục con."""
    exts = AUDIO_EXT if kind in ("music", "sfx") else OVERLAY_EXT
    root = config.ASSETS_DIR / kind
    out = []
    if n := len(_files(root, exts)):
        out.append({"id": "", "label": f"{kind}/ ({n} file)", "files": n})
    if root.is_dir():
        for d in sorted(p for p in root.iterdir() if p.is_dir()):
            if n := len(_files(d, exts)):
                out.append({"id": d.name, "label": f"{d.name} ({n} file)", "files": n})
    return out


def resolve_asset_dir(kind: str, name: str | None) -> Path | None:
    """Thư mục assets/<kind>/<name> — chặn đi ra ngoài thư mục assets."""
    if name is None:
        return None
    root = (config.ASSETS_DIR / kind).resolve()
    path = (root / name).resolve() if name else root
    if path != root and root not in path.parents:
        return None
    return path if path.is_dir() else None


# ------------------------------------------------------------ văn bản ---


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFC", text).lower()
    return " " + re.sub(r"[^\w]+", " ", text).strip() + " "


def emotion(text: str) -> str:
    t = _plain(text)
    shock = sum(t.count(f" {w.strip()} ") for w in _SHOCK_WORDS)
    sad = sum(t.count(f" {w.strip()} ") for w in _SAD_WORDS)
    if shock > sad:
        return "shock"
    if sad > 0:
        return "sad"
    return "neutral"


def pick_transition(text: str, rng: random.Random) -> str:
    return rng.choice(TRANSITIONS[emotion(text)])


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?…])\s+", " ".join(text.split()))
    return [p for p in parts if p.strip()]


HOOK_MAX_WORDS = 7


def hook_line(text: str) -> str:
    """Chữ lớn của hook frame: vế đầu của câu đầu, tối đa 7 chữ (dài hơn thì cắt + …)."""
    first = sentences(text)[0] if text.strip() else ""
    clause = re.split(r"(?<=[,;:])\s+", first)[0]
    words = clause.split()
    if len(words) > HOOK_MAX_WORDS:
        return " ".join(words[:HOOK_MAX_WORDS]).rstrip(",;:") + "…"
    return clause.rstrip(",;:")


def proper_nouns(text: str) -> set[str]:
    """Từ viết hoa không đứng đầu câu (tên riêng) -> tô vàng trong phụ đề."""
    out, start = set(), True
    for tok in text.split():
        word = re.sub(r"[^\w]", "", tok)
        if word and not start and word[0].isupper():
            out.add(word.lower())
        start = bool(re.search(r"[.!?…:]$", tok))
    return out


# ----------------------------------------------------- mốc thời gian từ ---

Word = tuple[float, float, str]


def load_words(words_path: Path | None, srt_path: Path | None) -> list[Word]:
    """Mốc từng từ từ bước Voice; dự án cũ chưa có thì chia đều thời lượng mỗi dòng phụ đề theo độ dài chữ."""
    if words_path and words_path.exists():
        try:
            return [(float(s), float(e), str(w)) for s, e, w in json.loads(words_path.read_text(encoding="utf-8"))]
        except (ValueError, TypeError):
            pass
    if not (srt_path and srt_path.exists()):
        return []
    words: list[Word] = []
    for s, e, text in parse_srt(srt_path.read_text(encoding="utf-8")):
        toks = text.split()
        if not toks:
            continue
        weights = [len(t) + 1 for t in toks]
        total, acc = sum(weights), 0
        for tok, wgt in zip(toks, weights):
            a = s + (e - s) * acc / total
            acc += wgt
            words.append((a, s + (e - s) * acc / total, tok))  # giữ dấu câu để ngắt cụm phụ đề
    return words


def _norm_word(w: str) -> str:
    return re.sub(r"[^\w]", "", unicodedata.normalize("NFC", w).lower())


def attach_punctuation(words: list[Word], text: str) -> list[Word]:
    """Từ của TTS không có dấu câu -> căn với lời thoại gốc để biết chỗ hết vế / hết câu."""
    tokens, ti, out = text.split(), 0, []
    for s, e, w in words:
        nw, j = _norm_word(w), ti
        while j < len(tokens) and j < ti + 4 and _norm_word(tokens[j]) != nw:
            j += 1
        if j < len(tokens) and j < ti + 4 and _norm_word(tokens[j]) == nw:
            out.append((s, e, tokens[j]))
            ti = j + 1
        else:
            out.append((s, e, w))
    return out


_CLAUSE_END = re.compile(r"[,.;:!?…]+[\"'”’)]*$")
_SENTENCE_END = re.compile(r"[.!?…]+[\"'”’)]*$")


def _display(word: str) -> str:
    """Bỏ ngoặc / dấu câu ở hai đầu (giữ ? và !) cho phụ đề viral."""
    return re.sub(r"[,.;:…\"'“”‘’()]+$", "", re.sub(r"^[\"'“”‘’(]+", "", word)) or word


def viral_chunks(words: list[Word], max_words: int = 4, max_chars: int = 22,
                 gap: float = 0.28) -> list[tuple[float, float, list[str]]]:
    """Gom từ thành cụm 2-4 chữ, ngắt ở dấu câu / khoảng lặng; cụm 1 chữ được ghép với cụm trước cùng câu."""
    chunks: list[list[Word]] = []
    for w in words:
        cur = chunks[-1] if chunks else None
        if (cur is None or len(cur) >= max_words or w[0] - cur[-1][1] > gap
                or _CLAUSE_END.search(cur[-1][2])  # một cụm không vắt qua dấu phẩy / dấu chấm
                or sum(len(x[2]) + 1 for x in cur) + len(w[2]) > max_chars):
            chunks.append([w])
        else:
            cur.append(w)
    merged: list[list[Word]] = []
    for c in chunks:
        if (len(c) == 1 and merged and c[0][0] - merged[-1][-1][1] < 0.6
                and not _SENTENCE_END.search(merged[-1][-1][2])):
            if len(merged[-1]) >= 3:  # 4+1 -> 3+2 (luôn giữ 2-4 chữ mỗi lần)
                c.insert(0, merged[-1].pop())
                merged.append(c)
            else:                     # 2+1 -> 3
                merged[-1].extend(c)
        else:
            merged.append(c)
    out = []
    for i, c in enumerate(merged):
        nxt = merged[i + 1][0][0] if i + 1 < len(merged) else None
        end = nxt if nxt is not None and nxt - c[-1][1] < 0.5 else c[-1][1] + 0.2
        out.append((c[0][0], max(end, c[0][0] + 0.25), [_display(x[2]) for x in c]))
    return out


# ------------------------------------------------------------------ ASS ---


def _ass_time(t: float) -> str:
    cs = max(0, round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_text(t: str) -> str:
    return t.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


YELLOW = "&H00E5FF&"  # &HBBGGRR& -> vàng đậm


def highlight(word: str, nouns: set[str]) -> bool:
    w = re.sub(r"[^\w]", "", word).lower()
    return bool(w) and (any(ch.isdigit() for ch in w) or w in _KEYWORDS or w in nouns)


def build_ass(w: int, h: int, *, viral: list[tuple[float, float, list[str]]], classic: list[Word],
              nouns: set[str], hook: tuple[float, str] | None, total: float, progress_bar: bool) -> str:
    vertical = h > w
    base = min(w, h)
    styles = [
        # Name, Font, Size, Primary, Secondary, Outline, Back, Bold, Italic, Underline, Strike, ScaleX, ScaleY,
        # Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
        f"Viral,Arial,{round(base * 0.092)},&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,-1,0,0,0,100,100,1,0,1,"
        f"{max(4, round(base * 0.008))},2,2,{round(w * 0.06)},{round(w * 0.06)},{round(h * (0.2 if vertical else 0.1))},1",
        f"Classic,Arial,{round(base * 0.05)},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,"
        f"{max(2, round(base * 0.004))},1,2,{round(w * 0.05)},{round(w * 0.05)},{round(h * (0.14 if vertical else 0.07))},1",
        f"Hook,Arial,{round(base * 0.105)},&H00FFFFFF,&H00FFFFFF,&H00000000,&HA0000000,-1,0,0,0,100,100,1,0,1,"
        # chữ hook đặt ở nửa dưới (dưới khuôn mặt), cao hơn hàng phụ đề
        f"{max(5, round(base * 0.01))},3,2,{round(w * 0.07)},{round(w * 0.07)},{round(h * (0.3 if vertical else 0.22))},1",
        "Bar,Arial,10,&H0000D7FF,&H0000D7FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1",
    ]
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}", "WrapStyle: 0",
        "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
        *[f"Style: {s}" for s in styles], "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    def ev(start: float, end: float, style: str, text: str, layer: int = 0):
        if end - start >= 0.04:
            lines.append(f"Dialogue: {layer},{_ass_time(start)},{_ass_time(end)},{style},,0,0,0,,{text}")

    if progress_bar:
        bh = max(6, round(h * 0.006))
        ev(0, total, "Bar", f"{{\\an7\\pos(0,0)\\clip(0,0,0,{bh})\\t(0,{round(total * 1000)},\\clip(0,0,{w},{bh}))\\p1}}"
                            f"m 0 0 l {w} 0 {w} {bh} 0 {bh}{{\\p0}}", layer=3)
    hook_end = 0.0
    if hook:
        hook_end, text = hook
        words = [(f"{{\\c{YELLOW}}}{_ass_text(x.upper())}{{\\c&H00FFFFFF&}}" if highlight(x, nouns)
                  else _ass_text(x.upper())) for x in text.split()]
        # không fade vào: chữ hiện ngay từ khung hình đầu tiên
        ev(0, hook_end, "Hook", "{\\fad(0,150)}" + " ".join(words), layer=2)
    for s, e, words in viral:
        if s < hook_end - 0.05:
            continue  # câu hook đã hiện bằng chữ lớn ở giữa màn hình
        hi = next((i for i, x in enumerate(words) if highlight(x, nouns)), None)  # tối đa 1 từ vàng / cụm
        txt = " ".join(f"{{\\c{YELLOW}}}{_ass_text(x.upper())}{{\\c&H00FFFFFF&}}" if i == hi
                       else _ass_text(x.upper()) for i, x in enumerate(words))
        ev(max(s, hook_end), e, "Viral", "{\\fscx112\\fscy112\\t(0,90,\\fscx100\\fscy100)}" + txt, layer=1)
    for s, e, text in classic:
        if s >= hook_end - 0.05:
            ev(s, e, "Classic", _ass_text(text), layer=1)
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- shots ---

FRAMINGS = ("closeup", "wide", "pan", "fastzoom")


def plan_shots(dur: float, seq: int, *, split: bool, motion: bool, hook_frame: bool) -> list[tuple[str, float]]:
    """Danh sách (kiểu khung, thời lượng). Shot liền nhau luôn khác kiểu khung."""
    shots: list[tuple[str, float]] = []
    rest = dur
    if hook_frame and dur > HOOK_FRAME_SECONDS + 0.5:
        shots.append(("hook", HOOK_FRAME_SECONDS))
        rest -= HOOK_FRAME_SECONDS
    if not motion and not split:
        return shots + [("static", rest)]
    if not split or rest <= SPLIT_ABOVE:
        kind = FRAMINGS[seq % len(FRAMINGS)] if split else f"kb{seq % 4}"
        return shots + [(kind, rest)]
    n = max(1, math.ceil(rest / SHOT_MAX))
    while n > 1 and rest / n < SHOT_MIN:
        n -= 1
    for k in range(n):
        shots.append((FRAMINGS[(seq + k) % len(FRAMINGS)], rest / n))
    return shots


def _zoompan(kind: str, frames: int, seq: int) -> tuple[str, str, str]:
    p = f"(on/{max(frames - 1, 1)})"
    cx, cy = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"

    def clamp_y(expr: str) -> str:
        return f"max(0,min(ih-ih/zoom,{expr}))"

    if kind in ("hook", "static"):
        return "1", cx, cy
    if kind == "closeup":   # cận mặt: phần trên-giữa khung (nơi thường có khuôn mặt)
        return f"1.6+0.1*{p}", cx, clamp_y("ih*0.32-(ih/zoom/2)")
    if kind == "wide":      # toàn cảnh, đẩy rất nhẹ
        return f"1+0.05*{p}", cx, cy
    if kind == "pan":       # lia ngang, đổi chiều theo cảnh
        x = f"(iw-iw/zoom)*{p}" if seq % 2 == 0 else f"(iw-iw/zoom)*(1-{p})"
        return "1.3", x, cy
    if kind == "fastzoom":  # zoom nhanh trong 40% đầu shot rồi giữ
        return f"1+0.4*(1-pow(1-min(1,{p}*2.5),3))", cx, clamp_y("ih*0.4-(ih/zoom/2)")
    effect = int(kind[2:]) if kind.startswith("kb") else 0  # Ken Burns cũ
    if effect == 0:
        return f"1+0.18*{p}", cx, cy
    if effect == 1:
        return f"1.18-0.18*{p}", cx, cy
    if effect == 2:
        return "1.15", f"(iw-iw/zoom)*{p}", cy
    return "1.15", f"(iw-iw/zoom)*(1-{p})", cy


# ------------------------------------------------------------ kế hoạch ---


@dataclass
class ScenePlan:
    index: int
    seq: int
    media: Path | None
    audio: Path
    text: str
    raw_words: list[Word]
    raw_cues: list[Word]
    audio_dur: float
    lead: float = 0.0           # cắt bỏ ở đầu file audio
    end: float = 0.0            # cắt bỏ sau mốc này
    voice_dur: float = 0.0      # sau cắt + atempo
    a: float = 0.0              # giọng bắt đầu ở giây thứ a của đoạn hình
    D: float = 0.0              # độ dài đoạn hình
    pad: float = 0.0            # giữ hình sau khi giọng đọc hết (gồm cả phần gối chuyển cảnh)
    S: float = 0.0              # vị trí bắt đầu trên dòng thời gian cuối
    transition: str | None = None   # xfade VÀO cảnh này
    punches: list[tuple[float, float]] = field(default_factory=list)  # (bắt đầu, kết thúc) theo giờ của đoạn
    shot_desc: str = ""
    estimated: bool = False     # mốc từ ước lượng từ .srt (voice cũ chưa có .words.json)

    def fit_estimated_timing(self) -> None:
        """Mốc ước lượng trải theo dòng .srt (kéo dài tới hết file, gồm cả khoảng lặng) -> co về đúng đoạn có giọng."""
        if not (self.estimated and self.raw_words):
            return
        a0, a1 = self.raw_words[0][0], self.raw_words[-1][1]
        if a1 - a0 < 0.05:
            return
        k = (self.end - self.lead) / (a1 - a0)

        def m(t: float) -> float:
            return self.lead + (t - a0) * k

        self.raw_words = [(m(s), m(e), w) for s, e, w in self.raw_words]
        self.raw_cues = [(m(s), m(e), t) for s, e, t in self.raw_cues]

    def local(self, t: float, tempo: float) -> float:
        """Mốc t trong file audio gốc -> giây trong đoạn hình của cảnh."""
        return self.a + max(0.0, t - self.lead) / tempo


def silence_bounds(path: Path, dur: float) -> tuple[float, float]:
    sil = ff.detect_silences(path)
    start, end = 0.0, dur
    if sil and sil[0][0] <= 0.02 and sil[0][1] is not None:
        start = sil[0][1]
    if sil and (sil[-1][1] is None or sil[-1][1] >= dur - 0.02) and sil[-1][0] > start:
        end = sil[-1][0]
    start, end = max(0.0, start - 0.04), min(dur, end + 0.08)
    return (start, end) if end - start >= 0.3 else (0.0, dur)


def plan_timeline(plans: list[ScenePlan], *, transition: float, padding: float, cap: bool) -> float:
    """Tính a, D, S cho từng cảnh; trả về tempo giọng (1 .. 1,15) để tổng < 60s khi `cap`."""
    n = len(plans)
    for k, p in enumerate(plans):
        p.a = transition if k > 0 else 0.0
    for k, p in enumerate(plans):
        p.pad = END_PADDING if k == n - 1 else max(padding, transition + 0.12)
    fixed = sum(p.a + p.pad for p in plans) - (n - 1) * transition
    voiced = sum(p.end - p.lead for p in plans)
    tempo = 1.0
    if cap and fixed + voiced > MAX_TOTAL_SECONDS:
        room = MAX_TOTAL_SECONDS - fixed
        tempo = MAX_TEMPO if room <= 0 else min(MAX_TEMPO, max(1.0, voiced / room))
    for p in plans:
        p.voice_dur = (p.end - p.lead) / tempo
        p.D = p.a + p.voice_dur + p.pad
    return tempo


def snap(plans: list[ScenePlan], fps: int, transition: float) -> float:
    """Làm tròn độ dài đoạn theo khung hình để offset xfade khớp tuyệt đối; trả về tổng thời lượng."""
    start = 0.0
    for p in plans:
        p.D = round(p.D * fps) / fps
        p.S = start
        start += p.D - transition
    return start + transition


# ---------------------------------------------------------- RenderTask ---


class ShortsRenderTask(RenderTask):
    """RenderTask với các hiệu ứng Viral Shorts (bật/tắt từng mục)."""

    def __init__(self, project_id: str, aspect_ratio: str, subtitles: bool, motion: bool, concurrency: int,
                 options: RenderOptions, user_id: int | None = None):
        super().__init__(project_id, aspect_ratio, subtitles, motion, concurrency, user_id=user_id)
        self.opts = options
        self.rng = random.Random(project_id)  # "ngẫu nhiên" nhưng ổn định theo dự án
        self.fps = config.RENDER_FPS
        self.T = round(0.35 * self.fps) / self.fps if options.transitions else 0.0
        self.tempo = 1.0

    def detail(self) -> str:
        return f"{self.aspect} · Viral: {', '.join(self.opts.enabled())}"[:120]

    # ---------------------------------------------------------- audio ---
    async def _prepare_audio(self, plans: list[ScenePlan]) -> float:
        async def measure(p: ScenePlan):
            p.audio_dur = await asyncio.to_thread(ff.probe_duration, p.audio)
            p.lead, p.end = (await asyncio.to_thread(silence_bounds, p.audio, p.audio_dur)
                             if self.opts.trim_silence else (0.0, p.audio_dur))

        await asyncio.gather(*(measure(p) for p in plans))
        cut = sum(p.audio_dur - (p.end - p.lead) for p in plans)
        tempo = plan_timeline(plans, transition=self.T, padding=config.RENDER_SCENE_PADDING,
                              cap=self.opts.trim_silence)
        if self.opts.trim_silence:
            self.log(f"Cắt khoảng lặng đầu/cuối: bỏ {cut:.2f}s tổng cộng")
            if tempo > 1.0:
                self.log(f"Tổng thời lượng vượt {MAX_TOTAL_SECONDS:.0f}s → tăng tốc giọng {tempo:.3f}x (atempo)")

        sem = asyncio.Semaphore(4)

        async def render_voice(p: ScenePlan):
            af = f"atrim=start={p.lead:.3f}:end={p.end:.3f},asetpts=PTS-STARTPTS"
            if tempo > 1.0:
                af += f",atempo={tempo:.4f}"
            af += ",aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo"
            out = self.render_dir / f"voice_{p.index:03d}.wav"
            async with sem:
                await self._ffmpeg(["-i", str(p.audio), "-af", af, "-c:a", "pcm_s16le", out.name], self.render_dir)
                # độ dài thật sau atempo có thể lệch vài ms so với ước tính -> dùng số đo thật
                p.voice_dur = await asyncio.to_thread(ff.probe_duration, out)
            p.D = p.a + p.voice_dur + p.pad

        await asyncio.gather(*(render_voice(p) for p in plans))
        self.tempo = tempo
        return tempo

    # ---------------------------------------------------------- hình ---
    def _punch_windows(self, plans: list[ScenePlan], tempo: float) -> None:
        if not self.opts.shake:
            return
        first, last = plans[0], plans[-1]
        sents = sentences(first.text)
        hook_end = self._sentence_end(first, len(sents[0].split()) if sents else 0, tempo)
        t0 = HOOK_FRAME_SECONDS if self.opts.hook_frame else 0.0
        first.punches.append((t0, max(hook_end, t0 + 0.8)))
        if len(plans) > 1 or len(sents) > 1:
            last.punches.append((self._twist_start(last, tempo), last.D))

    def _sentence_end(self, p: ScenePlan, n_tokens: int, tempo: float) -> float:
        if not p.raw_words or n_tokens <= 0:
            return p.a + min(p.voice_dur, 2.0)
        total = len(" ".join(p.text.split()).split()) or 1
        k = min(len(p.raw_words) - 1, max(0, round(len(p.raw_words) * n_tokens / total) - 1))
        return p.local(p.raw_words[k][1], tempo)

    def _twist_start(self, p: ScenePlan, tempo: float) -> float:
        """Đầu câu cuối cùng của cảnh cuối (câu twist)."""
        sents = sentences(p.text)
        if len(sents) < 2 or not p.raw_words:
            return p.a
        before = sum(len(s.split()) for s in sents[:-1])
        total = before + len(sents[-1].split())
        k = min(len(p.raw_words) - 1, round(len(p.raw_words) * before / total))
        return p.local(p.raw_words[k][0], tempo)

    def _segment_args(self, p: ScenePlan, media: Path) -> list[str]:  # type: ignore[override]
        w, h = SIZES[self.aspect]
        fps, D = self.fps, p.D
        is_video = media.suffix.lower() in VIDEO_EXT
        if is_video:
            inputs = ["-stream_loop", "-1", "-i", str(media)]
            g = (f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps={fps},"
                 f"trim=duration={D:.3f},setpts=PTS-STARTPTS[base]")
            kinds = "clip"
        else:
            shots = plan_shots(D, p.seq, split=self.opts.shots, motion=self.motion,
                               hook_frame=self.opts.hook_frame and p.seq == 0)
            total_frames = round(D * fps)
            frames, acc = [], 0.0
            for i, (_, d) in enumerate(shots):  # chia số khung sao cho tổng khớp tuyệt đối
                acc += d
                frames.append(max(1, (total_frames if i == len(shots) - 1 else round(acc * fps)) - sum(frames)))
            k = 2
            inputs = ["-i", str(media)]
            g = f"[0:v]scale={w * k}:{h * k}:force_original_aspect_ratio=increase,crop={w * k}:{h * k},setsar=1"
            n = len(shots)
            g += f",split={n}" + "".join(f"[i{j}]" for j in range(n)) + ";" if n > 1 else "[i0];"
            for j, ((kind, _), f) in enumerate(zip(shots, frames)):
                z, x, y = _zoompan(kind, f, p.seq + j)
                g += (f"[i{j}]zoompan=z='{z}':x='max(0,min(iw-iw/zoom,{x}))':y='{y}':d={f}:s={w}x{h}:fps={fps},"
                      f"setsar=1[z{j}];")
            g += "".join(f"[z{j}]" for j in range(n)) + f"concat=n={n}:v=1:a=0,format=yuv420p[base]"
            kinds = " → ".join(k_ for k_, _ in shots)
        p.shot_desc = kinds

        last = "base"
        if p.punches:  # punch-in 1,1x + rung máy tắt dần (overlay nhánh phóng to trong cửa sổ thời gian)
            amp = round(w * 0.022)
            pw, ph = (round(w * PUNCH_ZOOM / 2) * 2, round(h * PUNCH_ZOOM / 2) * 2)
            decay = "+".join(f"gte(t,{a:.3f})*max(0,1-(t-{a:.3f})/{SHAKE_SECONDS})" for a, _ in p.punches)
            enable = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in p.punches)
            g += (f";[base]split[b0][b1];[b1]scale={pw}:{ph},"
                  f"crop={w}:{h}:x='(iw-ow)/2+{amp}*sin(2*PI*13*t)*({decay})':"
                  f"y='(ih-oh)/2+{amp}*cos(2*PI*11*t)*({decay})'[pz];"
                  f"[b0][pz]overlay=enable='{enable}'[sh]")
            last = "sh"
        if not self.opts.transitions:  # không có xfade -> mờ dần như bản cũ (trừ hook frame: hiện ngay)
            fade = min(0.25, D / 4)
            fin = "" if (p.seq == 0 and self.opts.hook_frame) else f"fade=t=in:st=0:d={fade:.2f},"
            g += f";[{last}]{fin}fade=t=out:st={D - fade:.3f}:d={fade:.2f}[fd]"
            last = "fd"
        g += f";[{last}]format=yuv420p[v]"
        return [*inputs, "-filter_complex", g, "-map", "[v]", "-t", f"{D:.3f}", "-r", str(fps), "-an",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                f"seg_{p.index:03d}.mp4"]

    async def _render_segment(self, p: ScenePlan, sem: asyncio.Semaphore) -> bool:
        async with sem:
            try:
                self.patch_scene(p.index, status="processing", progress=0, error=None, duration=round(p.D, 2))
                t0 = time.monotonic()
                media = p.media
                if media is None:
                    media = self.render_dir / f"placeholder_{p.index:03d}.png"
                    await asyncio.to_thread(providers.render_mock_image, media, p.index,
                                            "Chưa có ảnh/clip cho cảnh này", self.aspect, "PLACEHOLDER")
                    self.log(f"Cảnh #{p.index}: không tìm thấy ảnh/clip → dùng ảnh giữ chỗ", "warn")
                args = self._segment_args(p, media)
                extra = f" · punch-in {len(p.punches)}x" if p.punches else ""
                self.log(f"Render cảnh #{p.index} · {p.D:.2f}s · shot: {p.shot_desc}{extra}")
                await self._ffmpeg(args, self.render_dir, p.D, p.index)
                self.patch_scene(p.index, status="done", progress=100)
                self.log(f"Xong cảnh #{p.index} sau {time.monotonic() - t0:.1f}s", "success")
                return True
            except asyncio.CancelledError:
                self.patch_scene(p.index, status="pending", progress=0)
                raise
            except Exception as e:
                msg = str(e) or e.__class__.__name__
                self.patch_scene(p.index, status="error", progress=0, error=msg[:200])
                self.log(f"Cảnh #{p.index} render thất bại: {msg}", "error")
                return False

    # -------------------------------------------------------- lượt cuối ---
    def _sfx_inputs(self, sfx_dir: Path | None) -> tuple[list[str], list[str]]:
        """Trả về (args input whoosh, args input boom): file trong thư mục SFX đã chọn, thiếu thì tự tổng hợp."""
        def pick(prefix: str) -> Path | None:
            files = [f for f in _files(sfx_dir, AUDIO_EXT) if f.stem.lower().startswith(prefix)] if sfx_dir else []
            return self.rng.choice(files) if files else None

        whoosh, boom = pick("whoosh"), pick("boom")
        w_args = ["-i", str(whoosh)] if whoosh else [
            "-f", "lavfi", "-i", "anoisesrc=d=0.6:c=pink:r=44100:a=0.6,highpass=f=350,lowpass=f=4500,"
                                 "afade=t=in:d=0.32:curve=exp,afade=t=out:st=0.32:d=0.28"]
        b_args = ["-i", str(boom)] if boom else [
            "-f", "lavfi", "-i", "aevalsrc='0.95*sin(2*PI*(34+70*exp(-9*t))*t)*exp(-2.8*t)':s=44100:d=1.8,"
                                 "lowpass=f=220"]
        return w_args, b_args

    def _final_args(self, plans: list[ScenePlan], total: float, ass_name: str | None) -> list[str]:
        w, h = SIZES[self.aspect]
        n, fps, T = len(plans), self.fps, self.T
        inputs: list[str] = []
        for p in plans:
            inputs += ["-i", f"seg_{p.index:03d}.mp4"]
        for p in plans:
            inputs += ["-i", f"voice_{p.index:03d}.wav"]
        idx = 2 * n
        g: list[str] = [f"[{k}:v]settb=AVTB,fps={fps},format=yuv420p,setpts=PTS-STARTPTS[s{k}]" for k in range(n)]
        if T > 0 and n > 1:
            cur = "s0"
            for k in range(1, n):
                g.append(f"[{cur}][s{k}]xfade=transition={plans[k].transition}:duration={T:.4f}:"
                         f"offset={plans[k].S:.4f}[x{k}]")
                cur = f"x{k}"
        else:
            g.append("".join(f"[s{k}]" for k in range(n)) + f"concat=n={n}:v=1:a=0[x{n}]")
            cur = f"x{n}"

        if self.opts.fx:
            bar = max(4, round(h * 0.035)) // 2 * 2
            g.append(f"[{cur}]noise=c0s=12:c0f=t+u,vignette=angle=PI/5,"
                     f"drawbox=x=0:y=0:w=iw:h={bar}:color=black:t=fill,"
                     f"drawbox=x=0:y=ih-{bar}:w=iw:h={bar}:color=black:t=fill,format=gbrp[fx0]")
            overlays = _files(config.ASSETS_DIR / "overlays", OVERLAY_EXT)
            if overlays:  # bụi / mưa từ file video, hoà trộn kiểu screen
                ov = self.rng.choice(overlays)
                inputs += ["-stream_loop", "-1", "-i", str(ov)]
                g.append(f"[{idx}:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={fps},"
                         f"trim=duration={total:.3f},setpts=PTS-STARTPTS,format=gbrp[dust]")
                idx += 1
                self.log(f"Lớp phủ: {ov.name} (screen)")
            else:  # không có file -> tự sinh hạt bụi / đốm sáng lấp lánh
                g.append(f"color=c=black:s={w // 4}x{h // 4}:r={fps}:d={total:.3f},noise=c0s=100:c0f=t,"
                         f"lutyuv=y='if(gt(val,248),255,0)':u=128:v=128,scale={w}:{h}:flags=neighbor,"
                         f"gblur=sigma=1.6,format=gbrp[dust]")
            g.append("[fx0][dust]blend=all_mode=screen:all_opacity=0.55,format=yuv420p[fx]")
            cur = "fx"
        if ass_name:
            g.append(f"[{cur}]ass=filename={ass_name}[vout]")
        else:
            g.append(f"[{cur}]null[vout]")

        # ---- âm thanh ----
        for k, p in enumerate(plans):
            ms = round((p.S + p.a) * 1000)
            g.append(f"[{n + k}:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
                     f"adelay=delays={ms}:all=1[a{k}]")
        g.append("".join(f"[a{k}]" for k in range(n)) +
                 f"amix=inputs={n}:normalize=0:dropout_transition=0,"
                 f"aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[voice]")
        mix = ["[voice]"]
        if self.opts.audio_mix:
            music_dir = resolve_asset_dir("music", self.opts.music_dir)
            tracks = _files(music_dir, AUDIO_EXT) if music_dir else []
            if tracks:
                track = self.rng.choice(tracks)
                inputs += ["-stream_loop", "-1", "-i", str(track)]
                g[-1] = g[-1].replace("[voice]", "[voicemix]")
                # khoá sidechain: khuếch đại + limiter -> mọi câu thoại kích compressor ở cùng một mức, nên nhạc
                # luôn giảm ~15 dB bất kể cảnh đọc to hay nhỏ (đo thực tế 14,4-16,5 dB); giọng nghe được không đổi
                g.append("[voicemix]asplit=2[voice][vkey];"
                         "[vkey]volume=30dB,alimiter=limit=0.5:level=0:attack=2:release=60[vsc]")
                fade_out = max(0.0, total - 1.5)
                # nhạc nền chuẩn hoá -24 LUFS rồi ép xuống ~15 dB mỗi khi có giọng đọc (sidechain)
                g.append(f"[{idx}:a]atrim=duration={total:.3f},asetpts=PTS-STARTPTS,"
                         f"loudnorm=I=-24:TP=-3:LRA=11,aresample=44100,"
                         f"aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
                         f"afade=t=in:d=1,afade=t=out:st={fade_out:.3f}:d=1.5[mus]")
                # release dài -> giữ mức ép qua các quãng nghỉ giữa các từ (không "bơm" nhạc lên xuống)
                g.append("[mus][vsc]sidechaincompress=threshold=0.06:ratio=20:attack=15:release=1200:"
                         "makeup=1:detection=peak[duck]")
                mix.append("[duck]")
                idx += 1
                self.log(f"Nhạc nền: {track.name} · ducking ~15 dB dưới giọng đọc")
            elif self.opts.music_dir is not None:
                self.log("Thư mục nhạc đã chọn không có file âm thanh → bỏ qua nhạc nền", "warn")

            sfx_dir = resolve_asset_dir("sfx", self.opts.sfx_dir)
            w_args, b_args = self._sfx_inputs(sfx_dir)
            whooshes = [max(0.0, p.S + T / 2 - 0.3) for p in plans[1:]]
            # boom: lúc punch-in câu hook (sau hook frame) và đầu câu twist của cảnh cuối
            booms = [plans[0].punches[0][0] if plans[0].punches else
                     (HOOK_FRAME_SECONDS if self.opts.hook_frame else 0.0)]
            if len(plans) > 1:
                last = plans[-1]
                booms.append(last.S + (last.punches[-1][0] if last.punches else self._twist_start(last, self.tempo)))
            for args, times, vol, name in ((w_args, whooshes, 0.45, "w"), (b_args, booms, 0.9, "b")):
                if not times:
                    continue
                inputs += args
                outs = "".join(f"[{name}{j}]" for j in range(len(times)))
                g.append(f"[{idx}:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
                         f"volume={vol},asplit={len(times)}{outs}" if len(times) > 1 else
                         f"[{idx}:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
                         f"volume={vol}[{name}0]")
                for j, t in enumerate(times):
                    g.append(f"[{name}{j}]adelay=delays={round(t * 1000)}:all=1[{name}d{j}]")
                    mix.append(f"[{name}d{j}]")
                idx += 1
            self.log(f"SFX: {len(whooshes)} whoosh ở chuyển cảnh, {len(booms)} boom (hook/twist)"
                     f"{'' if sfx_dir else ' · âm thanh tổng hợp sẵn'}")
        g.append("".join(mix) + f"amix=inputs={len(mix)}:normalize=0:dropout_transition=0,"
                 f"alimiter=limit=0.95,aformat=sample_rates=44100:channel_layouts=stereo[aout]"
                 if len(mix) > 1 else "[voice]alimiter=limit=0.95[aout]")
        return [*inputs, "-filter_complex", ";".join(g), "-map", "[vout]", "-map", "[aout]",
                "-t", f"{total:.3f}", "-r", str(fps), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                "-movflags", "+faststart", "final_tmp.mp4"]

    # ------------------------------------------------------------ chạy ---
    def _narrations(self) -> dict[int, str]:
        f = self.out_dir / "audio" / "narration.json"
        try:
            return {int(i["index"]): i["text"] for i in json.loads(f.read_text(encoding="utf-8"))["items"]}
        except (OSError, ValueError, KeyError, TypeError):
            return {}

    async def _run(self) -> None:
        if not self.items:
            self.log("Project chưa có file audio nào (audio/scene_XXX.mp3). Hãy tạo Voice trước.", "error")
            self.set_status("error")
            return
        w, h = SIZES[self.aspect]
        self.log(f"Ghép video VIRAL project {self.project_id}: {len(self.items)} cảnh · {w}x{h}@{self.fps}fps · "
                 f"bật: {', '.join(self.opts.enabled())}")
        if self.render_dir.exists():
            shutil.rmtree(self.render_dir, ignore_errors=True)
        self.render_dir.mkdir(parents=True, exist_ok=True)
        t0 = time.monotonic()
        texts = self._narrations()

        plans = []
        for seq, s in enumerate(self.items):
            srt = s.get("_srt")
            words_file = s["_audio"].with_suffix(".words.json")
            cues = parse_srt(srt.read_text(encoding="utf-8")) if srt else []
            text = texts.get(s["index"]) or " ".join(c[2] for c in cues)
            plans.append(ScenePlan(
                index=s["index"], seq=seq, media=s.get("_media"), audio=s["_audio"], text=text,
                raw_words=load_words(words_file, srt), raw_cues=cues, audio_dur=0.0,
                estimated=not words_file.exists(),
            ))
            if not words_file.exists() and (self.opts.viral_subs or self.opts.shake):
                self.log(f"Cảnh #{s['index']}: chưa có mốc thời gian từng từ (voice tạo trước bản cập nhật) "
                         f"→ chia đều theo thời lượng dòng phụ đề", "warn")
        try:
            tempo = await self._prepare_audio(plans)
            for p in plans:
                p.fit_estimated_timing()
            if self.opts.transitions:
                for p in plans[1:]:
                    p.transition = pick_transition(p.text, self.rng)
                self.log("Chuyển cảnh: " + ", ".join(
                    f"#{p.index} {TRANSITION_LABEL.get(p.transition, p.transition)}" for p in plans[1:]))
            self._punch_windows(plans, tempo)
            total = snap(plans, self.fps, self.T)
            self.log(f"Dòng thời gian: {total:.2f}s" + (f" · giọng {tempo:.3f}x" if tempo > 1 else ""))
            if total > 60:
                self.log(f"Video vẫn dài {total:.1f}s (> 60s) dù đã tăng tốc tối đa {MAX_TEMPO}x", "warn")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            if self._stopped:
                self.log("Đã dừng ghép video.", "warn")
                self.set_status("stopped")
            else:
                self.log(f"Xử lý âm thanh thất bại: {e}", "error")
                self.set_status("error")
            return

        sem = asyncio.Semaphore(self.concurrency)
        self._tasks = [asyncio.create_task(self._render_segment(p, sem)) for p in plans]
        results = await asyncio.gather(*self._tasks, return_exceptions=True)
        if self._stopped:
            self.log("Đã dừng ghép video.", "warn")
            self.set_status("stopped")
            return
        if not all(r is True for r in results):
            self.log(f"{sum(1 for r in results if r is not True)} cảnh render lỗi → huỷ bước nối video.", "error")
            self.set_status("error")
            return

        # ---- phụ đề & chữ (toàn bộ dòng thời gian) ----
        nouns: set[str] = set()
        for p in plans:
            nouns |= proper_nouns(p.text)
        g_words: list[Word] = []
        g_cues: list[Word] = []
        for p in plans:
            for s, e, wd in attach_punctuation(p.raw_words, p.text):
                if p.lead - 0.05 <= s <= p.end + 0.05:
                    g_words.append((p.S + p.local(s, tempo), p.S + p.local(e, tempo), wd))
            for s, e, text in p.raw_cues:
                g_cues.append((p.S + p.local(s, tempo), p.S + min(p.D, p.local(e, tempo)), text))
        hook = None
        if self.opts.hook_frame and plans[0].text:
            line = hook_line(plans[0].text)
            # chữ hook hiện tới lúc đọc xong đúng những chữ đó; phụ đề thường chạy tiếp từ chữ sau
            end = self._sentence_end(plans[0], len(line.rstrip("…").split()), tempo)
            hook = (min(2.5, max(1.0, end)), line)
        use_subs = self.subtitles
        if hook:  # những chữ đã hiện ở chữ hook lớn -> phụ đề dưới bắt đầu từ chữ kế tiếp (không hụt, không lặp)
            g_words = [x for x in g_words if x[0] >= hook[0] - 0.02]
        ass = build_ass(
            w, h, viral=viral_chunks(g_words) if use_subs and self.opts.viral_subs else [],
            classic=g_cues if use_subs and not self.opts.viral_subs else [], nouns=nouns, hook=hook, total=total,
            progress_bar=self.opts.progress_bar,
        )
        ass_name = None
        if use_subs or hook or self.opts.progress_bar:
            ass_name = "subs.ass"
            (self.render_dir / ass_name).write_text(ass, encoding="utf-8")

        self.log("Đang ghép lượt cuối (chuyển cảnh, hiệu ứng, phụ đề, trộn âm thanh) ...")
        tmp = self.render_dir / "final_tmp.mp4"
        try:
            await self._ffmpeg(self._final_args(plans, total, ass_name), self.render_dir, total)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            tmp.unlink(missing_ok=True)
            if self._stopped:
                self.log("Đã dừng ghép video.", "warn")
                self.set_status("stopped")
            else:
                self.log(f"Ghép lượt cuối thất bại: {e}", "error")
                self.set_status("error")
            return
        final = self.out_dir / "final_video.mp4"
        tmp.replace(final)
        final_srt = self.out_dir / "final_video.srt"
        final_srt.write_text(cues_to_srt(g_cues), encoding="utf-8")

        real = await asyncio.to_thread(ff.probe_duration, final)
        project_store.set_final(self.project_id, final, final_srt, round(real, 2))
        size_mb = final.stat().st_size / 1e6
        v = int(time.time())
        self.set_result(
            video_url=f"/media/{self.project_id}/final_video.mp4?v={v}",
            srt_url=f"/media/{self.project_id}/final_video.srt?v={v}",
            duration=round(real, 2), size_mb=round(size_mb, 2), width=w, height=h, scenes=len(plans),
            effects=self.opts.enabled(), tempo=round(tempo, 3),
        )
        self.log(f"Hoàn tất final_video.mp4: {real:.1f}s · {size_mb:.1f} MB · mất {time.monotonic() - t0:.1f}s",
                 "success")
        self.set_status("done")
