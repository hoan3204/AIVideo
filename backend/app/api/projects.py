"""Quản lý dự án: danh sách, chi tiết, đổi tên, xoá."""
import asyncio

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import check_own_project, current_user, has_running_task, validate_project_id
from app.api.schemas import ProjectPatch
from app.stores import project_store
from app.stores.user_store import CurrentUser

router = APIRouter(tags=["projects"])


@router.get("/api/projects")
async def projects(all: bool = False, user: CurrentUser = Depends(current_user)):
    """Dự án của tôi; admin truyền ?all=true để xem toàn hệ thống."""
    items = await asyncio.to_thread(project_store.list_projects, None if (all and user.is_admin) else user.id)
    for p in items:
        p["running"] = has_running_task(p["project_id"])
    return items


@router.get("/api/projects/{project_id}")
async def project_detail(project_id: str, user: CurrentUser = Depends(current_user)):
    validate_project_id(project_id)
    await check_own_project(project_id, user)
    d = await asyncio.to_thread(project_store.get_project, project_id)
    if not d:
        raise HTTPException(404, "Không tìm thấy project")
    d["running"] = has_running_task(project_id)
    return d


@router.patch("/api/projects/{project_id}")
async def rename_project(project_id: str, body: ProjectPatch, user: CurrentUser = Depends(current_user)):
    validate_project_id(project_id)
    await check_own_project(project_id, user)
    if not project_store.update_title(project_id, body.title):
        raise HTTPException(404, "Không tìm thấy project")
    return {"project_id": project_id, "title": body.title.strip()}


@router.delete("/api/projects/{project_id}")
async def delete_project(project_id: str, user: CurrentUser = Depends(current_user)):
    validate_project_id(project_id)
    await check_own_project(project_id, user)
    if has_running_task(project_id):
        raise HTTPException(409, "Dự án đang có tác vụ chạy — hãy dừng trước khi xoá")
    if not await asyncio.to_thread(project_store.delete_project, project_id):
        raise HTTPException(404, "Không tìm thấy project")
    return {"deleted": project_id}
