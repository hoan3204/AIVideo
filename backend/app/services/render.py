"""Ghép video hậu kỳ bằng FFmpeg (imageio-ffmpeg).

Pipeline cho project media/{project_id}/:
  1. Mỗi cảnh có audio/scene_XXX.mp3 -> 1 đoạn render/seg_XXX.mp4 dài đúng bằng audio (+ khoảng nghỉ ngắn):
       - ảnh tĩnh: hiệu ứng Ken Burns (zoom vào / zoom ra / pan trái-phải luân phiên)
       - clip video: lặp lại / cắt cho khớp độ dài audio
       - phụ đề scene_XXX.srt được "đốt" vào hình (libass), fade in/out giữa các cảnh
  2. Nối các đoạn thành final_video.mp4 (+ final_video.srt tổng hợp).
"""
import asyncio
import math
import re
import shutil
import subprocess
import time
from pathlib import Path

from PIL import Image

from app.core import config
from app.services import ff, providers
from app.services.jobs import BaseTask
from app.services.voice import cues_to_srt, parse_srt
from app.stores import project_store

MEDIA_RE = re.compile(r"^scene_(\d{3})\.(png|jpg|jpeg|webp|mp4)$", re.I)
AUDIO_RE = re.compile(r"^scene_(\d{3})\.mp3$", re.I)
VIDEO_EXT = {".mp4"}


def _url(project_id: str, rel: str, path: Path) -> str:
    return f"/media/{project_id}/{rel}?v={int(path.stat().st_mtime)}"


def project_assets(project_id: str) -> dict:
    """Liệt kê tài nguyên của project theo từng cảnh."""
    root = config.MEDIA_DIR / project_id
    if not root.is_dir():
        raise FileNotFoundError(project_id)
    scenes: dict[int, dict] = {}

    def sc(i: int) -> dict:
        return scenes.setdefault(i, {"index": i, "media_url": None, "media_type": None,
                                     "audio_url": None, "srt_url": None})

    for f in root.iterdir():
        m = MEDIA_RE.match(f.name)
        if m and f.is_file():
            s = sc(int(m.group(1)))
            s["media_url"] = _url(project_id, f.name, f)
            s["media_type"] = "video" if f.suffix.lower() in VIDEO_EXT else "image"
            s["_media"] = f
    audio_dir = root / "audio"
    if audio_dir.is_dir():
        for f in audio_dir.iterdir():
            m = AUDIO_RE.match(f.name)
            if m:
                s = sc(int(m.group(1)))
                s["audio_url"] = _url(project_id, f"audio/{f.name}", f)
                s["_audio"] = f
                srt = f.with_suffix(".srt")
                if srt.exists():
                    s["srt_url"] = _url(project_id, f"audio/{srt.name}", srt)
                    s["_srt"] = srt
    final = root / "final_video.mp4"
    narration = audio_dir / "narration.json"
    return {
        "project_id": project_id,
        "scenes": [scenes[k] for k in sorted(scenes)],
        "final_video_url": _url(project_id, "final_video.mp4", final) if final.exists() else None,
        "narration": narration.read_text(encoding="utf-8") if narration.exists() else None,
        "updated_at": max((f.stat().st_mtime for f in root.rglob("*") if f.is_file()), default=root.stat().st_mtime),
    }


# --------------------------------------------------------------- render ---

SIZES = {"16:9": (1280, 720), "9:16": (720, 1280)}


def detect_aspect(assets: dict) -> str:
    for s in assets["scenes"]:
        f: Path | None = s.get("_media")
        if not f:
            continue
        try:
            if f.suffix.lower() in VIDEO_EXT:
                size = ff.probe_video_size(f)
            else:
                with Image.open(f) as im:
                    size = im.size
        except Exception:
            size = None
        if size:
            return "9:16" if size[1] > size[0] else "16:9"
    return "16:9"


def _ken_burns(effect: int, frames: int) -> tuple[str, str, str]:
    """Biểu thức zoompan (z, x, y) cho 4 kiểu chuyển động luân phiên."""
    p = f"(on/{max(frames - 1, 1)})"  # 0 -> 1 theo thời gian
    cx, cy = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    if effect == 0:  # zoom vào
        return f"1+0.18*{p}", cx, cy
    if effect == 1:  # zoom ra
        return f"1.18-0.18*{p}", cx, cy
    if effect == 2:  # pan trái -> phải
        return "1.15", f"(iw-iw/zoom)*{p}", cy
    return "1.15", f"(iw-iw/zoom)*(1-{p})", cy  # pan phải -> trái


def _sub_style(aspect: str) -> str:
    size = 17 if aspect == "16:9" else 10  # đơn vị theo PlayResY=288 mặc định của libass với SRT
    margin = 22 if aspect == "16:9" else 40
    return (f"FontName=Arial,FontSize={size},Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
            f"BackColour=&H80000000,BorderStyle=1,Outline=1.6,Shadow=0.8,Alignment=2,MarginV={margin}")


