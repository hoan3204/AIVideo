"""AutoVideo Studio — Backend FastAPI.

Chạy:  uvicorn main:app --reload --port 8000
"""
import asyncio
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from starlette.websockets import WebSocketState

import config
import project_store
import render
import script_ai
import voice
from database import init_db
from jobs import manager


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    added = project_store.sync_from_disk()
    if added:
        print(f"[db] Đã nhập {added} dự án cũ từ media/ vào SQLite")
    yield
    manager.stop_all()


app = FastAPI(title="AutoVideo Studio API", version="0.3.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/media", StaticFiles(directory=config.MEDIA_DIR), name="media")


class ScriptMeta(BaseModel):
    """Kịch bản gắn với lô ảnh (từ tab Tạo Kịch Bản AI) -> lưu vào bảng projects/scenes."""
    title: str | None = Field(None, max_length=300)
    topic: str | None = Field(None, max_length=2000)
    language: str | None = Field(None, max_length=8)
    style: str | None = Field(None, max_length=40)
    source: str | None = Field(None, max_length=20)
    narrations: list[str] | None = Field(None, max_length=500)


class JobRequest(BaseModel):
    prompts: list[str] = Field(min_length=1, max_length=500)
    model: str = "flux-schnell"
    script: ScriptMeta | None = None
    media_type: Literal["image", "video"] = "image"
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    concurrency: int = Field(3, ge=1, le=config.MAX_CONCURRENCY)

    @field_validator("prompts")
    @classmethod
    def _clean(cls, v: list[str]) -> list[str]:
        v = [p.strip() for p in v if p and p.strip()]
        if not v:
            raise ValueError("Danh sách prompt rỗng")
        return v


class ScriptRequest(BaseModel):
    topic: str = Field(min_length=3, max_length=2000)
    num_scenes: int = Field(5, ge=1, le=30)
    language: Literal["vi", "en"] = "vi"
    style: str = "storytelling"


class VoiceItem(BaseModel):
    index: int = Field(ge=1, le=999)
    text: str = Field(min_length=1, max_length=5000)


class VoiceRequest(BaseModel):
    project_id: str | None = Field(None, pattern=r"^[a-f0-9]{12}$")
    items: list[VoiceItem] = Field(min_length=1, max_length=500)
    voice: str = "vi-VN-HoaiMyNeural"
    rate: int = Field(0, ge=-50, le=50)
    concurrency: int = Field(3, ge=1, le=8)

    @field_validator("voice")
    @classmethod
    def _voice(cls, v: str) -> str:
        if v not in voice.VOICE_IDS:
            raise ValueError("Giọng đọc không hợp lệ")
        return v

    @field_validator("items")
    @classmethod
    def _items(cls, v: list[VoiceItem]) -> list[VoiceItem]:
        v = [VoiceItem(index=i.index, text=" ".join(i.text.split())) for i in v if i.text.strip()]
        if not v:
            raise ValueError("Không có lời thoại nào")
        if len({i.index for i in v}) != len(v):
            raise ValueError("Số thứ tự cảnh bị trùng")
        return v


class RenderRequest(BaseModel):
    project_id: str = Field(pattern=r"^[a-f0-9]{12}$")
    aspect_ratio: Literal["auto", "16:9", "9:16"] = "auto"
    subtitles: bool = True
    motion: bool = True
    concurrency: int = Field(config.RENDER_CONCURRENCY, ge=1, le=4)


def _running(kind: str, project_id: str) -> bool:
    return any(j.status == "running" and j.kind == kind and j.project_id == project_id for j in manager.jobs.values())


# ------------------------------------------------------------------ REST ---


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "mode": config.APP_MODE,
        "max_concurrency": config.MAX_CONCURRENCY,
        "providers": {
            "mock": True,
            "pollinations": True,
            "imagen": bool(config.GEMINI_API_KEY),
            "huggingface": bool(config.HF_TOKEN),
            "video": config.video_provider(),
            "script": "gemini" if config.GEMINI_API_KEY else "mock",
        },
        "running_jobs": sum(1 for j in manager.jobs.values() if j.status == "running"),
    }


@app.post("/api/jobs")
async def create_job(req: JobRequest):
    job = manager.create(
        prompts=req.prompts, model=req.model, media_type=req.media_type,
        aspect_ratio=req.aspect_ratio, concurrency=req.concurrency,
        script=req.script.model_dump() if req.script else None,
    )
    return {"job_id": job.id, "project_id": job.project_id}


@app.get("/api/jobs")
async def list_jobs():
    return [
        {"job_id": j.id, "project_id": j.project_id, "kind": j.kind, "status": j.status,
         "model": getattr(j, "model", None), "scenes": len(j.scenes), "created_at": j.created_at}
        for j in reversed(manager.jobs.values())
    ]


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str):
    job = manager.get(job_id)
    if not job:
        raise HTTPException(404, "Không tìm thấy job")
    return job.to_dict()


@app.post("/api/jobs/{job_id}/stop")
async def stop_job(job_id: str):
    job = manager.get(job_id)
    if not job:
        raise HTTPException(404, "Không tìm thấy job")
    job.stop()
    return {"job_id": job.id, "status": "stopping" if job.status == "running" else job.status}


# ---- Phần 1: Kịch bản AI ----


