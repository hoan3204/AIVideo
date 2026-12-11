"""Kiểm thử phân quyền: người dùng chỉ thao tác được trên dữ liệu của mình; chức năng admin."""


def test_user_only_sees_own_projects(client, make_user, run_batch):
    ha, _ = make_user("A")
    hb, _ = make_user("B")
    pa = run_batch(ha, n=2)
    ids_a = {p["project_id"] for p in client.get("/api/projects", headers=ha).json()}
    ids_b = {p["project_id"] for p in client.get("/api/projects", headers=hb).json()}
    assert pa in ids_a and pa not in ids_b


def test_other_user_cannot_touch_project(client, make_user, run_batch):
    ha, _ = make_user("A")
    hb, _ = make_user("B")
    pa = run_batch(ha, n=1)
    assert client.get(f"/api/projects/{pa}", headers=hb).status_code == 404
    assert client.patch(f"/api/projects/{pa}", json={"title": "hack"}, headers=hb).status_code == 404
    assert client.delete(f"/api/projects/{pa}", headers=hb).status_code == 404
    assert client.post("/api/render", json={"project_id": pa}, headers=hb).status_code == 404
    voice = {"project_id": pa, "items": [{"index": 1, "text": "xin chào"}]}
    assert client.post("/api/voice", json=voice, headers=hb).status_code == 404
    # chủ dự án vẫn truy cập bình thường
    assert client.get(f"/api/projects/{pa}", headers=ha).status_code == 200


def test_other_user_cannot_see_or_stop_job(client, make_user):
    ha, _ = make_user("A")
    hb, _ = make_user("B")
    r = client.post("/api/jobs", json={"prompts": ["x"], "model": "mock-image"}, headers=ha)
    job_id = r.json()["job_id"]
    assert client.get(f"/api/jobs/{job_id}", headers=hb).status_code == 404
    assert client.post(f"/api/jobs/{job_id}/stop", headers=hb).status_code == 404
    assert all(j["job_id"] != job_id for j in client.get("/api/jobs", headers=hb).json())


def test_websocket_requires_valid_token(client, make_user):
    ha, _ = make_user("A")
    job_id = client.post("/api/jobs", json={"prompts": ["x"], "model": "mock-image"}, headers=ha).json()["job_id"]
    with client.websocket_connect(f"/ws/jobs/{job_id}") as ws:
        msg = ws.receive_json()
        assert msg["level"] == "error"
    token = ha["Authorization"].split()[1]
    with client.websocket_connect(f"/ws/jobs/{job_id}?token={token}") as ws:
        seen = []
        while True:
            ev = ws.receive_json()
            seen.append(ev["type"])
            if ev["type"] == "job" and ev["status"] != "running":
                break
        assert "scene" in seen


def test_admin_sees_all_projects(client, admin_headers, make_user, run_batch):
    h, _ = make_user()
    p = run_batch(h, n=1)
    mine = {x["project_id"] for x in client.get("/api/projects", headers=admin_headers).json()}
    everyone = {x["project_id"] for x in client.get("/api/projects?all=true", headers=admin_headers).json()}
    assert p not in mine and p in everyone
    assert client.get(f"/api/projects/{p}", headers=admin_headers).status_code == 200
    # người dùng thường truyền all=true vẫn chỉ thấy dự án của mình
    assert {x["user_id"] for x in client.get("/api/projects?all=true", headers=h).json()} <= {client.get("/api/auth/me", headers=h).json()["id"]}


def test_admin_endpoints_forbidden_for_user(client, make_user):
    h, _ = make_user()
    for url in ["/api/admin/stats", "/api/admin/users", "/api/admin/tasks"]:
        assert client.get(url, headers=h).status_code == 403


def test_admin_lock_and_unlock_user(client, admin_headers, make_user):
    h, user = make_user()
    r = client.patch(f"/api/admin/users/{user['id']}", json={"is_active": False}, headers=admin_headers)
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert client.get("/api/auth/me", headers=h).status_code == 403  # token cũ không dùng được nữa
    assert client.post("/api/auth/login", json={"email": user["email"], "password": "Matkhau123"}).status_code == 403
    client.patch(f"/api/admin/users/{user['id']}", json={"is_active": True}, headers=admin_headers)
    assert client.get("/api/auth/me", headers=h).status_code == 200


def test_admin_promote_user(client, admin_headers, make_user):
    h, user = make_user()
    client.patch(f"/api/admin/users/{user['id']}", json={"role": "admin"}, headers=admin_headers)
    assert client.get("/api/admin/users", headers=h).status_code == 200
    client.patch(f"/api/admin/users/{user['id']}", json={"role": "user"}, headers=admin_headers)
    assert client.get("/api/admin/users", headers=h).status_code == 403


def test_admin_cannot_demote_or_lock_self(client, admin_headers):
    me = client.get("/api/auth/me", headers=admin_headers).json()
    assert client.patch(f"/api/admin/users/{me['id']}", json={"role": "user"}, headers=admin_headers).status_code == 400
    assert client.patch(f"/api/admin/users/{me['id']}", json={"is_active": False}, headers=admin_headers).status_code == 400


def test_admin_update_unknown_user(client, admin_headers):
    assert client.patch("/api/admin/users/999999", json={"is_active": False}, headers=admin_headers).status_code == 404
    assert client.patch("/api/admin/users/1", json={"role": "superuser"}, headers=admin_headers).status_code == 422
