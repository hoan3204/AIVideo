"""Bảng `projects` và `scenes`.

Đường dẫn file lưu tương đối so với thư mục media/ (vd. "ab12cd34ef56/scene_001.jpg"),
URL công khai tương ứng là "/media/<đường dẫn>".
"""
from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # = job_id lô Ảnh/Video = tên thư mục media
    title: Mapped[str] = mapped_column(String(300), default="")
    topic: Mapped[str | None] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(String(8))
    style: Mapped[str | None] = mapped_column(String(40))
    script_source: Mapped[str | None] = mapped_column(String(20))  # gemini | mock | manual

    media_type: Mapped[str | None] = mapped_column(String(10))  # image | video
    model: Mapped[str | None] = mapped_column(String(60))
    aspect_ratio: Mapped[str | None] = mapped_column(String(8))
    voice: Mapped[str | None] = mapped_column(String(60))

    final_video_path: Mapped[str | None] = mapped_column(String(300))
    final_srt_path: Mapped[str | None] = mapped_column(String(300))
    final_duration: Mapped[float | None] = mapped_column(Float)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    scenes: Mapped[list["Scene"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True, order_by="Scene.index",
    )


class Scene(Base):
    __tablename__ = "scenes"
    __table_args__ = (UniqueConstraint("project_id", "index", name="uq_scene_project_index"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    index: Mapped[int] = mapped_column(Integer)  # số thứ tự cảnh, bắt đầu từ 1

    image_prompt: Mapped[str | None] = mapped_column(Text)
    narration: Mapped[str | None] = mapped_column(Text)

    media_path: Mapped[str | None] = mapped_column(String(300))
    media_type: Mapped[str | None] = mapped_column(String(10))
    media_status: Mapped[str | None] = mapped_column(String(12))  # pending | done | error
    media_error: Mapped[str | None] = mapped_column(String(300))

    audio_path: Mapped[str | None] = mapped_column(String(300))
    srt_path: Mapped[str | None] = mapped_column(String(300))
    audio_duration: Mapped[float | None] = mapped_column(Float)

    project: Mapped[Project] = relationship(back_populates="scenes")
