"""Tiện ích FFmpeg: dùng binary đóng gói sẵn trong imageio-ffmpeg (không cần cài FFmpeg lên Windows).

Chạy FFmpeg bằng subprocess.Popen trong thread (asyncio.to_thread) thay vì asyncio subprocess,
vì event loop của uvicorn trên Windows có thể là SelectorEventLoop (không hỗ trợ subprocess).
"""
import re
import subprocess
import sys
from functools import lru_cache
from pathlib import Path
from typing import Callable

import imageio_ffmpeg

_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


class FFmpegError(Exception):
    pass


@lru_cache(maxsize=1)
def ffmpeg_exe() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()


def _hms(s: str) -> float:
    h, m, sec = s.split(":")
    return int(h) * 3600 + int(m) * 60 + float(sec)


def probe_duration(path: Path) -> float:
    """Độ dài chính xác (giây) bằng cách giải mã toàn bộ luồng (nhanh với file audio ngắn)."""
    p = subprocess.run(
        [ffmpeg_exe(), "-hide_banner", "-nostdin", "-i", str(path), "-map", "0:a:0?", "-map", "0:v:0?",
         "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW,
    )
    times = re.findall(r"time=(\d+:\d+:\d+(?:\.\d+)?)", p.stderr)
    if times:
        return _hms(times[-1])
    m = re.search(r"Duration: (\d+:\d+:\d+(?:\.\d+)?)", p.stderr)
    if m:
        return _hms(m.group(1))
    raise FFmpegError(f"Không đọc được độ dài của {path.name}")


def detect_silences(path: Path, noise_db: float = -42, min_seconds: float = 0.08) -> list[tuple[float, float | None]]:
    """Các đoạn im lặng (start, end) theo silencedetect; end=None nếu im lặng kéo tới hết file."""
    p = subprocess.run(
        [ffmpeg_exe(), "-hide_banner", "-nostdin", "-i", str(path),
         "-af", f"silencedetect=noise={noise_db}dB:d={min_seconds}", "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW,
    )
    out: list[tuple[float, float | None]] = []
    for kind, val in re.findall(r"silence_(start|end): (-?[\d.]+)", p.stderr):
        if kind == "start":
            out.append((max(0.0, float(val)), None))
        elif out and out[-1][1] is None:
            out[-1] = (out[-1][0], float(val))
    return out


def probe_video_size(path: Path) -> tuple[int, int] | None:
    p = subprocess.run(
        [ffmpeg_exe(), "-hide_banner", "-nostdin", "-i", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW,
    )
    m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", p.stderr)
    return (int(m.group(1)), int(m.group(2))) if m else None


def run_ffmpeg(
    args: list[str],
    cwd: Path,
    total_seconds: float | None = None,
    on_progress: Callable[[float], None] | None = None,
    on_start: Callable[[subprocess.Popen], None] | None = None,
) -> None:
    """Chạy FFmpeg (blocking — gọi qua asyncio.to_thread). Báo tiến độ 0..1 qua `-progress pipe:1`."""
    cmd = [ffmpeg_exe(), "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-progress", "pipe:1", "-nostats",
           *args]
    proc = subprocess.Popen(
        cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW,
    )
    if on_start:
        on_start(proc)
    assert proc.stdout is not None and proc.stderr is not None
    for line in proc.stdout:
        if on_progress and total_seconds and line.startswith("out_time_us="):
            try:
                us = int(line.split("=", 1)[1])
            except ValueError:
                continue
            on_progress(max(0.0, min(1.0, us / 1e6 / total_seconds)))
    err = proc.stderr.read()
    code = proc.wait()
    if code != 0:
        tail = " | ".join(err.strip().splitlines()[-3:]) if err.strip() else f"exit code {code}"
        raise FFmpegError(f"FFmpeg lỗi: {tail[:300]}")
