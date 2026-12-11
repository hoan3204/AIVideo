"""API quản trị (/api/admin): thống kê hệ thống, quản lý người dùng, nhật ký tác vụ."""
import asyncio
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.api.deps import require_admin
from app.stores import task_store, user_store
from app.stores.user_store import CurrentUser

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


class UserPatch(BaseModel):
    role: Literal["user", "admin"] | None = None
    is_active: bool | None = None


@router.get("/stats")
async def stats(days: int = Query(14, ge=1, le=90)):
    return await asyncio.to_thread(task_store.stats, days, None)


@router.get("/users")
async def users():
    return await asyncio.to_thread(user_store.list_all)


@router.patch("/users/{user_id}")
async def update_user(user_id: int, body: UserPatch, admin: CurrentUser = Depends(require_admin)):
    target = await asyncio.to_thread(user_store.get, user_id)
    if target is None:
        raise HTTPException(404, "Không tìm thấy người dùng")
    if user_id == admin.id and (body.role == "user" or body.is_active is False):
        raise HTTPException(400, "Không thể tự hạ quyền hoặc tự khoá tài khoản của chính mình")
    # luôn giữ lại ít nhất 1 admin đang hoạt động
    losing_admin = target.is_admin and target.is_active and (body.role == "user" or body.is_active is False)
    if losing_admin and await asyncio.to_thread(user_store.count_admins) <= 1:
        raise HTTPException(400, "Hệ thống phải còn ít nhất 1 quản trị viên đang hoạt động")
    return await asyncio.to_thread(user_store.admin_update, user_id, role=body.role, is_active=body.is_active)


@router.get("/tasks")
async def tasks(limit: int = Query(50, ge=1, le=500)):
    return await asyncio.to_thread(task_store.recent, limit, None)
