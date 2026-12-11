"""Truy cập dữ liệu dự án (SQLite) — được gọi từ các tác vụ nền và API.

Mỗi hàm mở 1 phiên ngắn; thao tác đều rất nhỏ nên gọi trực tiếp trong event loop là đủ nhanh.
"""
import json
import re
import shutil
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core import config
from app.core.database import session_scope
from app.models import Project, Scene, utcnow

MEDIA_RE = re.compile(r"^scene_(\d{3})\.(png|jpg|jpeg|webp|mp4)$", re.I)


def rel(path: Path) -> str:
    return path.relative_to(config.MEDIA_DIR).as_posix()


def url(rel_path: str | None) -> str | None:
    """URL công khai kèm ?v=mtime để trình duyệt không dùng bản cache cũ; None nếu file không còn."""
    if not rel_path:
        return None
    f = config.MEDIA_DIR / rel_path
    if not f.is_file():
        return None
    return f"/media/{rel_path}?v={int(f.stat().st_mtime)}"


def _scene(s, project_id: str, index: int) -> Scene:
    sc = s.scalar(select(Scene).where(Scene.project_id == project_id, Scene.index == index))
    if sc is None:
        sc = Scene(project_id=project_id, index=index)
        s.add(sc)
    return sc


def _touch(s, project_id: str) -> None:
    p = s.get(Project, project_id)
    if p:
        p.updated_at = utcnow()


# ---------------------------------------------------------------- ghi ---


def create_project(project_id: str, prompts: list[str], *, user_id: int | None = None, media_type: str | None,
                   model: str | None, aspect_ratio: str | None,
                   title: str | None = None, narrations: list[str] | None = None, topic: str | None = None,
                   language: str | None = None, style: str | None = None, script_source: str | None = None,
                   character_sheet: str | None = None) -> None:
    narrations = narrations or []
    with session_scope() as s:
        p = Project(
            id=project_id, user_id=user_id, title=(title or "").strip() or f"Lô {len(prompts)} cảnh · {model}",
            topic=topic, language=language, style=style, character_sheet=(character_sheet or "").strip() or None,
            script_source=script_source or ("manual" if not narrations else None),
            media_type=media_type, model=model, aspect_ratio=aspect_ratio,
        )
        for i, prompt in enumerate(prompts, start=1):
            p.scenes.append(Scene(
                index=i, image_prompt=prompt, media_status="pending",
                narration=narrations[i - 1].strip() if i - 1 < len(narrations) and narrations[i - 1] else None,
            ))
        s.add(p)


def delete_draft(project_id: str, user_id: int | None) -> bool:
    """Xoá dự án NHÁP (kịch bản nhập từ JSON, chưa từng chạy lô ảnh, chưa có ảnh/voice/video) của đúng người dùng."""
    with session_scope() as s:
        p = s.get(Project, project_id)
        if (not p or p.user_id != user_id or p.media_type is not None or p.final_video_path
                or any(sc.media_path or sc.audio_path for sc in p.scenes)):
            return False
    return delete_project(project_id)


def ensure_project(project_id: str, title: str | None = None, user_id: int | None = None) -> None:
    with session_scope() as s:
        if s.get(Project, project_id) is None:
            s.add(Project(id=project_id, user_id=user_id, title=title or f"Dự án {project_id}", script_source="manual"))


def set_scene_media(project_id: str, index: int, *, path: Path | None = None, media_type: str | None = None,
                    status: str, error: str | None = None) -> None:
    with session_scope() as s:
        sc = _scene(s, project_id, index)
        sc.media_status = status
        sc.media_error = error
        if path is not None:
            sc.media_path, sc.media_type = rel(path), media_type
        _touch(s, project_id)


def save_narrations(project_id: str, items: list[dict], voice: str) -> None:
    """Lưu lời thoại (người dùng có thể đã sửa) trước khi tạo voice; xoá liên kết audio của cảnh không còn."""
    keep = {it["index"] for it in items}
    with session_scope() as s:
        p = s.get(Project, project_id)
        p.voice = voice
        for it in items:
            sc = _scene(s, project_id, it["index"])
            sc.narration = it["text"]
            sc.audio_path = sc.srt_path = None
            sc.audio_duration = None
        for sc in s.scalars(select(Scene).where(Scene.project_id == project_id)):
            if sc.index not in keep:
                sc.audio_path = sc.srt_path = None
                sc.audio_duration = None
        p.final_video_path = p.final_srt_path = None  # audio đổi -> video cũ không còn khớp
        p.final_duration = None
        p.updated_at = utcnow()


def set_scene_audio(project_id: str, index: int, mp3: Path, srt: Path, duration: float) -> None:
    with session_scope() as s:
        sc = _scene(s, project_id, index)
        sc.audio_path, sc.srt_path, sc.audio_duration = rel(mp3), rel(srt), duration
        _touch(s, project_id)


def set_final(project_id: str, video: Path, srt: Path | None, duration: float) -> None:
    with session_scope() as s:
        p = s.get(Project, project_id)
        if p:
            p.final_video_path = rel(video)
            p.final_srt_path = rel(srt) if srt else None
            p.final_duration = duration
            p.updated_at = utcnow()


def update_title(project_id: str, title: str) -> bool:
    with session_scope() as s:
        p = s.get(Project, project_id)
        if not p:
            return False
        p.title = title.strip()[:300]
        return True


def delete_project(project_id: str) -> bool:
    with session_scope() as s:
        p = s.get(Project, project_id)
        if p:
            s.delete(p)
    folder = config.MEDIA_DIR / project_id
    existed = folder.is_dir()
    if existed:
        shutil.rmtree(folder, ignore_errors=True)
    return bool(p) or existed