class RenderTask(BaseTask):
    kind = "render"

    def __init__(self, project_id: str, aspect_ratio: str, subtitles: bool, motion: bool, concurrency: int,
                 user_id: int | None = None):
        super().__init__(project_id, user_id)
        self.assets = project_assets(project_id)
        self.aspect = detect_aspect(self.assets) if aspect_ratio == "auto" else aspect_ratio
        self.subtitles = subtitles
        self.motion = motion
        self.concurrency = max(1, min(concurrency, 4))
        self.render_dir = self.out_dir / "render"
        self.fps = config.RENDER_FPS
        self._procs: set[subprocess.Popen] = set()
        self.items = [s for s in self.assets["scenes"] if s.get("_audio")]
        self.scenes = {
            s["index"]: {"index": s["index"], "status": "pending", "progress": 0, "duration": None,
                         "media_type": s["media_type"], "error": None}
            for s in self.items
        }

    def detail(self) -> str:
        return f"{self.aspect} · phụ đề {'bật' if self.subtitles else 'tắt'} · motion {'bật' if self.motion else 'tắt'}"

    # ---------------------------------------------------------- ffmpeg ---
    def on_stop(self) -> None:
        for p in list(self._procs):
            try:
                p.kill()
            except Exception:
                pass

    async def _ffmpeg(self, args: list[str], cwd: Path, total: float | None = None, index: int | None = None):
        loop = asyncio.get_running_loop()
        last = [-1]

        def progress(frac: float):
            pct = int(frac * 100)
            if index is not None and pct != last[0]:
                last[0] = pct
                loop.call_soon_threadsafe(lambda: self.patch_scene(index, progress=min(pct, 99)))

        holder: list[subprocess.Popen] = []

        def started(p: subprocess.Popen):
            holder.append(p)
            self._procs.add(p)

        try:
            await asyncio.to_thread(ff.run_ffmpeg, args, cwd, total, progress, started)
        finally:
            for p in holder:
                self._procs.discard(p)
                if p.poll() is None:  # bị huỷ giữa chừng
                    p.kill()

    def _segment_args(self, scene: dict, seq: int, dur: float, media: Path, srt_name: str | None) -> list[str]:
        w, h = SIZES[self.aspect]
        fps = self.fps
        frames = math.ceil(dur * fps)
        fade = min(0.35, dur / 4)
        is_video = media.suffix.lower() in VIDEO_EXT

        if is_video:
            inputs = ["-stream_loop", "-1", "-i", str(media)]
            v = f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps={fps}"
        elif self.motion:
            # phóng to ảnh trước khi zoompan để chuyển động mượt (giảm rung do làm tròn toạ độ)
            k = 3 if self.aspect == "16:9" else 2
            z, x, y = _ken_burns(seq % 4, frames)
            inputs = ["-i", str(media)]
            v = (f"[0:v]scale={w * k}:{h * k}:force_original_aspect_ratio=increase,crop={w * k}:{h * k},setsar=1,"
                 f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={w}x{h}:fps={fps}")
        else:
            inputs = ["-loop", "1", "-framerate", str(fps), "-i", str(media)]
            v = f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"

        if srt_name:
            v += f",subtitles=filename='{srt_name}':force_style='{_sub_style(self.aspect)}'"
        v += f",fade=t=in:st=0:d={fade:.2f},fade=t=out:st={dur - fade:.3f}:d={fade:.2f},format=yuv420p[v]"
        a = (f"[1:a]aresample=44100,aformat=channel_layouts=stereo,apad,"
             f"afade=t=in:st=0:d=0.05,afade=t=out:st={dur - 0.15:.3f}:d=0.15[a]")
        out = self.render_dir / f"seg_{scene['index']:03d}.mp4"
        return [
            *inputs, "-i", str(scene["_audio"]),
            "-filter_complex", f"{v};{a}", "-map", "[v]", "-map", "[a]",
            "-t", f"{dur:.3f}", "-r", str(fps),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2",
            str(out),
        ]

    async def _render_scene(self, scene: dict, seq: int, sem: asyncio.Semaphore) -> tuple[int, float] | None:
        index = scene["index"]
        async with sem:
            try:
                self.patch_scene(index, status="processing", progress=0, error=None)
                t0 = time.monotonic()
                audio_dur = await asyncio.to_thread(ff.probe_duration, scene["_audio"])
                dur = audio_dur + config.RENDER_SCENE_PADDING
                media: Path | None = scene.get("_media")
                if media is None:  # chưa có ảnh/clip cho cảnh này -> ảnh giữ chỗ
                    media = self.render_dir / f"placeholder_{index:03d}.png"
                    await asyncio.to_thread(providers.render_mock_image, media, index,
                                            "Chưa có ảnh/clip cho cảnh này", self.aspect, "PLACEHOLDER")
                    self.log(f"Cảnh #{index}: không tìm thấy ảnh/clip → dùng ảnh giữ chỗ", "warn")

                srt_name = None
                if self.subtitles and scene.get("_srt"):
                    # copy phụ đề vào thư mục render, chạy FFmpeg với cwd đó -> tránh lỗi escape đường dẫn Windows
                    srt_name = f"sub_{index:03d}.srt"
                    shutil.copyfile(scene["_srt"], self.render_dir / srt_name)

                kind = "clip" if media.suffix.lower() in VIDEO_EXT else ("ảnh + Ken Burns" if self.motion else "ảnh")
                self.log(f"Render cảnh #{index} ({kind}) · {audio_dur:.2f}s audio → đoạn {dur:.2f}s")
                self.patch_scene(index, duration=round(dur, 2))
                await self._ffmpeg(self._segment_args(scene, seq, dur, media, srt_name), self.render_dir, dur, index)
                self.patch_scene(index, status="done", progress=100)
                self.log(f"Xong cảnh #{index} sau {time.monotonic() - t0:.1f}s", "success")
                return index, dur
            except asyncio.CancelledError:
                self.patch_scene(index, status="pending", progress=0)
                raise
            except Exception as e:
                msg = str(e) or e.__class__.__name__
                self.patch_scene(index, status="error", progress=0, error=msg[:200])
                self.log(f"Cảnh #{index} render thất bại: {msg}", "error")
                return None

    async def _run(self) -> None:
        if not self.items:
            self.log("Project chưa có file audio nào (audio/scene_XXX.mp3). Hãy tạo Voice trước.", "error")
            self.set_status("error")
            return
        w, h = SIZES[self.aspect]
        self.log(f"Ghép video project {self.project_id}: {len(self.items)} cảnh · {w}x{h}@{self.fps}fps · "
                 f"phụ đề {'BẬT' if self.subtitles else 'TẮT'} · Ken Burns {'BẬT' if self.motion else 'TẮT'} · "
                 f"{self.concurrency} luồng FFmpeg")
        if self.render_dir.exists():
            shutil.rmtree(self.render_dir, ignore_errors=True)
        self.render_dir.mkdir(parents=True, exist_ok=True)
        t0 = time.monotonic()

        sem = asyncio.Semaphore(self.concurrency)
        self._tasks = [asyncio.create_task(self._render_scene(s, seq, sem)) for seq, s in enumerate(self.items)]
        results = await asyncio.gather(*self._tasks, return_exceptions=True)
        if self._stopped:
            self.log("Đã dừng ghép video.", "warn")
            self.set_status("stopped")
            return
        segs = [r for r in results if isinstance(r, tuple)]
        if len(segs) != len(self.items):
            self.log(f"{len(self.items) - len(segs)} cảnh render lỗi → huỷ bước nối video.", "error")
            self.set_status("error")
            return

        # ---- nối các đoạn ----
        self.log("Đang nối các đoạn thành final_video.mp4 ...")
        segs.sort()
        (self.render_dir / "list.txt").write_text(
            "".join(f"file 'seg_{i:03d}.mp4'\n" for i, _ in segs), encoding="utf-8")
        total = sum(d for _, d in segs)
        tmp = self.render_dir / "final_tmp.mp4"
        try:
            await self._ffmpeg(
                ["-f", "concat", "-safe", "0", "-i", "list.txt", "-c:v", "copy",
                 "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", tmp.name],
                self.render_dir, total,
            )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            tmp.unlink(missing_ok=True)
            if self._stopped:  # FFmpeg bị kill do người dùng bấm Dừng
                self.log("Đã dừng ghép video.", "warn")
                self.set_status("stopped")
            else:
                self.log(f"Nối video thất bại: {e}", "error")
                self.set_status("error")
            return
        final = self.out_dir / "final_video.mp4"
        tmp.replace(final)

        # phụ đề tổng hợp (tải riêng nếu muốn đăng kèm YouTube)
        srt_parts, offset, n = [], 0.0, 1
        by_index = {s["index"]: s for s in self.items}
        for i, d in segs:
            srt = by_index[i].get("_srt")
            if srt:
                cues = parse_srt(srt.read_text(encoding="utf-8"))
                srt_parts.append(cues_to_srt(cues, offset, n))
                n += len(cues)
            offset += d
        final_srt = self.out_dir / "final_video.srt"
        final_srt.write_text("".join(srt_parts), encoding="utf-8")

        real = await asyncio.to_thread(ff.probe_duration, final)
        project_store.set_final(self.project_id, final, final_srt, round(real, 2))
        size_mb = final.stat().st_size / 1e6
        v = int(time.time())
        self.set_result(
            video_url=f"/media/{self.project_id}/final_video.mp4?v={v}",
            srt_url=f"/media/{self.project_id}/final_video.srt?v={v}",
            duration=round(real, 2), size_mb=round(size_mb, 2), width=w, height=h, scenes=len(segs),
        )
        self.log(f"Hoàn tất final_video.mp4: {real:.1f}s · {size_mb:.1f} MB · mất {time.monotonic() - t0:.1f}s",
                 "success")
        self.set_status("done")
