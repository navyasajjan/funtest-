"""Projects API: create, validate, update, delete, and the write guard."""


def test_create_applies_safe_default_settings(client):
    r = client.post("/api/projects", json={"name": "  YuppTV  ", "slug": "yupptv"})
    assert r.status_code == 201
    p = r.json()
    assert p["name"] == "YuppTV"
    s = p["settings"]
    assert s["ai_mode"] == "off" and s["safety_mode"] == "read_only"
    assert "delete" in s["never_click"] and "logout" in s["never_click"]


def test_list_and_get(client, project):
    a, b = project("Bravo", "bravo"), project("Alpha", "alpha")
    assert [p["slug"] for p in client.get("/api/projects").json()] == ["alpha", "bravo"]
    assert client.get(f"/api/projects/{a['id']}").json()["slug"] == "bravo"
    assert client.get("/api/projects/999999").status_code == 404
    assert b["id"] != a["id"]


def test_duplicate_slug_is_409(client, project):
    project(slug="same")
    r = client.post("/api/projects", json={"name": "Other", "slug": "same"})
    assert r.status_code == 409


def test_bad_input_is_422(client):
    for body in ({"name": "", "slug": "ok"},                    # empty name
                 {"name": "   ", "slug": "ok"},                 # blank name
                 {"name": "x", "slug": "Has Space"},            # slug format
                 {"name": "x", "slug": "-lead"},
                 {"name": "x", "slug": "ok", "extra": 1},       # unknown field
                 {"name": "x", "slug": "ok", "settings": {"ai_mode": "everything"}},
                 {"name": "x", "slug": "ok", "settings": {"max_pages": 0}}):
        assert client.post("/api/projects", json=body).status_code == 422, body


def test_patch_changes_only_given_fields(client, project):
    p = project()
    r = client.patch(f"/api/projects/{p['id']}", json={"description": "OTT web app"})
    assert r.status_code == 200
    assert r.json()["description"] == "OTT web app" and r.json()["name"] == p["name"]
    r = client.patch(f"/api/projects/{p['id']}", json={"settings": {"ai_mode": "text"}})
    assert r.json()["settings"]["ai_mode"] == "text"
    assert client.patch("/api/projects/999999", json={"name": "x"}).status_code == 404


def test_delete_removes_project_and_its_runs(client, project):
    p = project()
    rid = client.post(f"/api/projects/{p['id']}/runs", json={"kind": "ping"}).json()["id"]
    assert client.delete(f"/api/projects/{p['id']}").status_code == 204
    assert client.get(f"/api/projects/{p['id']}").status_code == 404
    assert client.get(f"/api/projects/{p['id']}/runs/{rid}").status_code == 404
    assert client.delete(f"/api/projects/{p['id']}").status_code == 404


def test_writes_without_client_header_are_refused(client):
    """CSRF guard: a cross-site form can't add the header, so the write is refused."""
    r = client.post("/api/projects", json={"name": "x", "slug": "x"}, headers={"X-FT-Client": ""})
    assert r.status_code == 403
    assert client.get("/api/projects").status_code == 200  # reads stay open


def test_health(client):
    assert client.get("/api/health").json() == {"ok": True}
