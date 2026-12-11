"""Ghép video "Viral Shorts": các hàm lập kế hoạch + chạy FFmpeg thật trên dự án giả lập (ảnh mock, audio tổng hợp)."""
import json
import random
import subprocess

import pytest

from app.core import config
from app.services import ff, shorts
from app.services.voice import cues_to_srt
from tests.conftest import wait_job

NARRATIONS = [
    "Hắn mở cửa phòng 404. Bên trong là chính hắn, đang ngủ say trên giường cũ.",
    "Mọi thứ trong phòng phủ một lớp bụi dày. Đồng hồ trên tường chạy ngược, kim giây run rẩy.",
    "Hắn bỗng hét lên kinh hoàng. Sự thật là hắn đã chết từ ba mươi năm trước.",
]


# ------------------------------------------------------------ đơn vị ---


def test_plan_shots_splits_long_scenes_into_varied_shots():
    for dur in (3.1, 4.9, 5.1, 7.4, 9.9):
        shots = shorts.plan_shots(dur, seq=1, split=True, motion=True, hook_frame=False)
        assert abs(sum(d for _, d in shots) - dur) < 1e-6
        assert all(shorts.SHOT_MIN <= d <= shorts.SHOT_MAX for _, d in shots), (dur, shots)
        assert all(a[0] != b[0] for a, b in zip(shots, shots[1:]))  # khung liền nhau luôn khác nhau
    assert len(shorts.plan_shots(2.8, seq=0, split=True, motion=True, hook_frame=False)) == 1
    hook = shorts.plan_shots(6, seq=0, split=True, motion=True, hook_frame=True)
    assert hook[0] == ("hook", shorts.HOOK_FRAME_SECONDS)


def test_viral_chunks_show_two_to_four_words():
    words = [(i * 0.3, i * 0.3 + 0.25, w) for i, w in enumerate("một hai ba bốn năm sáu bảy tám chín".split())]
    chunks = shorts.viral_chunks(words)
    assert all(2 <= len(c[2]) <= 4 for c in chunks)
    assert [w for c in chunks for w in c[2]] == [w for _, _, w in words]
    assert all(a[1] <= b[0] + 1e-9 for a, b in zip(chunks, chunks[1:]))  # không chồng lên nhau


def test_chunks_never_cross_punctuation_and_hide_it():
    text = "Không phải người yêu cũ, không phải sếp. Mà là bạn."
    raw = [(i * 0.3, i * 0.3 + 0.25, w.strip(",.").lower()) for i, w in enumerate(text.split())]  # như edge-tts
    words = shorts.attach_punctuation(raw, text)
    assert [w for _, _, w in words] == text.split()
    chunks = [c[2] for c in shorts.viral_chunks(words)]
    # vế 5 chữ -> 3 + 2 (không bao giờ 4 + 1); không cụm nào vắt qua dấu phẩy / dấu chấm; dấu câu bị ẩn
    assert chunks == [["Không", "phải", "người"], ["yêu", "cũ"], ["không", "phải", "sếp"], ["Mà", "là", "bạn"]]


def test_hook_line_is_short():
    long = ("Người làm tổn thương bạn nhiều nhất không phải người yêu cũ, không phải sếp. "
            "Mà là người trong gương.")
    assert shorts.hook_line(long) == "Người làm tổn thương bạn nhiều nhất…"
    assert shorts.hook_line("Hắn đã chết, ba mươi năm trước. Rồi sao?") == "Hắn đã chết"


def test_timeline_caps_total_under_60s_with_max_tempo():
    def plans(voice):
        return [shorts.ScenePlan(index=i, seq=i - 1, media=None, audio=None, text="", raw_words=[], raw_cues=[],
                                 audio_dur=voice, end=voice) for i in range(1, 7)]

    ps = plans(9.5)  # 57s giọng + nghỉ/chuyển cảnh -> phải tăng tốc
    tempo = shorts.plan_timeline(ps, transition=1 / 3, padding=0.4, cap=True)
    total = shorts.snap(ps, 30, 1 / 3)
    assert 1.0 < tempo <= shorts.MAX_TEMPO and total <= shorts.MAX_TOTAL_SECONDS + 0.05
    ps = plans(20)  # quá dài: chỉ tăng tối đa 1,15x
    assert shorts.plan_timeline(ps, transition=1 / 3, padding=0.4, cap=True) == shorts.MAX_TEMPO
    ps = plans(5)
    assert shorts.plan_timeline(ps, transition=1 / 3, padding=0.4, cap=True) == 1.0


