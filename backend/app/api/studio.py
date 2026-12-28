"""Các bước sản xuất: kịch bản AI (1) -> [ảnh/video: api/jobs.py] -> giọng đọc (3) -> ghép video (4)."""
import asyncio
import uuid

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import check_own_project, check_quota, current_user, is_running
from app.api.schemas import RenderRequest, ScriptImport, ScriptRequest, VoiceRequest
from app.core import config
from app.services import render, script_ai, shorts, voice
from app.services.jobs import manager
from app.stores import project_store
from app.stores.user_store import CurrentUser

router = APIRouter(tags=["studio"])


@router.get("/api/script/options")
async def script_options():
    return {"styles": script_ai.styles_public(), "engine": script_ai.active_engine()}


@router.post("/api/script")
async def create_script(req: ScriptRequest, user: CurrentUser = Depends(current_user)):
    try:
        return await script_ai.generate_script(req.topic, req.num_scenes, req.language, req.style)
    except Exception as e:
        raise HTTPException(502, f"Tạo kịch bản thất bại: {e}")


@router.post("/api/script/import")
async def import_script(req: ScriptImport, user: CurrentUser = Depends(current_user)):
    """Lưu kịch bản dán từ JSON thành dự án nháp (nguồn "import"); lô Ảnh/Video sau đó sẽ thay thế nháp này."""
    scenes = sorted(enumerate(req.scenes), key=lambda x: (x[1].scene_number is None, x[1].scene_number or 0, x[0]))
    scenes = [{"scene_number": i, "narration": s.narration, "image_prompt": s.image_prompt}
              for i, (_, s) in enumerate(scenes, start=1)]
    project_id = uuid.uuid4().hex[:12]
    await asyncio.to_thread(
        project_store.create_project, project_id, [s["image_prompt"] for s in scenes], user_id=user.id,
        media_type=None, model=None, aspect_ratio=None, title=req.title.strip(),
        narrations=[s["narration"] for s in scenes], topic=req.topic, language=req.language,
        script_source=script_ai.IMPORT_SOURCE, character_sheet=req.character_sheet,
    )
    return {"project_id": project_id, "title": req.title.strip(), "language": req.language,
            "source": script_ai.IMPORT_SOURCE, "warning": None, "scenes": scenes,
            "character_sheet": (req.character_sheet or "").strip() or None}


@router.get("/api/voices")
async def list_voices():
    return voice.VOICES


@router.post("/api/voice")
async def create_voice(req: VoiceRequest, user: CurrentUser = Depends(check_quota)):
    if req.project_id:
        await check_own_project(req.project_id, user)
        if is_running("voice", req.project_id):
            raise HTTPException(409, "Project này đang tạo voice")
    task = manager.add(voice.VoiceTask(
        project_id=req.project_id, items=[i.model_dump() for i in req.items],
        voice=req.voice, rate=req.rate, concurrency=req.concurrency, user_id=user.id,
        trim_silence=req.trim_silence,
    ))
    return {"job_id": task.id, "project_id": task.project_id}


@router.get("/api/render/assets")
async def render_assets(user: CurrentUser = Depends(current_user)):
    """Thư mục nhạc nền / SFX / lớp phủ có thể chọn (nằm trong backend/assets/)."""
    return {kind: shorts.list_asset_dirs(kind) for kind in ("music", "sfx", "overlays")}


@router.post("/api/render")
async def create_render(req: RenderRequest, user: CurrentUser = Depends(check_quota)):
    await check_own_project(req.project_id, user)
    if not (config.MEDIA_DIR / req.project_id).is_dir():
        raise HTTPException(404, "Không tìm thấy project")
    if is_running("render", req.project_id):
        raise HTTPException(409, "Project này đang được ghép video")
    opts = shorts.RenderOptions(**{f: getattr(req, f) for f in shorts.RenderOptions.FLAGS},
                                music_dir=req.music_dir, sfx_dir=req.sfx_dir)
    for kind, name in (("music", req.music_dir), ("sfx", req.sfx_dir)):
        if name is not None and shorts.resolve_asset_dir(kind, name) is None:
            raise HTTPException(400, f"Không tìm thấy thư mục {kind}: {name!r}")
    if opts.advanced:
        task = shorts.ShortsRenderTask(req.project_id, req.aspect_ratio, req.subtitles, req.motion, req.concurrency,
                                       opts, user_id=user.id)
    else:  # tắt hết hiệu ứng Viral -> pipeline cũ
        task = render.RenderTask(req.project_id, req.aspect_ratio, req.subtitles, req.motion, req.concurrency,
                                 user_id=user.id)
    manager.add(task)
    return {"job_id": task.id, "project_id": task.project_id, "aspect_ratio": task.aspect}
