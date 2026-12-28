"""Chép toàn bộ dữ liệu giữa SQLite (DB_PATH) và SQL Server (DATABASE_URL). Tắt backend trước khi chạy.

    python copy_db.py to-sqlserver    # autovideo.db -> SQL Server
    python copy_db.py to-sqlite       # SQL Server -> autovideo.db (bản dự phòng cho buổi demo)

Dữ liệu ở đích bị THAY THẾ hoàn toàn. Nếu đích đang có dữ liệu thì script hỏi lại và sao lưu vào backups/ trước.
Mọi thứ nằm trong một transaction: chép xong được đọc lại để so từng dòng, sai lệch là huỷ hết.
File trong media/ dùng chung cho cả hai CSDL nên không phải chép.
"""
import argparse
import sys
from datetime import datetime, timezone

from sqlalchemy import Connection, Engine, func, select

from app.core import config
from app.core.database import Base, create_tables, describe, make_engine

BACKUP_DIR = config.BASE_DIR / "backups"


def _tables():
    return Base.metadata.sorted_tables  # bảng cha trước, bảng con sau


def _utc(v):
    """SQLite trả về ngày giờ không kèm múi giờ (giá trị gốc là UTC) -> gắn UTC để hai bên so được với nhau."""
    if isinstance(v, datetime):
        return v.replace(tzinfo=timezone.utc) if v.tzinfo is None else v.astimezone(timezone.utc)
    return v


def read_all(conn: Connection) -> dict[str, list[dict]]:
    return {t.name: [{k: _utc(v) for k, v in row.items()}
                     for row in conn.execute(select(t).order_by(*t.primary_key)).mappings()]
            for t in _tables()}


def replace_all(eng: Engine, data: dict[str, list[dict]]) -> None:
    """Xoá dữ liệu cũ ở `eng` rồi ghi `data` vào, đọc lại để so khớp trước khi commit."""
    with eng.begin() as conn:
        for t in reversed(_tables()):
            conn.execute(t.delete())
        for t in _tables():
            if data[t.name]:
                conn.execute(t.insert(), data[t.name])
        saved = read_all(conn)
        for t in _tables():
            key = [c.name for c in t.primary_key]
            # so theo khoá chính: thứ tự sắp xếp chuỗi của hai CSDL có thể khác nhau
            want, got = ({tuple(r[k] for k in key): r for r in rows} for rows in (data[t.name], saved[t.name]))
            if want != got:
                bad = [k for k in want.keys() | got.keys() if want.get(k) != got.get(k)]
                raise RuntimeError(f"Bảng {t.name}: {len(bad)} dòng không khớp sau khi chép (vd. {bad[0]}) -> đã huỷ")


def count_rows(eng: Engine) -> dict[str, int]:
    with eng.connect() as conn:
        return {t.name: conn.scalar(select(func.count()).select_from(t)) for t in _tables()}


def _show(counts: dict[str, int]) -> str:
    return ", ".join(f"{name} {n}" for name, n in counts.items())


def backup(eng: Engine) -> str:
    """Lưu dữ liệu hiện có của `eng` thành một file SQLite trong backups/."""
    BACKUP_DIR.mkdir(exist_ok=True)
    path = BACKUP_DIR / f"{eng.dialect.name}-{datetime.now():%Y%m%d-%H%M%S}.db"
    with eng.connect() as conn:
        data = read_all(conn)
    out = make_engine(f"sqlite:///{path.as_posix()}")
    try:
        create_tables(out)
        replace_all(out, data)
    finally:
        out.dispose()
    return str(path)


def main() -> int:
    ap = argparse.ArgumentParser(description="Chép dữ liệu giữa SQLite và SQL Server")
    ap.add_argument("direction", choices=["to-sqlserver", "to-sqlite"])
    ap.add_argument("--yes", action="store_true", help="không hỏi lại khi đích đang có dữ liệu")
    args = ap.parse_args()

    server = make_engine(config.DATABASE_URL)
    if server.dialect.name != "mssql":
        print("DATABASE_URL trong .env chưa trỏ tới SQL Server (xem mẫu trong .env.example)")
        return 1
    if args.direction == "to-sqlserver" and not config.DB_PATH.is_file():
        print(f"Không tìm thấy file SQLite: {config.DB_PATH}")
        return 1
    lite = make_engine(config.SQLITE_URL)
    src, dst = (lite, server) if args.direction == "to-sqlserver" else (server, lite)

    create_tables(src)
    create_tables(dst)
    src_counts, dst_counts = count_rows(src), count_rows(dst)
    print(f"Nguồn: {describe(src)}: {_show(src_counts)}")
    print(f"Đích:  {describe(dst)}: {_show(dst_counts)}")
    if not src_counts["users"]:
        print("Nguồn không có dữ liệu -> dừng, không đụng tới đích")
        return 1
    if any(dst_counts.values()):
        if not args.yes and input("Đích đang có dữ liệu và sẽ bị thay thế. Gõ 'co' để tiếp tục: ").strip().lower() != "co":
            print("Đã huỷ, chưa thay đổi gì")
            return 1
        print(f"Đã sao lưu đích: {backup(dst)}")

    with src.connect() as conn:
        data = read_all(conn)
    replace_all(dst, data)
    print(f"Xong, đã so khớp từng dòng: {_show(count_rows(dst))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
