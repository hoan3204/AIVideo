"""Tác vụ nền: tạo ảnh/video hàng loạt, xem trạng thái, dừng, và kênh WebSocket realtime."""
import asyncio

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from starlette.websockets import WebSocketState

from app.api.deps import check_quota, current_user, get_own_job, has_running_task, user_from_token
from app.api.schemas import JobRequest
from app.core import config
from app.services import cf_usage
from app.services.jobs import manager
from app.stores import project_store
from app.stores.user_store import CurrentUser

router = APIRouter(tags=["jobs"])


@router.post("/api/jobs")
async def create_job(req: JobRequest, user: CurrentUser = Depends(check_quota)):
    job = manager.create(
        prompts=req.prompts, model=req.model, media_type=req.media_type,
        aspect_ratio=req.aspect_ratio, concurrency=req.concurrency,
        script=req.script.model_dump() if req.script else None, user_id=user.id, seed=req.seed,
    )
    draft = req.script.draft_project_id if req.script else None
    if draft and not has_running_task(draft):
        # Kịch bản nhập từ JSON đã lưu nháp -> lô này (cùng tiêu đề, lời thoại, nguồn) thay thế dự án nháp
        await asyncio.to_thread(project_store.delete_draft, draft, user.id)
    return {"job_id": job.id, "project_id": job.project_id}


@router.get("/api/jobs")
async def list_jobs(user: CurrentUser = Depends(current_user)):
    return [
        {"job_id": j.id, "project_id": j.project_id, "kind": j.kind, "status": j.status,
         "model": getattr(j, "model", None), "scenes": len(j.scenes), "created_at": j.created_at}
        for j in reversed(manager.jobs.values()) if user.is_admin or j.user_id == user.id
    ]


@router.get("/api/usage/cloudflare")
async def cloudflare_usage(user: CurrentUser = Depends(current_user)):
    """Số neuron Cloudflare (ước lượng) đã dùng hôm nay — reset 7h sáng giờ VN."""
    return {**cf_usage.snapshot(), "configured": bool(config.CF_ACCOUNT_ID and config.CF_API_TOKEN)}


@router.get("/api/jobs/{job_id}")
async def get_job(job_id: str, user: CurrentUser = Depends(current_user)):
    return get_own_job(job_id, user).to_dict()


@router.post("/api/jobs/{job_id}/stop")
async def stop_job(job_id: str, user: CurrentUser = Depends(current_user)):
    job = get_own_job(job_id, user)
    job.stop()
    return {"job_id": job.id, "status": "stopping" if job.status == "running" else job.status}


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


@router.websocket("/ws/jobs/{job_id}")
async def ws_job(ws: WebSocket, job_id: str, token: str | None = None):
    """Trình duyệt không gửi được header Authorization khi mở WebSocket -> token đi qua ?token=."""
    user = await asyncio.to_thread(user_from_token, token)
    await ws.accept()
    if user is None:
        await ws.send_json({"type": "log", "level": "error", "message": "Chưa đăng nhập hoặc phiên đã hết hạn", "ts": ""})
        await ws.close(code=4401)
        return
    job = manager.get(job_id)
    if job and not user.is_admin and job.user_id != user.id:
        job = None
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


@router.websocket("/ws")
async def ws_all(ws: WebSocket, token: str | None = None):
    """Kênh chung (chỉ admin): nhận sự kiện của mọi job (mỗi sự kiện có thêm job_id)."""
    user = await asyncio.to_thread(user_from_token, token)
    await ws.accept()
    if user is None or not user.is_admin:
        await ws.close(code=4403)
        return
    q = manager.subscribe_all()
    try:
        await _pump(ws, q, [{"type": "hello", "mode": config.APP_MODE}], until_job_end=False)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        manager.unsubscribe_all(q)
        await _safe_close(ws)