def test_transition_matches_emotion():
    rng = random.Random(1)
    assert shorts.pick_transition("Hắn bỗng hét lên, máu chảy khắp sàn.", rng) in ("fadewhite", "pixelize")
    assert shorts.pick_transition("Cô ngồi khóc một mình, nước mắt rơi trong im lặng.", rng) == "fadeblack"
    assert shorts.pick_transition("Anh bước vào thư viện cũ.", rng) in ("zoomin", "smoothleft")


def test_ass_highlights_keywords_and_has_progress_bar():
    ass = shorts.build_ass(720, 1280, viral=[(1.0, 1.6, ["sự", "thật", "về", "Minh"])], classic=[],
                           nouns={"minh"}, hook=(0.9, "Hắn đã chết 30 năm."), total=10.0, progress_bar=True)
    assert "PlayResY: 1280" in ass and "Style: Viral,Arial" in ass
    assert "\\clip(0,0,0," in ass and "\\t(0,10000," in ass                  # thanh tiến trình chạy hết video
    assert f"{{\\c{shorts.YELLOW}}}THẬT" in ass                              # 1 từ khoá vàng mỗi cụm
    assert f"{{\\c{shorts.YELLOW}}}MINH" not in ass
    assert "Dialogue: 2,0:00:00.00,0:00:00.90,Hook" in ass                   # chữ hook hiện ngay từ 0s
    assert f"{{\\c{shorts.YELLOW}}}30" in ass and f"{{\\c{shorts.YELLOW}}}CHẾT" in ass


