"""Lớp CSDL: chép dữ liệu hai chiều, giữ dấu tiếng Việt, nâng cấp file SQLite cũ."""
import uuid

import pytest
from sqlalchemy.exc import IntegrityError

import copy_db
from app.core import database
from app.stores import project_store, user_store

TITLE = "Đường về quê ngoại — Ngõ nhỏ, phố nhỏ ở Huế 🎬"
NARRATION = "Những buổi chiều ngẫm nghĩ về quãng đời đã qua, ừ thì cũng ổn."


def _project(user_id: int) -> str:
    pid = uuid.uuid4().hex[:12]
    project_store.create_project(pid, ["a quiet street", "a river"], user_id=user_id, media_type="image", model="mock-image",
                                 aspect_ratio="16:9", title=TITLE, narrations=[NARRATION, "Cảnh hai"], topic="Kỷ niệm tuổi thơ")
    return pid


def _read(eng) -> dict:
    with eng.connect() as conn:
        return copy_db.read_all(conn)


@pytest.fixture
def other(tmp_path):
    """Một CSDL SQLite trống khác, đóng vai bản dự phòng."""
    eng = database.make_engine(f"sqlite:///{(tmp_path / 'other.db').as_posix()}")
    database.create_tables(eng)
    yield eng
    eng.dispose()


def test_vietnamese_text_is_kept(client, make_user):
    _, user = make_user("Nguyễn Thị Ngọc Ánh")
    d = project_store.get_project(_project(user["id"]))
    assert d["title"] == TITLE and d["topic"] == "Kỷ niệm tuổi thơ"
    assert d["scenes"][0]["narration"] == NARRATION
    assert user_store.get_public(user["id"])["full_name"] == "Nguyễn Thị Ngọc Ánh"


def test_copy_both_ways(client, make_user, other):
    _, user = make_user()
    pid = _project(user["id"])
    before = project_store.get_project(pid)

    copy_db.replace_all(other, _read(database.engine))
    assert copy_db.count_rows(other) == copy_db.count_rows(database.engine)

    project_store.delete_project(pid)
    copy_db.replace_all(database.engine, _read(other))  # chép ngược: dự án vừa xoá quay lại nguyên vẹn
    after = project_store.get_project(pid)
    # SQLite không lưu múi giờ nên định dạng chuỗi có thể khác, nhưng nội dung phải y nguyên
    assert after == before

    _, newer = make_user()  # id tự tăng vẫn tiếp tục đúng sau khi chép kèm id cũ
    assert newer["id"] > user["id"]


def test_failed_copy_keeps_old_data(client, make_user, other):
    _, user = make_user()
    _project(user["id"])
    good = _read(database.engine)
    copy_db.replace_all(other, good)
    broken = {**good, "projects": []}  # cảnh không còn dự án cha -> vi phạm khoá ngoại
    with pytest.raises(IntegrityError):
        copy_db.replace_all(other, broken)
    assert copy_db.count_rows(other)["projects"] == len(good["projects"])


def test_old_sqlite_file_is_upgraded(tmp_path):
    eng = database.make_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    with eng.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE projects (id VARCHAR(32) PRIMARY KEY, title VARCHAR(300))")
    database.create_tables(eng)
    with eng.connect() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(projects)")}
    eng.dispose()
    assert {"user_id", "character_sheet"} <= cols


def test_describe_hides_credentials():
    eng = database.make_engine("mssql+pyodbc://sa:MatKhauGia@localhost/AutoVideoAI?driver=ODBC+Driver+17+for+SQL+Server")
    assert database.describe(eng) == "SQL Server (localhost/AutoVideoAI)"


def test_model_name_too_long_is_rejected(client, make_user):
    headers, _ = make_user()
    r = client.post("/api/jobs", json={"prompts": ["a"], "model": "x" * 61}, headers=headers)
    assert r.status_code == 422