# ---------------------------------------------------------------- đọc ---


def _iso(dt) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:  # SQLite không lưu múi giờ -> giá trị gốc là UTC
        return dt.isoformat() + "Z"
    return dt.isoformat()


def owner_of(project_id: str) -> tuple[bool, int | None]:
    """(có tồn tại, user_id chủ sở hữu)."""
    with session_scope() as s:
        uid = s.scalar(select(Project.user_id).where(Project.id == project_id))
        exists = uid is not None or s.get(Project, project_id) is not None
        return exists, uid


def _summary(p: Project) -> dict:
    scenes = p.scenes
    thumb = next((sc for sc in scenes if sc.media_path and url(sc.media_path)), None)
    return {
        "project_id": p.id, "user_id": p.user_id, "title": p.title, "topic": p.topic, "language": p.language, "style": p.style,
        "script_source": p.script_source, "character_sheet": p.character_sheet,
        "media_type": p.media_type, "model": p.model, "aspect_ratio": p.aspect_ratio, "voice": p.voice,
        "created_at": _iso(p.created_at), "updated_at": _iso(p.updated_at),
        "scene_count": len(scenes),
        "media_count": sum(1 for sc in scenes if sc.media_path),
        "narration_count": sum(1 for sc in scenes if sc.narration),
        "audio_count": sum(1 for sc in scenes if sc.audio_path),
        "thumbnail_url": url(thumb.media_path) if thumb else None,
        "thumbnail_type": thumb.media_type if thumb else None,
        "final_video_url": url(p.final_video_path),
        "final_srt_url": url(p.final_srt_path),
        "final_duration": p.final_duration,
    }


def list_projects(user_id: int | None = None) -> list[dict]:
    """Dự án của 1 người dùng; user_id=None -> tất cả (admin)."""
    with session_scope() as s:
        q = select(Project).options(selectinload(Project.scenes)).order_by(Project.created_at.desc())
        if user_id is not None:
            q = q.where(Project.user_id == user_id)
        return [_summary(p) for p in s.scalars(q)]


def get_project(project_id: str) -> dict | None:
    with session_scope() as s:
        p = s.scalar(select(Project).options(selectinload(Project.scenes)).where(Project.id == project_id))
        if not p:
            return None
        d = _summary(p)
        d["scenes"] = [{
            "index": sc.index, "image_prompt": sc.image_prompt, "narration": sc.narration,
            "media_url": url(sc.media_path), "media_type": sc.media_type if url(sc.media_path) else None,
            "media_status": sc.media_status, "media_error": sc.media_error,
            "audio_url": url(sc.audio_path), "srt_url": url(sc.srt_path), "audio_duration": sc.audio_duration,
        } for sc in p.scenes]
        return d


def count() -> int:
    with session_scope() as s:
        return s.scalar(select(func.count()).select_from(Project)) or 0


# ------------------------------------------- nhập dữ liệu cũ từ media/ ---


def sync_from_disk() -> int:
    """Đưa các thư mục media/{id} tạo trước khi có database vào bảng projects (chạy lúc khởi động)."""
    from datetime import datetime, timezone

    added = 0
    with session_scope() as s:
        known = set(s.scalars(select(Project.id)))
        for d in sorted(config.MEDIA_DIR.iterdir()):
            if not d.is_dir() or d.name in known:
                continue
            meta, narr = {}, {}
            if (d / "prompts.json").is_file():
                meta = json.loads((d / "prompts.json").read_text(encoding="utf-8"))
            if (d / "audio" / "narration.json").is_file():
                narr = json.loads((d / "audio" / "narration.json").read_text(encoding="utf-8"))
            files = [f for f in d.rglob("*") if f.is_file()]
            created = datetime.fromtimestamp(min((f.stat().st_mtime for f in files), default=d.stat().st_mtime),
                                             tz=timezone.utc)
            prompts = meta.get("prompts", [])
            p = Project(
                id=d.name, title=f"Lô {len(prompts) or '?'} cảnh · {meta.get('model', 'không rõ')} (nhập lại)",
                media_type=meta.get("media_type"), model=meta.get("model"), aspect_ratio=meta.get("aspect_ratio"),
                voice=narr.get("voice"), script_source="manual", created_at=created, updated_at=created,
            )
            scenes: dict[int, Scene] = {}

            def sc(i: int) -> Scene:
                if i not in scenes:
                    scenes[i] = Scene(index=i)
                return scenes[i]

            for i, prompt in enumerate(prompts, start=1):
                sc(i).image_prompt = prompt
            for it in narr.get("items", []):
                sc(it["index"]).narration = it["text"]
            for f in d.iterdir():
                m = MEDIA_RE.match(f.name)
                if m:
                    x = sc(int(m.group(1)))
                    x.media_path, x.media_type, x.media_status = rel(f), "video" if f.suffix == ".mp4" else "image", "done"
            for f in (d / "audio").glob("scene_*.mp3") if (d / "audio").is_dir() else []:
                x = sc(int(f.stem.split("_")[1]))
                x.audio_path = rel(f)
                if f.with_suffix(".srt").is_file():
                    x.srt_path = rel(f.with_suffix(".srt"))
            if (d / "final_video.mp4").is_file():
                p.final_video_path = rel(d / "final_video.mp4")
                if (d / "final_video.srt").is_file():
                    p.final_srt_path = rel(d / "final_video.srt")
            p.scenes = [scenes[k] for k in sorted(scenes)]
            s.add(p)
            added += 1
    return added
