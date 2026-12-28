"""Tạo voice hàng loạt bằng edge-tts (miễn phí): mỗi cảnh -> scene_XXX.mp3 + scene_XXX.srt
lưu trong media/{project_id}/audio/.

Phụ đề được dựng từ mốc thời gian từng từ (WordBoundary) rồi gom thành các dòng ngắn dễ đọc,
giữ nguyên dấu câu của lời thoại gốc.
"""
import asyncio
import json
import math
import random
import re
import time
import unicodedata

import edge_tts

from app.core import config
from app.services import ff
from app.services.jobs import BaseTask
from app.stores import project_store

# edge-tts chỉ có 2 giọng tiếng Việt gốc (Hoài My, Nam Minh). Các "giọng" chữa lành / tâm lý bên dưới là
# preset: giọng gốc + tốc độ/cao độ đã chỉnh (đọc chậm, trầm, ấm hơn). Tốc độ người dùng chọn được cộng thêm.
# Giọng Multilingual (Ava, Andrew...) đọc được tiếng Việt với chất giọng khác hẳn, nhưng có thể hơi lơ lớ.
VOICES = [
    {"id": "vi-VN-HoaiMyNeural", "label": "Hoài My (Nữ · Tiếng Việt)", "lang": "vi", "gender": "Female"},
    {"id": "vi-VN-NamMinhNeural", "label": "Nam Minh (Nam · Tiếng Việt)", "lang": "vi", "gender": "Male"},
    {"id": "vi-healing-hoaimy", "label": "Hoài My · Chữa lành (nhẹ nhàng, chậm)", "lang": "vi", "gender": "Female",
     "base": "vi-VN-HoaiMyNeural", "rate": -12, "pitch": -4},
    {"id": "vi-confide-hoaimy", "label": "Hoài My · Tâm sự (trầm, ấm)", "lang": "vi", "gender": "Female",
     "base": "vi-VN-HoaiMyNeural", "rate": -8, "pitch": -10},
    {"id": "vi-meditate-hoaimy", "label": "Hoài My · Thiền định (rất chậm)", "lang": "vi", "gender": "Female",
     "base": "vi-VN-HoaiMyNeural", "rate": -22, "pitch": -6},
    {"id": "vi-warm-namminh", "label": "Nam Minh · Trầm ấm (podcast tâm lý)", "lang": "vi", "gender": "Male",
     "base": "vi-VN-NamMinhNeural", "rate": -10, "pitch": -6},
    {"id": "vi-healing-namminh", "label": "Nam Minh · Chữa lành (chậm, êm)", "lang": "vi", "gender": "Male",
     "base": "vi-VN-NamMinhNeural", "rate": -18, "pitch": -10},
    {"id": "vi-ava-multi", "label": "Ava · Ấm áp, quan tâm (Nữ · đa ngôn ngữ, thử nghiệm)", "lang": "vi",
     "gender": "Female", "base": "en-US-AvaMultilingualNeural", "rate": -8},
    {"id": "vi-andrew-multi", "label": "Andrew · Trầm ấm (Nam · đa ngôn ngữ, thử nghiệm)", "lang": "vi",
     "gender": "Male", "base": "en-US-AndrewMultilingualNeural", "rate": -8},
    {"id": "en-US-JennyNeural", "label": "Jenny (Female · English US)", "lang": "en", "gender": "Female"},
    {"id": "en-US-AriaNeural", "label": "Aria (Female · English US)", "lang": "en", "gender": "Female"},
    {"id": "en-US-GuyNeural", "label": "Guy (Male · English US)", "lang": "en", "gender": "Male"},
    {"id": "en-US-AndrewNeural", "label": "Andrew (Male · English US)", "lang": "en", "gender": "Male"},
    {"id": "en-GB-SoniaNeural", "label": "Sonia (Female · English UK)", "lang": "en", "gender": "Female"},
    {"id": "en-GB-RyanNeural", "label": "Ryan (Male · English UK)", "lang": "en", "gender": "Male"},
]
VOICE_IDS = {v["id"] for v in VOICES}
_VOICE_BY_ID = {v["id"]: v for v in VOICES}


