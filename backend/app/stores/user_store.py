"""Truy cập bảng `users`."""
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select

from app.core.database import session_scope
from app.models import Project, User, utcnow


@dataclass(frozen=True)
class CurrentUser:
    """Bản sao gọn của User (không gắn với phiên DB) để dùng trong request."""

    id: int
    email: str
    full_name: str
    role: str
    is_active: bool

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.isoformat() + ("Z" if dt.tzinfo is None else "")


def _cu(u: User) -> CurrentUser:
    return CurrentUser(u.id, u.email, u.full_name, u.role, u.is_active)


def to_public(u: User, project_count: int | None = None) -> dict:
    d = {
        "id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role, "is_active": u.is_active,
        "created_at": _iso(u.created_at), "last_login_at": _iso(u.last_login_at),
    }
    if project_count is not None:
        d["project_count"] = project_count
    return d


def get(user_id: int) -> CurrentUser | None:
    with session_scope() as s:
        u = s.get(User, user_id)
        return _cu(u) if u else None


def get_public(user_id: int) -> dict | None:
    with session_scope() as s:
        u = s.get(User, user_id)
        return to_public(u) if u else None


def get_by_email(email: str) -> tuple[CurrentUser, str] | None:
    """Trả về (user, password_hash) để kiểm tra đăng nhập."""
    with session_scope() as s:
        u = s.scalar(select(User).where(User.email == email.strip().lower()))
        return (_cu(u), u.password_hash) if u else None


def email_exists(email: str) -> bool:
    with session_scope() as s:
        return s.scalar(select(User.id).where(User.email == email.strip().lower())) is not None


def create(email: str, password_hash: str, full_name: str, role: str = "user") -> CurrentUser:
    with session_scope() as s:
        u = User(email=email.strip().lower(), password_hash=password_hash, full_name=full_name.strip(), role=role)
        s.add(u)
        s.flush()
        return _cu(u)


def touch_login(user_id: int) -> None:
    with session_scope() as s:
        u = s.get(User, user_id)
        if u:
            u.last_login_at = utcnow()


def update_profile(user_id: int, full_name: str) -> dict | None:
    with session_scope() as s:
        u = s.get(User, user_id)
        if not u:
            return None
        u.full_name = full_name.strip()
        return to_public(u)


def password_hash_of(user_id: int) -> str | None:
    with session_scope() as s:
        u = s.get(User, user_id)
        return u.password_hash if u else None


def set_password(user_id: int, password_hash: str) -> None:
    with session_scope() as s:
        u = s.get(User, user_id)
        if u:
            u.password_hash = password_hash


def list_all() -> list[dict]:
    with session_scope() as s:
        counts = dict(s.execute(select(Project.user_id, func.count()).group_by(Project.user_id)).all())
        return [to_public(u, counts.get(u.id, 0)) for u in s.scalars(select(User).order_by(User.id))]


def admin_update(user_id: int, *, role: str | None = None, is_active: bool | None = None) -> dict | None:
    with session_scope() as s:
        u = s.get(User, user_id)
        if not u:
            return None
        if role is not None:
            u.role = role
        if is_active is not None:
            u.is_active = is_active
        return to_public(u)


def count_admins(active_only: bool = True) -> int:
    with session_scope() as s:
        q = select(func.count()).select_from(User).where(User.role == "admin")
        if active_only:
            q = q.where(User.is_active)  # SQL Server không hiểu "IS 1"
        return s.scalar(q) or 0