@app.get("/api/script/options")
async def script_options():
    return {"styles": script_ai.styles_public(), "engine": "gemini" if config.GEMINI_API_KEY else "mock"}


@app.post("/api/script")
async def create_script(req: ScriptRequest):
    try:
        return await script_ai.generate_script(req.topic, req.num_scenes, req.language, req.style)
    except Exception as e:
        raise HTTPException(502, f"Tạo kịch bản thất bại: {e}")


# ---- Phần 2: Voice ----


@app.get("/api/voices")
async def list_voices():
    return voice.VOICES


@app.post("/api/voice")
async def create_voice(req: VoiceRequest):
    if req.project_id and _running("voice", req.project_id):
        raise HTTPException(409, "Project này đang tạo voice")
    task = manager.add(voice.VoiceTask(
        project_id=req.project_id, items=[i.model_dump() for i in req.items],
        voice=req.voice, rate=req.rate, concurrency=req.concurrency,
    ))
    return {"job_id": task.id, "project_id": task.project_id}


# ---- Phần 3: Ghép video ----


def _running_any(project_id: str) -> bool:
    return any(j.status == "running" and j.project_id == project_id for j in manager.jobs.values())


def _check_id(project_id: str) -> None:
    if not project_id.isalnum() or len(project_id) > 32:
        raise HTTPException(400, "project_id không hợp lệ")


class ProjectPatch(BaseModel):
    title: str = Field(min_length=1, max_length=300)


@app.get("/api/projects")
async def projects():
    items = await asyncio.to_thread(project_store.list_projects)
    for p in items:
        p["running"] = _running_any(p["project_id"])
    return items


@app.get("/api/projects/{project_id}")
async def project_detail(project_id: str):
    _check_id(project_id)
    d = await asyncio.to_thread(project_store.get_project, project_id)
    if not d:
        raise HTTPException(404, "Không tìm thấy project")
    d["running"] = _running_any(project_id)
    return d


@app.patch("/api/projects/{project_id}")
async def rename_project(project_id: str, body: ProjectPatch):
    _check_id(project_id)
    if not project_store.update_title(project_id, body.title):
        raise HTTPException(404, "Không tìm thấy project")
    return {"project_id": project_id, "title": body.title.strip()}


@app.delete("/api/projects/{project_id}")
async def delete_project(project_id: str):
    _check_id(project_id)
    if _running_any(project_id):
        raise HTTPException(409, "Dự án đang có tác vụ chạy — hãy dừng trước khi xoá")
    if not await asyncio.to_thread(project_store.delete_project, project_id):
        raise HTTPException(404, "Không tìm thấy project")
    return {"deleted": project_id}


@app.post("/api/render")
async def create_render(req: RenderRequest):
    if not (config.MEDIA_DIR / req.project_id).is_dir():
        raise HTTPException(404, "Không tìm thấy project")
    if _running("render", req.project_id):
        raise HTTPException(409, "Project này đang được ghép video")
    task = render.RenderTask(req.project_id, req.aspect_ratio, req.subtitles, req.motion, req.concurrency)
    manager.add(task)
    return {"job_id": task.id, "project_id": task.project_id, "aspect_ratio": task.aspect}


# ------------------------------------------------------------- WebSocket ---


async def _pump(ws: WebSocket, q: asyncio.Queue, first: list[dict], until_job_end: bool):
    """Gửi sự kiện từ queue tới client; đồng thời phát hiện client ngắt kết nối."""

    async def sender():
        for ev in first:
            await ws.send_json(ev)
            if until_job_end and ev["type"] == "job" and ev["status"] != "running":
                return
        while True:
            ev = await q.get()
            await ws.send_json(ev)
            if until_job_end and ev["type"] == "job" and ev["status"] != "running":
                return

    async def receiver():
        while True:
            msg = await ws.receive_text()
            if msg == "ping":
                await ws.send_json({"type": "pong"})

    tasks = [asyncio.create_task(sender()), asyncio.create_task(receiver())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def _safe_close(ws: WebSocket) -> None:
    """Đóng socket nếu còn mở; bỏ qua lỗi khi client đã ngắt trước."""
    if ws.client_state == WebSocketState.CONNECTED and ws.application_state == WebSocketState.CONNECTED:
        try:
            await ws.close()
        except Exception:
            pass


@app.websocket("/ws/jobs/{job_id}")
async def ws_job(ws: WebSocket, job_id: str):
    job = manager.get(job_id)
    await ws.accept()
    if not job:
        await ws.send_json({"type": "log", "level": "error", "message": f"Job {job_id} không tồn tại", "ts": ""})
        await ws.close(code=4404)
        return
    q, snapshot = job.subscribe()  # gửi lại lịch sử để client kết nối muộn không mất log
    try:
        await _pump(ws, q, snapshot, until_job_end=True)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        job.unsubscribe(q)
        await _safe_close(ws)


@app.websocket("/ws")
async def ws_all(ws: WebSocket):
    """Kênh chung: nhận sự kiện của mọi job (mỗi sự kiện có thêm job_id)."""
    await ws.accept()
    q = manager.subscribe_all()
    try:
        await _pump(ws, q, [{"type": "hello", "mode": config.APP_MODE}], until_job_end=False)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        manager.unsubscribe_all(q)
        await _safe_close(ws)