def resolve_voice(voice_id: str, rate: int) -> tuple[str, str, str]:
    """Preset -> (giọng edge-tts thật, rate "+N%", pitch "+NHz"); rate người dùng cộng dồn vào preset."""
    v = _VOICE_BY_ID.get(voice_id, {})
    total = max(-50, min(50, rate + v.get("rate", 0)))
    return v.get("base", voice_id), f"{total:+d}%", f"{v.get('pitch', 0):+d}Hz"

# Cắt khoảng lặng sau khi đọc từng cảnh (không đổi tốc độ đọc)
TRIM_GAP = 0.25    # khoảng lặng giữa các câu giữ tối đa
TRIM_EDGE = 0.1    # khoảng lặng đầu/cuối mỗi đoạn giọng
TRIM_DB = -40      # ngưỡng coi là im lặng

MAX_WORDS_PER_CUE = 8
MAX_CHARS_PER_CUE = 42
PAUSE_BREAK = 0.35  # giây im lặng giữa 2 từ -> tách dòng phụ đề


# --------------------------------------------------------------- phụ đề ---


def _norm(w: str) -> str:
    w = unicodedata.normalize("NFC", w).lower()
    return re.sub(r"[^\w]", "", w)


def _srt_time(t: float) -> str:
    ms = max(0, round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def build_cues(text: str, words: list[tuple[float, float, str]], audio_dur: float) -> list[tuple[float, float, str]]:
    """Gom các từ (start, end, word) thành dòng phụ đề; gắn lại dấu câu từ văn bản gốc."""
    if not words:
        return [(0.0, max(audio_dur, 0.5), " ".join(text.split()))]

    tokens = text.split()
    ti = 0
    display: list[str] = []
    for _, _, w in words:  # căn từ của TTS với token gốc (có dấu câu)
        nw = _norm(w)
        j = ti
        while j < len(tokens) and j < ti + 4 and _norm(tokens[j]) != nw:
            j += 1
        if j < len(tokens) and j < ti + 4 and _norm(tokens[j]) == nw:
            display.append(" ".join(tokens[ti:j + 1]) if j > ti and not any(_norm(t) for t in tokens[ti:j]) else tokens[j])
            ti = j + 1
        else:
            display.append(w)

    # 1) tách thành các câu/vế theo dấu câu hoặc khoảng lặng
    phrases: list[list[int]] = [[]]
    for k, (start, _, _) in enumerate(words):
        cur = phrases[-1]
        ends_clause = re.search(r"[.!?;:…,]$", display[cur[-1]]) if cur else None
        if cur and (start - words[cur[-1]][1] > PAUSE_BREAK
                    or (ends_clause and len(" ".join(display[x] for x in cur)) >= 12)):
            phrases.append([])
        phrases[-1].append(k)

    # 2) vế quá dài -> chia thành n dòng có độ dài gần bằng nhau (tránh dòng mồ côi 1 từ)
    cues: list[tuple[float, float, str]] = []
    for ph in phrases:
        lens = [len(display[k]) + 1 for k in ph]
        total = sum(lens)
        n = max(math.ceil(total / MAX_CHARS_PER_CUE), math.ceil(len(ph) / MAX_WORDS_PER_CUE))
        target = total / n
        chunk: list[int] = []
        acc = 0.0
        for k, ln in zip(ph, lens):
            if chunk and acc + ln / 2 > target:
                cues.append((words[chunk[0]][0], words[chunk[-1]][1], " ".join(display[x] for x in chunk)))
                chunk, acc = [], 0.0
            chunk.append(k)
            acc += ln
        if chunk:
            cues.append((words[chunk[0]][0], words[chunk[-1]][1], " ".join(display[x] for x in chunk)))

    # nối các cue liền nhau để chữ không nhấp nháy giữa các từ, kéo cue cuối tới hết audio
    out = []
    for i, (s, e, t) in enumerate(cues):
        nxt = cues[i + 1][0] if i + 1 < len(cues) else max(e, audio_dur)
        out.append((s, max(e, min(nxt, e + 0.6)) if i + 1 < len(cues) else nxt, t))
    return out


def cues_to_srt(cues: list[tuple[float, float, str]], offset: float = 0.0, start_index: int = 1) -> str:
    return "".join(
        f"{i}\n{_srt_time(s + offset)} --> {_srt_time(e + offset)}\n{t}\n\n"
        for i, (s, e, t) in enumerate(cues, start=start_index)
    )


def parse_srt(srt: str) -> list[tuple[float, float, str]]:
    def t(x: str) -> float:
        h, m, rest = x.strip().split(":")
        s, ms = rest.split(",")
        return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000

    cues = []
    for block in re.split(r"\n\s*\n", srt.strip()):
        lines = block.strip().splitlines()
        if len(lines) >= 3 and "-->" in lines[1]:
            a, b = lines[1].split("-->")
            cues.append((t(a), t(b), " ".join(lines[2:])))
    return cues


# ------------------------------------------------------ cắt khoảng lặng ---


def silence_cuts(silences: list[tuple[float, float | None]], dur: float,
                 gap: float = TRIM_GAP, edge: float = TRIM_EDGE) -> list[tuple[float, float]]:
    """Các đoạn [a, b) (giờ file gốc) mà ff.silenceremove_filter bỏ đi.

    silenceremove giữ phần ĐẦU của khoảng lặng giữa câu, phần SÁT giọng ở đầu file và phần ngay sau giọng ở cuối.
    """
    cuts: list[tuple[float, float]] = []
    for s, e in silences:
        e = dur if e is None else min(e, dur)
        if e - s <= 0:
            continue
        if s <= 0.01:                      # đầu file
            if e - s > edge:
                cuts.append((0.0, e - edge))
        elif e >= dur - 0.01:              # cuối file
            if e - s > edge:
                cuts.append((s + edge, dur))
        elif e - s > gap:
            cuts.append((s + gap, e))
    return cuts


def remap_time(t: float, cuts: list[tuple[float, float]]) -> float:
    """Mốc t của file gốc -> mốc tương ứng trong file đã cắt (mốc rơi vào đoạn bị cắt dồn về đầu đoạn)."""
    shift = 0.0
    for a, b in cuts:
        if t >= b:
            shift += b - a
        elif t > a:
            shift += t - a
            break
        else:
            break
    return t - shift


async def trim_silence(src, dst, dur: float, cwd) -> tuple[float, list[tuple[float, float]], float]:
    """src (mp3 gốc) -> dst (mp3 đã cắt). Trả (thời lượng mới, các đoạn bị cắt, hệ số hiệu chỉnh mốc)."""
    silences = await asyncio.to_thread(ff.detect_silences, src, TRIM_DB, 0.05)
    cuts = silence_cuts(silences, dur)
    await asyncio.to_thread(ff.run_ffmpeg, [
        "-i", str(src), "-af", ff.silenceremove_filter(TRIM_GAP, TRIM_EDGE, TRIM_DB),
        "-c:a", "libmp3lame", "-b:a", "64k", str(dst)], cwd)
    new_dur = await asyncio.to_thread(ff.probe_duration, dst)
    # dự đoán và thực tế lệch vài chục ms (cửa sổ RMS, khung mp3) -> co giãn đều để mốc cuối khớp file thật
    predicted = dur - sum(b - a for a, b in cuts)
    k = new_dur / predicted if predicted > 0.1 else 1.0
    return new_dur, cuts, (k if 0.9 < k < 1.1 else 1.0)


# ------------------------------------------------------------------ TTS ---


async def synthesize(text: str, voice: str, rate: str, pitch: str = "+0Hz",
                     retries: int | None = None) -> tuple[bytes, list[tuple[float, float, str]]]:
    retries = retries or config.TTS_MAX_RETRIES
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            com = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary",
                                       receive_timeout=config.TTS_RECEIVE_TIMEOUT)
            audio = bytearray()
            words: list[tuple[float, float, str]] = []
            async for ch in com.stream():
                if ch["type"] == "audio":
                    audio.extend(ch["data"])
                elif ch["type"] == "WordBoundary":
                    s = ch["offset"] / 1e7
                    words.append((s, s + ch["duration"] / 1e7, ch["text"]))
            if not audio:
                raise RuntimeError("edge-tts không trả về audio")
            return bytes(audio), words
        except Exception as e:  # dịch vụ hay đóng kết nối (close code 1006) tạm thời -> chờ lâu dần rồi thử lại
            last_err = e
            if attempt < retries:  # lỗi phía dịch vụ thường hết ngay ở lần gọi sau -> chờ ngắn
                await asyncio.sleep(min(1.5 * attempt, 6) + random.uniform(0, 1.0))
    # TimeoutError() có str rỗng -> ghi kèm tên lỗi để log không bị trống
    detail = f"{type(last_err).__name__}: {last_err}" if str(last_err) else type(last_err).__name__
    if isinstance(last_err, asyncio.TimeoutError):
        detail += f" (dịch vụ không trả audio trong {config.TTS_RECEIVE_TIMEOUT}s)"
    raise RuntimeError(f"edge-tts thất bại sau {retries} lần: {detail}")


