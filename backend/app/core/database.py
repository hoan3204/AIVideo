"""Kết nối SQLite qua SQLAlchemy 2.x — file backend/autovideo.db."""
from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core import config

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


def _migrate() -> None:
    """Nâng cấp DB cũ: thêm các cột mới của projects (user_id, character_sheet) nếu thiếu."""
    with engine.begin() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(projects)")}
        if cols and "user_id" not in cols:
            conn.exec_driver_sql("ALTER TABLE projects ADD COLUMN user_id INTEGER REFERENCES users(id) ON DELETE CASCADE")
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_projects_user_id ON projects (user_id)")
        if cols and "character_sheet" not in cols:
            conn.exec_driver_sql("ALTER TABLE projects ADD COLUMN character_sheet TEXT")


def _seed_admin() -> None:
    """Tạo tài khoản admin mặc định nếu chưa có admin nào; gán các dự án cũ chưa có chủ cho admin."""
    from sqlalchemy import select, update

    from app.core import security
    from app.models import Project, User

    with session_scope() as s:
        admin = s.scalar(select(User).where(User.role == "admin").order_by(User.id))
        if admin is None:
            admin = s.scalar(select(User).where(User.email == config.ADMIN_EMAIL))
            if admin is None:
                admin = User(email=config.ADMIN_EMAIL, password_hash=security.hash_password(config.ADMIN_PASSWORD),
                             full_name="Quản trị viên", role="admin")
                s.add(admin)
                print(f"[db] Đã tạo tài khoản admin mặc định: {config.ADMIN_EMAIL} — hãy đổi mật khẩu sau khi đăng nhập")
            else:
                admin.role = "admin"
            s.flush()
        s.execute(update(Project).where(Project.user_id.is_(None)).values(user_id=admin.id))


def init_db() -> None:
    from app import models  # noqa: F401  (đăng ký bảng)

    Base.metadata.create_all(engine)
    _migrate()
    _seed_admin()
