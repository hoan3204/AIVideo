"""Đăng ký / đăng nhập / hồ sơ cá nhân (router /api/auth)."""
import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from app.api.deps import current_user, quota_info
from app.core import config, security
from app.stores import task_store, user_store
from app.stores.user_store import CurrentUser


# -------------------------------------------------------------- schemas ---


def _email(v: str) -> str:
    v = v.strip().lower()
    if not security.EMAIL_RE.match(v):
        raise ValueError("Email không hợp lệ")
    return v


def _password(v: str) -> str:
    problem = security.password_problem(v)
    if problem:
        raise ValueError(problem)
    return v


class RegisterRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)
    full_name: str = Field(min_length=1, max_length=120)

    @field_validator("email")
    @classmethod
    def _e(cls, v: str) -> str:
        return _email(v)

    @field_validator("password")
    @classmethod
    def _p(cls, v: str) -> str:
        return _password(v)

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Họ tên không được để trống")
        return v


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


class ProfilePatch(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(max_length=128)

    @field_validator("new_password")
    @classmethod
    def _p(cls, v: str) -> str:
        return _password(v)


# --------------------------------------------------------------- routes ---

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _token_response(u: CurrentUser) -> dict:
    return {
        "access_token": security.create_access_token(u.id, u.role),
        "token_type": "bearer",
        "expires_in": config.JWT_EXPIRE_MINUTES * 60,
        "user": user_store.get_public(u.id),
    }


@router.post("/register", status_code=201)
async def register(req: RegisterRequest):
    if not config.ALLOW_REGISTER:
        raise HTTPException(403, "Hệ thống đang tắt chức năng đăng ký")
    if await asyncio.to_thread(user_store.email_exists, req.email):
        raise HTTPException(409, "Email đã được sử dụng")
    pw_hash = await asyncio.to_thread(security.hash_password, req.password)
    u = await asyncio.to_thread(user_store.create, req.email, pw_hash, req.full_name)
    await asyncio.to_thread(user_store.touch_login, u.id)
    return _token_response(u)


@router.post("/login")
async def login(req: LoginRequest, request: Request):
    email = req.email.strip().lower()
    key = f"{request.client.host if request.client else '?'}|{email}"
    wait = security.login_limiter.retry_after(key)
    if wait:
        raise HTTPException(429, f"Sai mật khẩu quá nhiều lần. Thử lại sau {wait} giây.",
                            headers={"Retry-After": str(wait)})
    found = await asyncio.to_thread(user_store.get_by_email, email)
    ok = found is not None and await asyncio.to_thread(security.verify_password, req.password, found[1])
    if not ok:
        security.login_limiter.fail(key)
        raise HTTPException(401, "Email hoặc mật khẩu không đúng")
    user = found[0]
    if not user.is_active:
        raise HTTPException(403, "Tài khoản đã bị khoá — liên hệ quản trị viên")
    security.login_limiter.reset(key)
    await asyncio.to_thread(user_store.touch_login, user.id)
    return _token_response(user)


@router.get("/me")
async def me(user: CurrentUser = Depends(current_user)):
    data = await asyncio.to_thread(user_store.get_public, user.id)
    data["quota"] = await asyncio.to_thread(quota_info, user)
    return data


@router.patch("/me")
async def update_me(body: ProfilePatch, user: CurrentUser = Depends(current_user)):
    name = " ".join(body.full_name.split())
    if not name:
        raise HTTPException(422, "Họ tên không được để trống")
    return await asyncio.to_thread(user_store.update_profile, user.id, name)


@router.post("/change-password")
async def change_password(body: ChangePasswordRequest, user: CurrentUser = Depends(current_user)):
    current_hash = await asyncio.to_thread(user_store.password_hash_of, user.id)
    if not current_hash or not await asyncio.to_thread(security.verify_password, body.current_password, current_hash):
        raise HTTPException(400, "Mật khẩu hiện tại không đúng")
    if body.current_password == body.new_password:
        raise HTTPException(400, "Mật khẩu mới phải khác mật khẩu hiện tại")
    await asyncio.to_thread(user_store.set_password, user.id, security.hash_password(body.new_password))
    return {"ok": True}


@router.get("/me/stats")
async def my_stats(user: CurrentUser = Depends(current_user)):
    data = await asyncio.to_thread(task_store.stats, 14, user.id)
    data["recent_tasks"] = await asyncio.to_thread(task_store.recent, 20, user.id)
    return data
