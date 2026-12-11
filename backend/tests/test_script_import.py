"""Nhập kịch bản từ JSON (VD: viết trên Claude Web): lưu nháp vào SQLite, lô Ảnh/Video thay thế bản nháp."""

SCRIPT = {
    "title": "Phòng 404",
    "language": "vi",
    "scenes": [
        {"scene_number": 2, "narration": "Cảnh hai  lời thoại.", "image_prompt": "prompt two"},
        {"scene_number": 1, "narration": "Cảnh một lời thoại.", "image_prompt": "prompt\n one"},
    ],
}


def _projects(client, headers):
    return {p["project_id"]: p for p in client.get("/api/projects", headers=headers).json()}


def test_import_saves_draft_project(client, make_user):
    h, _ = make_user()
    r = client.post("/api/script/import", json=SCRIPT, headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["source"] == "import" and d["title"] == "Phòng 404"
    # sắp xếp theo scene_number, đánh số lại, gộp khoảng trắng
    assert [(s["scene_number"], s["image_prompt"]) for s in d["scenes"]] == [(1, "prompt one"), (2, "prompt two")]
    assert d["scenes"][1]["narration"] == "Cảnh hai lời thoại."

    p = client.get(f"/api/projects/{d['project_id']}", headers=h).json()
    assert p["script_source"] == "import" and p["media_type"] is None
    assert [s["narration"] for s in p["scenes"]] == ["Cảnh một lời thoại.", "Cảnh hai lời thoại."]


def test_import_rejects_invalid_script(client, make_user):
    h, _ = make_user()
    bad = [
        {"scenes": SCRIPT["scenes"]},  # thiếu title
        {"title": "x", "scenes": []},
        {"title": "x", "scenes": [{"scene_number": 1, "narration": "  ", "image_prompt": "p"}]},
        {"title": "x", "scenes": [{"scene_number": 1, "narration": "n"}]},  # thiếu image_prompt
    ]
    for body in bad:
        assert client.post("/api/script/import", json=body, headers=h).status_code == 422, body


def test_import_requires_login(client):
    assert client.post("/api/script/import", json=SCRIPT).status_code == 401


def test_batch_replaces_import_draft(client, make_user, run_batch):
    h, _ = make_user()
    draft = client.post("/api/script/import", json=SCRIPT, headers=h).json()["project_id"]
    pid = run_batch(h, n=2, script={"title": "Phòng 404", "source": "import", "language": "vi",
                                    "narrations": ["a", "b"], "draft_project_id": draft})
    projects = _projects(client, h)
    assert draft not in projects
    assert projects[pid]["script_source"] == "import" and projects[pid]["title"] == "Phòng 404"


def test_batch_does_not_delete_other_users_draft(client, make_user, run_batch):
    ha, _ = make_user("A")
    hb, _ = make_user("B")
    draft = client.post("/api/script/import", json=SCRIPT, headers=ha).json()["project_id"]
    run_batch(hb, n=1, script={"title": "x", "draft_project_id": draft})
    assert draft in _projects(client, ha)


def test_batch_never_deletes_a_real_project(client, make_user, run_batch):
    h, _ = make_user()
    first = run_batch(h, n=1)
    run_batch(h, n=1, script={"title": "x", "draft_project_id": first})
    assert first in _projects(client, h)


def test_character_sheet_is_saved_and_drives_shared_seed(client, make_user, run_batch):
    import json

    from app.core import config
    from app.services.jobs import project_seed

    h, _ = make_user()
    sheet = "27-year-old Vietnamese woman, black hair, brown eyes, green jacket, scar on eyebrow"
    d = client.post("/api/script/import", json={**SCRIPT, "character_sheet": sheet}, headers=h).json()
    assert d["character_sheet"] == sheet
    assert client.get(f"/api/projects/{d['project_id']}", headers=h).json()["character_sheet"] == sheet

    pid = run_batch(h, n=2, script={"title": "T", "character_sheet": sheet, "narrations": ["a", "b"]})
    assert client.get(f"/api/projects/{pid}", headers=h).json()["character_sheet"] == sheet
    meta = json.loads((config.MEDIA_DIR / pid / "prompts.json").read_text(encoding="utf-8"))
    # cùng character_sheet -> cùng seed cho mọi cảnh (và cho cả lô tạo lại sau này)
    assert meta["seed"] == project_seed(sheet, "khác") == project_seed(f"  {sheet.upper()} ", pid)


def test_explicit_seed_is_used(client, make_user):
    import json

    from app.core import config

    h, _ = make_user()
    r = client.post("/api/jobs", json={"prompts": ["a", "b"], "model": "mock-image", "seed": 12345}, headers=h)
    pid = r.json()["project_id"]
    assert json.loads((config.MEDIA_DIR / pid / "prompts.json").read_text(encoding="utf-8"))["seed"] == 12345
