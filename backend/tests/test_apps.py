"""Apps and environments: intake rules (T-INT-1), approval before any run (T-SAFE-3), isolation."""
import pytest


def _app(client, pid, url="https://shop.example.com", name="Web shop"):
    return client.post(f"/api/projects/{pid}/apps", json={"name": name, "environment": {"base_url": url}})


def test_create_web_app_with_its_first_environment(client, project):
    pid = project()["id"]
    r = _app(client, pid)
    assert r.status_code == 201, r.text
    a = r.json()
    env = a["environments"][0]
    assert (a["kind"], env["name"], env["mode"], env["approved"]) == ("web", "staging", "read_only", False)
    assert [x["id"] for x in client.get(f"/api/projects/{pid}/apps").json()] == [a["id"]]
    assert _app(client, pid).status_code == 409  # same name twice


@pytest.mark.parametrize("url", [
    "http://shop.example.com",            # plain http on the internet
    "ftp://shop.example.com",
    "shop.example.com",
    "https://user:pass@shop.example.com",  # credentials in the address end up in logs
    "javascript:alert(1)",
])
def test_bad_addresses_are_refused(client, project, url):
    assert _app(client, project()["id"], url).status_code == 422


@pytest.mark.parametrize("url", ["http://localhost:8765", "http://127.0.0.1:3000/app", "https://shop.example.com/en/"])
def test_good_addresses(client, project, url):
    assert _app(client, project()["id"], url).status_code == 201


def test_web_runs_need_an_approved_environment_of_this_project(client, project):
    a, b = project("A", "a")["id"], project("B", "b")["id"]
    env = _app(client, a).json()["environments"][0]["id"]
    run = lambda pid, **body: client.post(f"/api/projects/{pid}/runs", json={"kind": "discover", **body})  # noqa: E731
    assert run(a).status_code == 422                          # no environment
    assert run(a, environment_id=env).status_code == 409     # not approved
    assert client.post(f"/api/projects/{a}/apps/environments/{env}/approve", json={"note": "ok"}).status_code == 422  # note too short
    assert client.post(f"/api/projects/{b}/apps/environments/{env}/approve", json={"note": "Email from J. 12-12"}).status_code == 404
    r = client.post(f"/api/projects/{a}/apps/environments/{env}/approve", json={"note": "Email from J. 12-12"})
    assert r.json()["approved"] is True
    assert run(b, environment_id=env).status_code == 404     # another project's environment
    created = run(a, environment_id=env)
    assert created.status_code == 201 and created.json()["environment_id"] == env


def test_apps_are_only_reachable_through_their_project(client, project):
    a, b = project("A", "a")["id"], project("B", "b")["id"]
    app_b = _app(client, b).json()["id"]
    assert client.get(f"/api/projects/{a}/apps/{app_b}").status_code == 404
    assert client.get(f"/api/projects/{a}/apps/{app_b}/cases").json() == []
    assert client.get(f"/api/projects/{a}/apps/{app_b}/model").status_code == 404
    assert client.delete(f"/api/projects/{a}/apps/{app_b}").status_code == 404
    assert client.get(f"/api/projects/{a}/apps").json() == []
