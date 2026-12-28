"""Kết nối CSDL qua SQLAlchemy 2.x: SQL Server (DATABASE_URL) hoặc SQLite dự phòng (backend/autovideo.db)."""
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine, event, make_url, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core import config

LOGIN_TIMEOUT = 15  # số giây chờ SQL Server chấp nhận đăng nhập


def _sqlite_pragmas(dbapi_conn, _):
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys=ON")  # để ON DELETE CASCADE hoạt động
    cur.execute("PRAGMA journal_mode=WAL")  # đọc/ghi đồng thời tốt hơn
    cur.close()


def make_engine(url: str) -> Engine:
    if make_url(url).get_backend_name() == "sqlite":
        # check_same_thread=False: dùng chung giữa event loop và thread FFmpeg
        eng = create_engine(url, connect_args={"check_same_thread": False})
        event.listen(eng, "connect", _sqlite_pragmas)
        return eng
    # pool_pre_ping: tự nối lại nếu SQL Server vừa khởi động lại
    return create_engine(url, pool_pre_ping=True, connect_args={"timeout": LOGIN_TIMEOUT})


engine = make_engine(config.DATABASE_URL)


def describe(eng: Engine) -> str:
    """Tên CSDL để in ra log (không kèm tài khoản/mật khẩu)."""
    if eng.dialect.name == "sqlite":
        return f"SQLite ({eng.url.database})"
    name = "SQL Server" if eng.dialect.name == "mssql" else eng.dialect.name
    return f"{name} ({eng.url.host}/{eng.url.database})"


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


def _ensure_mssql_database(eng: Engine) -> None:
    """Tạo database trên SQL Server nếu chưa có (create_all chỉ tạo bảng, không tạo database)."""
    name = eng.url.database
    master = create_engine(eng.url.set(database="master"), isolation_level="AUTOCOMMIT", connect_args={"timeout": LOGIN_TIMEOUT})
    try:
        with master.connect() as conn:
            if conn.scalar(text("SELECT DB_ID(:name)"), {"name": name}) is None:
                quoted = master.dialect.identifier_preparer.quote_identifier(name)
                conn.exec_driver_sql(f"CREATE DATABASE {quoted}")
                # Đọc không bị khoá khi tác vụ nền đang ghi (tương tự chế độ WAL của SQLite)
                conn.exec_driver_sql(f"ALTER DATABASE {quoted} SET READ_COMMITTED_SNAPSHOT ON")
                # Bản Express mặc định đóng database khi hết kết nối -> lần kết nối sau phải mở lại, có lúc quá hạn chờ
                conn.exec_driver_sql(f"ALTER DATABASE {quoted} SET AUTO_CLOSE OFF")
                print(f"[db] Đã tạo database {name} trên SQL Server")
    except DBAPIError as e:
        raise RuntimeError(
            f"Không kết nối được {describe(eng)}. Kiểm tra service SQL Server đang chạy và DATABASE_URL trong .env; "
            f"muốn tạm dùng SQLite thì để trống DATABASE_URL. Chi tiết: {e.orig}") from None
    finally:
        master.dispose()


def create_tables(eng: Engine) -> None:
    """Tạo database/bảng còn thiếu và nâng cấp DB SQLite cũ."""
    from app import models  # noqa: F401  (đăng ký bảng)

    if eng.dialect.name == "mssql":
        _ensure_mssql_database(eng)
    Base.metadata.create_all(eng)
    if eng.dialect.name == "sqlite":
        _migrate_sqlite(eng)


def _migrate_sqlite(eng: Engine) -> None:
    """Nâng cấp file SQLite cũ: thêm các cột mới của projects (user_id, character_sheet) nếu thiếu."""
    with eng.begin() as conn:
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
    create_tables(engine)
    print(f"[db] Đang dùng {describe(engine)}")
    _seed_admin()
