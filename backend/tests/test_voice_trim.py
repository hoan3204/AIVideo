"""Cắt khoảng lặng sau khi tạo giọng: tính đoạn bị cắt, dời mốc thời gian, chạy thật với FFmpeg."""
import asyncio
import subprocess

import pytest

from app.services import ff, voice


def test_silence_cuts_rules():
    dur = 6.0
    sil = [(0.0, 0.6), (1.3, 1.5), (2.2, 2.5), (3.2, 4.2), (5.0, None)]
    cuts = voice.silence_cuts(sil, dur)
    assert cuts == [(0.0, pytest.approx(0.5)), (pytest.approx(2.45), 2.5), (pytest.approx(3.45), 4.2),
                    (pytest.approx(5.1), 6.0)]  # 0,2s giữa câu giữ nguyên


def test_remap_time_monotonic():
    cuts = [(0.0, 0.5), (3.45, 4.2)]
    assert voice.remap_time(0.6, cuts) == pytest.approx(0.1)
    assert voice.remap_time(3.3, cuts) == pytest.approx(2.8)
    assert voice.remap_time(3.8, cuts) == pytest.approx(2.95)   # trong đoạn bị cắt -> dồn về đầu đoạn
    assert voice.remap_time(4.2, cuts) == pytest.approx(2.95)
    assert voice.remap_time(4.5, cuts) == pytest.approx(3.25)


def _tone_with_gaps(path, gaps):
    """gaps = [đầu, giữa..., cuối]; giữa các khoảng lặng là tiếng 0,7s."""
    n = len(gaps)
    g = ";".join(f"[s{i}]atrim=0:{d}[g{i}]" for i, d in enumerate(gaps))
    chain = "".join(f"[g{i}]" + (f"[t{i}]" if i < n - 1 else "") for i in range(n))
    fc = (f"[0]asplit={n - 1}" + "".join(f"[t{i}]" for i in range(n - 1)) + ";"
          f"[1]asplit={n}" + "".join(f"[s{i}]" for i in range(n)) + f";{g};{chain}concat=n={2 * n - 1}:v=0:a=1")
    subprocess.run([ff.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "sine=f=440:d=0.7:sample_rate=24000",
                    "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-filter_complex", fc,
                    "-c:a", "libmp3lame", "-b:a", "48k", str(path)], check=True)


def test_trim_silence_ffmpeg(tmp_path):
    gaps = [0.6, 0.2, 0.4, 1.5, 0.9]
    src, dst = tmp_path / "raw.mp3", tmp_path / "out.mp3"
    _tone_with_gaps(src, gaps)
    dur = ff.probe_duration(src)
    new_dur, cuts, k = asyncio.run(voice.trim_silence(src, dst, dur, tmp_path))

    # 4 tiếng 0,7s + đầu/cuối 0,1 + 0,2 + 0,25 + 0,25
    assert new_dur == pytest.approx(4 * 0.7 + 0.1 + 0.2 + 0.25 + 0.25 + 0.1, abs=0.06)
    kept = [d for d in (s[1] - s[0] for s in ff.detect_silences(dst, -40, 0.05) if s[1]) ]
    assert max(kept) <= voice.TRIM_GAP + 0.02

    # đầu tiếng thứ 4 (sau khoảng 1,5s) trong file gốc -> đúng chỗ tiếng bắt đầu trong file đã cắt
    t_src = 0.6 + 0.7 + 0.2 + 0.7 + 0.4 + 0.7 + 1.5
    t_dst = 0.1 + 0.7 + 0.2 + 0.7 + 0.25 + 0.7 + 0.25
    assert voice.remap_time(t_src, cuts) * k == pytest.approx(t_dst, abs=0.04)