def test_asset_dirs_cannot_escape(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ASSETS_DIR", tmp_path)
    (tmp_path / "music" / "horror").mkdir(parents=True)
    (tmp_path / "music" / "horror" / "a.mp3").write_bytes(b"x")
    assert shorts.resolve_asset_dir("music", "horror") == (tmp_path / "music" / "horror").resolve()
    assert shorts.resolve_asset_dir("music", "..") is None
    assert shorts.resolve_asset_dir("music", None) is None
    assert shorts.list_asset_dirs("music") == [{"id": "horror", "label": "horror (1 file)", "files": 1}]


# ------------------------------------------------------- tích hợp FFmpeg ---


def _make_voice(project_id: str, n: int, voice_seconds: float = 3.0, lead: float = 0.6, tail: float = 0.8):
    """audio/scene_XXX.mp3 có khoảng lặng đầu/cuối + .srt + .words.json + narration.json như bước Voice."""
    audio = config.MEDIA_DIR / project_id / "audio"
    audio.mkdir(parents=True, exist_ok=True)
    items = []
    for i in range(1, n + 1):
        text = NARRATIONS[(i - 1) % len(NARRATIONS)]
        items.append({"index": i, "text": text})
        mp3 = audio / f"scene_{i:03d}.mp3"
        subprocess.run([ff.ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        f"sine=f={220 + 60 * i}:d={voice_seconds}", "-af",
                        f"volume=0.4,adelay={int(lead * 1000)}:all=1,apad=pad_dur={tail}", "-ar", "44100",
                        str(mp3)], check=True)
        toks = text.split()
        step = voice_seconds / len(toks)
        words = [[round(lead + k * step, 3), round(lead + (k + 0.9) * step, 3), t.strip(".,")]
                 for k, t in enumerate(toks)]
        (audio / f"scene_{i:03d}.words.json").write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
        (audio / f"scene_{i:03d}.srt").write_text(
            cues_to_srt([(lead, lead + voice_seconds, text)]), encoding="utf-8")
    (audio / "narration.json").write_text(
        json.dumps({"voice": "x", "rate": "+0%", "items": items}, ensure_ascii=False), encoding="utf-8")


ALL_ON = {f: True for f in shorts.RenderOptions.FLAGS}


@pytest.mark.parametrize("opts", [ALL_ON, {"transitions": True}, {"viral_subs": True, "shake": True}])
def test_viral_render_end_to_end(client, make_user, run_batch, opts):
    h, _ = make_user()
    body = {"prompts": ["a", "b", "c"], "model": "mock-image", "media_type": "image", "aspect_ratio": "9:16"}
    r = client.post("/api/jobs", json=body, headers=h)
    pid = r.json()["project_id"]
    assert wait_job(client, h, r.json()["job_id"])["status"] == "done"
    _make_voice(pid, 3)

    r = client.post("/api/render", json={"project_id": pid, "aspect_ratio": "9:16", **opts}, headers=h)
    assert r.status_code == 200, r.text
    job = wait_job(client, h, r.json()["job_id"], timeout=180)
    errors = [lg["message"] for lg in client.get(f"/api/jobs/{r.json()['job_id']}", headers=h).json()["scenes"]
              if lg.get("error")]
    assert job["status"] == "done", (job, errors)
    res = job["result"]
    assert (res["width"], res["height"]) == (720, 1280)
    if opts.get("trim_silence"):
        # 9s giọng + ~1,5s nghỉ/chuyển cảnh; khoảng lặng 0,6s đầu + 0,8s cuối mỗi cảnh đã bị cắt
        assert res["duration"] < 3 * 3.0 + 2.0, res["duration"]
    else:
        assert res["duration"] > 3 * (0.6 + 3.0 + 0.8)
    final = config.MEDIA_DIR / pid / "final_video.mp4"
    assert abs(ff.probe_duration(final) - res["duration"]) < 0.2
    if opts.get("viral_subs") or opts.get("hook_frame"):
        ass = (config.MEDIA_DIR / pid / "render" / "subs.ass").read_text(encoding="utf-8")
        assert "Dialogue:" in ass


def test_music_and_sfx_folders_are_used(client, make_user, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ASSETS_DIR", tmp_path)
    for rel, src in (("music/calm/track.mp3", "sine=f=180:d=5"), ("sfx/pack/whoosh_1.wav", "anoisesrc=d=0.5"),
                     ("sfx/pack/boom.wav", "sine=f=50:d=1")):
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([ff.ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", src, str(f)], check=True)
    h, _ = make_user()
    assets = client.get("/api/render/assets", headers=h).json()
    assert assets["music"] == [{"id": "calm", "label": "calm (1 file)", "files": 1}]
    assert assets["sfx"][0]["id"] == "pack"

    r = client.post("/api/jobs", json={"prompts": ["a", "b"], "model": "mock-image", "aspect_ratio": "9:16"},
                    headers=h)
    pid = r.json()["project_id"]
    wait_job(client, h, r.json()["job_id"])
    _make_voice(pid, 2)
    r = client.post("/api/render", json={"project_id": pid, "audio_mix": True, "transitions": True,
                                         "music_dir": "calm", "sfx_dir": "pack"}, headers=h)
    job_id = r.json()["job_id"]
    assert wait_job(client, h, job_id, timeout=180)["status"] == "done"
    from app.services.jobs import manager

    logs = [lg["message"] for lg in manager.jobs[job_id].logs]
    final = config.MEDIA_DIR / pid / "final_video.mp4"
    assert final.exists() and ff.probe_duration(final) > 6
    assert any("Nhạc nền: track.mp3" in m and "ducking" in m for m in logs), logs
    assert any(m.startswith("SFX: 1 whoosh") and "tổng hợp sẵn" not in m for m in logs), logs


def test_bad_asset_dir_is_rejected(client, make_user, run_batch):
    h, _ = make_user()
    pid = run_batch(h, n=1)
    r = client.post("/api/render", json={"project_id": pid, "audio_mix": True, "music_dir": "khong-co"}, headers=h)
    assert r.status_code == 400
    r = client.post("/api/render", json={"project_id": pid, "music_dir": "../x"}, headers=h)
    assert r.status_code == 422