class VoiceTask(BaseTask):
    kind = "voice"
    PRIVATE_SCENE_KEYS = ("text",)

    def __init__(self, project_id: str | None, items: list[dict], voice: str, rate: int, concurrency: int,
                 user_id: int | None = None, trim_silence: bool = True):
        super().__init__(project_id, user_id)
        self.voice = voice
        self.trim_silence = trim_silence
        self.rate = f"{rate:+d}%"
        self.tts_voice, self.tts_rate, self.tts_pitch = resolve_voice(voice, rate)
        self.concurrency = max(1, min(concurrency, 8))
        self.audio_dir = self.out_dir / "audio"
        self.audio_dir.mkdir(exist_ok=True)
        self.scenes = {
            it["index"]: {"index": it["index"], "text": it["text"], "status": "pending", "progress": 0,
                          "audio_url": None, "srt_url": None, "duration": None, "error": None}
            for it in items
        }
        # dọn audio cũ của các cảnh không còn trong danh sách (tránh bị ghép nhầm ở bước hậu kỳ)
        keep = {f"scene_{i:03d}" for i in self.scenes}
        for f in self.audio_dir.glob("scene_*.*"):
            if f.name.split(".")[0] not in keep:
                f.unlink(missing_ok=True)
        (self.audio_dir / "narration.json").write_text(
            json.dumps({"voice": voice, "rate": self.rate, "trim_silence": trim_silence, "items": items}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        project_store.ensure_project(self.project_id, user_id=user_id)
        project_store.save_narrations(self.project_id, items, voice)

    def detail(self) -> str:
        return f"{self.voice} · {self.rate}" + (" · cắt lặng" if self.trim_silence else "")

    def to_dict(self) -> dict:
        return {**super().to_dict(), "voice": self.voice, "rate": self.rate, "trim_silence": self.trim_silence}

    async def _process(self, scene: dict, sem: asyncio.Semaphore, slots: asyncio.Queue,
                       retries: int | None = None) -> bool:
        index, text = scene["index"], scene["text"]
        async with sem:
            worker = await slots.get()
            try:
                self.patch_scene(index, status="processing", progress=10, error=None,
                                 audio_url=None, srt_url=None, duration=None)
                self.log(f"[Luồng {worker}] Đọc cảnh #{index} ({len(text.split())} từ)...")
                t0 = time.monotonic()
                audio, words = await synthesize(text, self.tts_voice, self.tts_rate, self.tts_pitch,
                                                retries=retries)
                self.patch_scene(index, progress=70)
                name = f"scene_{index:03d}"
                mp3 = self.audio_dir / f"{name}.mp3"
                trim_note = ""
                if self.trim_silence:
                    # file gốc tạm (tên không khớp scene_*.mp3 nên bước ghép không nhặt nhầm), cắt xong thì xoá
                    raw = self.audio_dir / f".raw_{index:03d}.mp3"
                    try:
                        raw.write_bytes(audio)
                        raw_dur = await asyncio.to_thread(ff.probe_duration, raw)
                        # dòng phụ đề chia theo khoảng ngừng của bản gốc (sau cắt mọi khoảng ngừng <= 0,25s)
                        cues = build_cues(text, words, raw_dur)
                        dur, cuts, k = await trim_silence(raw, mp3, raw_dur, self.audio_dir)
                    finally:
                        raw.unlink(missing_ok=True)

                    def m(t: float) -> float:
                        return round(min(dur, remap_time(t, cuts) * k), 3)

                    words = [(m(s), m(e), w) for s, e, w in words]
                    cues = [(m(s), m(e), t) for s, e, t in cues]
                    trim_note = f" (cắt lặng {raw_dur:.1f}s → {dur:.1f}s)"
                else:
                    mp3.write_bytes(audio)
                    dur = await asyncio.to_thread(ff.probe_duration, mp3)
                    cues = build_cues(text, words, dur)
                srt = self.audio_dir / f"{name}.srt"
                srt.write_text(cues_to_srt(cues), encoding="utf-8")
                # mốc thời gian từng từ -> phụ đề "viral" hiện 2-4 chữ một ở bước Ghép video
                (self.audio_dir / f"{name}.words.json").write_text(
                    json.dumps([[round(s, 3), round(e, 3), w] for s, e, w in words], ensure_ascii=False),
                    encoding="utf-8")
                project_store.set_scene_audio(self.project_id, index, mp3, srt, round(dur, 2))
                v = int(time.time())  # chống cache trình duyệt khi tạo lại
                self.patch_scene(
                    index, status="done", progress=100, duration=round(dur, 2),
                    audio_url=f"/media/{self.project_id}/audio/{name}.mp3?v={v}",
                    srt_url=f"/media/{self.project_id}/audio/{name}.srt?v={v}",
                )
                self.log(f"[Luồng {worker}] Xong cảnh #{index}: {dur:.1f}s audio{trim_note}, {len(cues)} dòng phụ đề "
                         f"({time.monotonic() - t0:.1f}s)", "success")
                return True
            except asyncio.CancelledError:
                self.patch_scene(index, status="pending", progress=0)
                raise
            except Exception as e:
                msg = str(e) or e.__class__.__name__
                self.patch_scene(index, status="error", progress=0, error=msg[:200])
                self.log(f"[Luồng {worker}] Cảnh #{index} thất bại: {msg}", "error")
                return False
            finally:
                slots.put_nowait(worker)

    async def _run(self) -> None:
        self.log(f"Tạo voice {len(self.scenes)} cảnh · giọng {self.voice} · tốc độ {self.rate} · "
                 f"{self.concurrency} luồng · cắt khoảng lặng {'bật' if self.trim_silence else 'tắt'} · project {self.project_id}")
        sem = asyncio.Semaphore(self.concurrency)
        slots: asyncio.Queue = asyncio.Queue()
        for i in range(1, self.concurrency + 1):
            slots.put_nowait(i)
        scenes = list(self.scenes.values())
        self._tasks = [asyncio.create_task(self._process(s, sem, slots)) for s in scenes]
        results = await asyncio.gather(*self._tasks, return_exceptions=True)

        # lượt cứu: dịch vụ hay chặn khi gọi dồn dập -> nghỉ một lúc rồi đọc lại từng cảnh lỗi, 1 luồng
        retry = [s for s, r in zip(scenes, results) if r is False]
        if retry and not self._stopped:
            self.log(f"{len(retry)} cảnh lỗi — nghỉ 8s rồi thử lại lần lượt từng cảnh (1 luồng)...", "warn")
            for _ in range(16):  # nghỉ 8s, vẫn phản hồi nút Dừng
                if self._stopped:
                    break
                await asyncio.sleep(0.5)
            if not self._stopped:
                one, slot = asyncio.Semaphore(1), asyncio.Queue()
                slot.put_nowait(1)
                self._tasks = [asyncio.create_task(self._process(s, one, slot, retries=config.TTS_MAX_RETRIES + 2))
                               for s in retry]
                again = await asyncio.gather(*self._tasks, return_exceptions=True)
                fixed = {s["index"]: r for s, r in zip(retry, again)}
                results = [fixed.get(s["index"], r) for s, r in zip(scenes, results)]

        ok = sum(1 for r in results if r is True)
        failed = sum(1 for r in results if r is False)
        if self._stopped:
            self.log(f"Đã dừng. Thành công {ok}, lỗi {failed}, bỏ dở {len(results) - ok - failed}.", "warn")
            self.set_status("stopped")
        else:
            total = sum(s["duration"] or 0 for s in self.scenes.values())
            self.log(f"Hoàn tất voice: {ok} thành công, {failed} lỗi · tổng {total:.1f}s audio.",
                     "success" if failed == 0 else "warn")
            self.set_status("done")
