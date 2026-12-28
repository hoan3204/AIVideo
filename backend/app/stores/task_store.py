"""Bảng `task_runs`: nhật ký tác vụ nền — phục vụ hạn mức theo ngày và thống kê cho admin."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import Date, cast, func, select

from app.core.database import session_scope
from app.models import Project, Scene, TaskRun, User, utcnow
from app.stores.user_store import _iso


def start(task_id: str, *, user_id: int | None, project_id: str | None, kind: str, detail: str | None,
          scene_count: int) -> None:
    with session_scope() as s:
        s.add(TaskRun(id=task_id, user_id=user_id, project_id=project_id, kind=kind, detail=(detail or "")[:120],
                      scene_count=scene_count, status="running"))


def finish(task_id: str, *, status: str, ok: int, failed: int) -> None:
    with session_scope() as s:
        t = s.get(TaskRun, task_id)
        if not t:
            return
        t.status = status
        t.ok_count, t.error_count = ok, failed
        t.finished_at = utcnow()
        started = t.started_at if t.started_at.tzinfo else t.started_at.replace(tzinfo=timezone.utc)
        t.duration_seconds = round((t.finished_at - started).total_seconds(), 2)


def mark_interrupted() -> int:
    """Lúc khởi động: tác vụ còn 'running' trong DB là do server tắt giữa chừng."""
    with session_scope() as s:
        rows = list(s.scalars(select(TaskRun).where(TaskRun.status == "running")))
        for t in rows:
            t.status = "stopped"
            t.finished_at = utcnow()
        return len(rows)


def count_recent(user_id: int, hours: int = 24) -> int:
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    with session_scope() as s:
        return s.scalar(select(func.count()).select_from(TaskRun)
                        .where(TaskRun.user_id == user_id, TaskRun.started_at >= since)) or 0


def _row(t: TaskRun, email: str | None = None) -> dict:
    return {
        "job_id": t.id, "user_id": t.user_id, "user_email": email, "project_id": t.project_id, "kind": t.kind,
        "detail": t.detail, "status": t.status, "scene_count": t.scene_count, "ok_count": t.ok_count,
        "error_count": t.error_count, "started_at": _iso(t.started_at), "finished_at": _iso(t.finished_at),
        "duration_seconds": t.duration_seconds,
    }


def recent(limit: int = 50, user_id: int | None = None) -> list[dict]:
    with session_scope() as s:
        q = (select(TaskRun, User.email).join(User, User.id == TaskRun.user_id, isouter=True)
             .order_by(TaskRun.started_at.desc()).limit(limit))
        if user_id is not None:
            q = q.where(TaskRun.user_id == user_id)
        return [_row(t, email) for t, email in s.execute(q)]


def stats(days: int = 14, user_id: int | None = None) -> dict:
    """Số liệu tổng hợp. user_id=None -> toàn hệ thống (admin)."""
    since = datetime.now(timezone.utc) - timedelta(days=days - 1)
    since = since.replace(hour=0, minute=0, second=0, microsecond=0)

    def own(q, col):
        return q.where(col == user_id) if user_id is not None else q

    with session_scope() as s:
        projects = s.scalar(own(select(func.count()).select_from(Project), Project.user_id)) or 0
        videos = s.scalar(own(select(func.count()).select_from(Project)
                              .where(Project.final_video_path.is_not(None)), Project.user_id)) or 0
        seconds = s.scalar(own(select(func.coalesce(func.sum(Project.final_duration), 0.0)), Project.user_id)) or 0.0
        scenes = s.scalar(own(select(func.count()).select_from(Scene).join(Project)
                              .where(Scene.media_path.is_not(None)), Project.user_id)) or 0

        by_kind: dict[str, dict[str, int]] = {}
        for kind, status, n in s.execute(own(select(TaskRun.kind, TaskRun.status, func.count())
                                             .group_by(TaskRun.kind, TaskRun.status), TaskRun.user_id)):
            by_kind.setdefault(kind, {})[status] = n

        # SQLite lưu ngày giờ dạng chuỗi nên phải dùng date(); SQL Server không có hàm này -> CAST AS DATE
        sqlite = s.get_bind().dialect.name == "sqlite"
        day = func.date(TaskRun.started_at) if sqlite else cast(TaskRun.started_at, Date)
        per_day_rows = s.execute(own(select(day, TaskRun.kind, func.count()).where(TaskRun.started_at >= since)
                                     .group_by(day, TaskRun.kind), TaskRun.user_id)).all()
        per_day = {}
        for i in range(days):
            d = (since + timedelta(days=i)).date().isoformat()
            per_day[d] = {"date": d, "media": 0, "voice": 0, "render": 0}
        for d, kind, n in per_day_rows:
            d = str(d)  # SQL Server trả về kiểu date, SQLite trả về chuỗi
            if d in per_day:
                per_day[d][kind] = n

        avg_render = s.scalar(own(select(func.avg(TaskRun.duration_seconds))
                                  .where(TaskRun.kind == "render", TaskRun.status == "done"), TaskRun.user_id))
        models = s.execute(own(select(Project.model, func.count()).where(Project.model.is_not(None))
                               .group_by(Project.model).order_by(func.count().desc()).limit(6), Project.user_id)).all()

        out = {
            "projects": projects, "final_videos": videos, "video_seconds": round(float(seconds), 1),
            "generated_scenes": scenes, "tasks_by_kind": by_kind, "per_day": list(per_day.values()),
            "avg_render_seconds": round(avg_render, 1) if avg_render else None,
            "top_models": [{"model": m, "count": n} for m, n in models],
        }
        if user_id is None:
            out["users"] = s.scalar(select(func.count()).select_from(User)) or 0
            out["active_users"] = s.scalar(select(func.count()).select_from(User).where(User.is_active)) or 0
        return out
