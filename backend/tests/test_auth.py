"""Kiểm thử API đăng ký / đăng nhập / hồ sơ."""
import uuid


def _email():
    return f"a_{uuid.uuid4().hex[:10]}@test.local"


def test_health_is_public(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_register_returns_token_and_user(client):
    email = _email()
    r = client.post("/api/auth/register", json={"email": email.upper(), "password": "Matkhau123", "full_name": "  Nguyễn   Văn A "})
    assert r.status_code == 201
    d = r.json()
    assert d["access_token"] and d["token_type"] == "bearer"
    assert d["user"]["email"] == email  # chuẩn hoá chữ thường
    assert d["user"]["full_name"] == "Nguyễn Văn A"
    assert d["user"]["role"] == "user"
    assert "password_hash" not in d["user"]


def test_register_duplicate_email(client):
    email = _email()
    body = {"email": email, "password": "Matkhau123", "full_name": "A"}
    assert client.post("/api/auth/register", json=body).status_code == 201
    assert client.post("/api/auth/register", json=body).status_code == 409


def test_register_validation(client):
    assert client.post("/api/auth/register", json={"email": "khong-hop-le", "password": "Matkhau123", "full_name": "A"}).status_code == 422
    assert client.post("/api/auth/register", json={"email": _email(), "password": "yeu", "full_name": "A"}).status_code == 422
    assert client.post("/api/auth/register", json={"email": _email(), "password": "Matkhau123", "full_name": "   "}).status_code == 422


def test_cannot_register_as_admin(client):
    r = client.post("/api/auth/register", json={"email": _email(), "password": "Matkhau123", "full_name": "A", "role": "admin"})
    assert r.status_code == 201 and r.json()["user"]["role"] == "user"


def test_login_success_and_wrong_password(client):
    email = _email()
    client.post("/api/auth/register", json={"email": email, "password": "Matkhau123", "full_name": "A"})
    assert client.post("/api/auth/login", json={"email": email, "password": "Matkhau123"}).status_code == 200
    assert client.post("/api/auth/login", json={"email": email, "password": "SaiMatKhau1"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": _email(), "password": "Matkhau123"}).status_code == 401


def test_login_lockout_after_too_many_failures(client):
    email = _email()
    client.post("/api/auth/register", json={"email": email, "password": "Matkhau123", "full_name": "A"})
    for _ in range(5):
        assert client.post("/api/auth/login", json={"email": email, "password": "SaiMatKhau1"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": email, "password": "Matkhau123"})
    assert r.status_code == 429  # bị khoá dù lần này đúng mật khẩu
    assert "Retry-After" in r.headers


def test_protected_endpoints_require_token(client):
    for method, url in [("get", "/api/projects"), ("get", "/api/auth/me"), ("get", "/api/jobs"),
                        ("post", "/api/script"), ("post", "/api/jobs"), ("post", "/api/render")]:
        r = getattr(client, method)(url, json={}) if method == "post" else client.get(url)
        assert r.status_code == 401, (url, r.status_code)


def test_invalid_token_is_rejected(client):
    r = client.get("/api/auth/me", headers={"Authorization": "Bearer abc.def.ghi"})
    assert r.status_code == 401


def test_me_and_update_profile(client, make_user):
    h, user = make_user("Tên cũ")
    me = client.get("/api/auth/me", headers=h).json()
    assert me["email"] == user["email"] and me["quota"]["limit_24h"] > 0
    r = client.patch("/api/auth/me", json={"full_name": "Tên mới"}, headers=h)
    assert r.status_code == 200 and r.json()["full_name"] == "Tên mới"


def test_change_password(client, make_user):
    h, user = make_user()
    bad = client.post("/api/auth/change-password", json={"current_password": "SaiMatKhau1", "new_password": "MatKhauMoi9"}, headers=h)
    assert bad.status_code == 400
    weak = client.post("/api/auth/change-password", json={"current_password": "Matkhau123", "new_password": "yeu"}, headers=h)
    assert weak.status_code == 422
    ok = client.post("/api/auth/change-password", json={"current_password": "Matkhau123", "new_password": "MatKhauMoi9"}, headers=h)
    assert ok.status_code == 200
    assert client.post("/api/auth/login", json={"email": user["email"], "password": "Matkhau123"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": user["email"], "password": "MatKhauMoi9"}).status_code == 200
