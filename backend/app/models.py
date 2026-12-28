"""Các bảng: `users`, `projects`, `scenes`, `task_runs`.

Quan hệ:
    users 1 ─── n projects 1 ─── n scenes
    users 1 ─── n task_runs   (lịch sử mọi tác vụ chạy nền, dùng cho thống kê & hạn mức)


Đường dẫn file lưu tương đối so với thư mục media/ (vd. "ab12cd34ef56/scene_001.jpg"),
URL công khai tương ứng là "/media/<đường dẫn>".

Cột chứa chữ do người dùng/AI viết dùng Unicode/UnicodeText -> NVARCHAR trên SQL Server, giữ đủ dấu tiếng Việt.
Mã, đường dẫn và trạng thái chỉ có ký tự ASCII nên dùng String (VARCHAR).
"""
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Unicode, UnicodeText, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(Unicode(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(100))  # bcrypt
    full_name: Mapped[str] = mapped_column(Unicode(120), default="")
    role: Mapped[str] = mapped_column(String(10), default="user")  # user | admin
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    projects: Mapped[list["Project"]] = relationship(back_populates="owner")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # = job_id lô Ảnh/Video = tên thư mục media
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(Unicode(300), default="")
    topic: Mapped[str | None] = mapped_column(UnicodeText)
    language: Mapped[str | None] = mapped_column(String(8))
    style: Mapped[str | None] = mapped_column(String(40))
    character_sheet: Mapped[str | None] = mapped_column(UnicodeText)  # mô tả nhân vật cố định (tiếng Anh)
    script_source: Mapped[str | None] = mapped_column(String(20))  # gemini | groq | cloudflare | mock | manual | import

    media_type: Mapped[str | None] = mapped_column(String(10))  # image | video
    model: Mapped[str | None] = mapped_column(String(60))
    aspect_ratio: Mapped[str | None] = mapped_column(String(8))
    voice: Mapped[str | None] = mapped_column(String(60))

    final_video_path: Mapped[str | None] = mapped_column(String(300))
    final_srt_path: Mapped[str | None] = mapped_column(String(300))
    final_duration: Mapped[float | None] = mapped_column(Float)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    owner: Mapped[User | None] = relationship(back_populates="projects")
    scenes: Mapped[list["Scene"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True, order_by="Scene.index",
    )


class Scene(Base):
    __tablename__ = "scenes"
    __table_args__ = (UniqueConstraint("project_id", "index", name="uq_scene_project_index"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    index: Mapped[int] = mapped_column(Integer)  # số thứ tự cảnh, bắt đầu từ 1

    image_prompt: Mapped[str | None] = mapped_column(UnicodeText)
    narration: Mapped[str | None] = mapped_column(UnicodeText)

    media_path: Mapped[str | None] = mapped_column(String(300))
    media_type: Mapped[str | None] = mapped_column(String(10))
    media_status: Mapped[str | None] = mapped_column(String(12))  # pending | done | error
    media_error: Mapped[str | None] = mapped_column(Unicode(300))

    audio_path: Mapped[str | None] = mapped_column(String(300))
    srt_path: Mapped[str | None] = mapped_column(String(300))
    audio_duration: Mapped[float | None] = mapped_column(Float)

    project: Mapped[Project] = relationship(back_populates="scenes")


class TaskRun(Base):
    """Nhật ký 1 lần chạy tác vụ nền (tạo media / voice / ghép video)."""

    __tablename__ = "task_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # = job_id
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    project_id: Mapped[str | None] = mapped_column(String(32), index=True)  # không FK: giữ lịch sử khi xoá dự án
    kind: Mapped[str] = mapped_column(String(10))  # media | voice | render
    detail: Mapped[str | None] = mapped_column(Unicode(120))  # model / giọng đọc / tỉ lệ khung hình
    status: Mapped[str] = mapped_column(String(10), default="running")  # running | done | stopped | error
    scene_count: Mapped[int] = mapped_column(Integer, default=0)
    ok_count: Mapped[int] = mapped_column(Integer, default=0)
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[float | None] = mapped_column(Float)
