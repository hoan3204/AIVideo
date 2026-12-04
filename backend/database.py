"""Kết nối SQLite qua SQLAlchemy 2.x — file backend/autovideo.db."""
from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

import config

engine = create_engine(
    f"sqlite:///{config.DB_PATH.as_posix()}",
    connect_args={"check_same_thread": False},  # dùng chung giữa event loop và thread FFmpeg
    future=True,
)


@event.listens_for(engine, "connect")
def _sqlite_pragmas(dbapi_conn, _):
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys=ON")  # để ON DELETE CASCADE hoạt động
    cur.execute("PRAGMA journal_mode=WAL")  # đọc/ghi đồng thời tốt hơn
    cur.close()


SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


@contextmanager
def session_scope() -> Session:
    """Mở 1 phiên ngắn: commit khi thành công, rollback khi lỗi."""
    s = SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def init_db() -> None:
    import models  # noqa: F401  (đăng ký bảng)

    Base.metadata.create_all(engine)
