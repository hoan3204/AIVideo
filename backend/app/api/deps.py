"""Dependency dùng chung cho các router: xác thực JWT, phân quyền, hạn mức, quyền sở hữu dự án/job."""
import asyncio

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core import config, security
from app.services.jobs import BaseTask, manager
from app.stores import project_store, task_store, user_store
from app.stores.user_store import CurrentUser

bearer = HTTPBearer(auto_error=False)


# ------------------------------------------------------------ xác thực ---


def user_from_token(token: str | None) -> CurrentUser | None:
    if not token:
        return None
    uid = security.decode_token(token)
    if uid is None:
        return None
    u = user_store.get(uid)
    return u if u and u.is_active else None


async def current_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer)) -> CurrentUser:
    if cred is None:
        raise HTTPException(401, "Chưa đăng nhập", headers={"WWW-Authenticate": "Bearer"})
    uid = security.decode_token(cred.credentials)
    if uid is None:
        raise HTTPException(401, "Phiên đăng nhập không hợp lệ hoặc đã hết hạn", headers={"WWW-Authenticate": "Bearer"})
    u = await asyncio.to_thread(user_store.get, uid)
    if u is None:
        raise HTTPException(401, "Tài khoản không tồn tại", headers={"WWW-Authenticate": "Bearer"})
    if not u.is_active:
        raise HTTPException(403, "Tài khoản đã bị khoá — liên hệ quản trị viên")
    return u


async def require_admin(user: CurrentUser = Depends(current_user)) -> CurrentUser:
    if not user.is_admin:
        raise HTTPException(403, "Chỉ quản trị viên được thực hiện thao tác này")
    return user


def quota_info(user: CurrentUser) -> dict:
    used = task_store.count_recent(user.id)
    limit = 0 if user.is_admin else config.DAILY_TASK_QUOTA
    return {"used_24h": used, "limit_24h": limit, "remaining": None if limit == 0 else max(0, limit - used)}


async def check_quota(user: CurrentUser = Depends(current_user)) -> CurrentUser:
    """Chặn khi người dùng thường đã dùng hết hạn mức tác vụ trong 24 giờ."""
    q = await asyncio.to_thread(quota_info, user)
    if q["limit_24h"] and q["used_24h"] >= q["limit_24h"]:
        raise HTTPException(429, f"Đã dùng hết hạn mức {q['limit_24h']} tác vụ / 24 giờ. Vui lòng thử lại sau.")
    return user


# ------------------------------------------------------ quyền sở hữu ---


def is_running(kind: str, project_id: str) -> bool:
    return any(j.status == "running" and j.kind == kind and j.project_id == project_id for j in manager.jobs.values())


def get_own_job(job_id: str, user: CurrentUser) -> BaseTask:
    """Lấy job; người dùng thường chỉ thấy job của mình (trả 404 để không lộ sự tồn tại)."""
    job = manager.get(job_id)
    if not job or (not user.is_admin and job.user_id != user.id):
        raise HTTPException(404, "Không tìm thấy job")
    return job


async def check_own_project(project_id: str, user: CurrentUser) -> None:
    """Dự án phải tồn tại và thuộc về người dùng (admin được truy cập mọi dự án)."""
    exists, owner = await asyncio.to_thread(project_store.owner_of, project_id)
    if not exists or (not user.is_admin and owner != user.id):
        raise HTTPException(404, "Không tìm thấy project")


def has_running_task(project_id: str) -> bool:
    return any(j.status == "running" and j.project_id == project_id for j in manager.jobs.values())


def validate_project_id(project_id: str) -> None:
    if not project_id.isalnum() or len(project_id) > 32:
        raise HTTPException(400, "project_id không hợp lệ")
