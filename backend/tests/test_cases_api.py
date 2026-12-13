"""Editing and writing test cases (validation, own-site rule, isolation), flaky quarantine and suites, with a real DB."""
import psycopg
import pytest

from app.core.db import transaction
from app.testcases import repo

URL = "https://shop.example.com"
GOTO = {"do": "goto", "url": URL + "/"}
CLICK = {"do": "click", "target": {"role": "button", "name": "Go"}}


@pytest.fixture
def app_ids(client, project):
    pid = project()["id"]
    app = client.post(f"/api/projects/{pid}/apps", json={"name": "Web", "environment": {"base_url": URL}}).json()
    return pid, app["id"]


def _insert_case(database, app_id, key="button:/:Go", status="active", suites=("regression",)):
    with psycopg.connect(database, autocommit=True) as con:
        return con.execute("""INSERT INTO test_cases (app_id, key, title, kind, template, steps, expected, status, suites,
                              first_model, last_model) VALUES (%s, %s, 't', 'button', 'x', '[]', '{}', %s, %s, 1, 1)
                              RETURNING id""", (app_id, key, status, list(suites))).fetchone()[0]


def test_person_writes_a_case(client, app_ids):
    pid, aid = app_ids
    r = client.post(f"/api/projects/{pid}/apps/{aid}/cases",
                    json={"title": "Go button works", "steps": [GOTO, CLICK], "expected": {"dom_changes": True}})
    assert r.status_code == 201, r.text
    c = r.json()
    assert (c["source"], c["status"], c["key"]) == ("user", "active", "user:go-button-works")
    assert client.post(f"/api/projects/{pid}/apps/{aid}/cases", json={"title": "Go button works", "steps": [GOTO]}).status_code == 409


@pytest.mark.parametrize("body", [
    {"title": "x", "steps": [CLICK]},                                             # must start by opening a page
    {"title": "x", "steps": [{"do": "goto", "url": "https://evil.example/"}]},     # not this app's site
    {"title": "x", "steps": [GOTO, {"do": "eval", "js": "fetch('/x')"}]},           # unknown action
    {"title": "x", "steps": [GOTO, {"do": "click", "target": {}}]},                 # nothing to find
    {"title": "x", "steps": [GOTO, {"do": "press", "target": {"css": "#q"}, "key": "Ctrl+W"}]},
    {"title": "x", "steps": [GOTO], "expected": {"run_js": True}},
    {"title": "x", "steps": [GOTO], "suites": ["Bad Suite!"]},
    {"title": "", "steps": [GOTO]},
])
def test_bad_cases_are_refused(client, app_ids, body):
    pid, aid = app_ids
    assert client.post(f"/api/projects/{pid}/apps/{aid}/cases", json=body).status_code == 422


def test_editing_steps_makes_the_case_the_users(client, app_ids, database):
    pid, aid = app_ids
    cid = _insert_case(database, aid)
    r = client.patch(f"/api/projects/{pid}/apps/{aid}/cases/{cid}", json={"title": "Renamed", "priority": 1})
    assert r.json()["source"] == "rule"  # title / priority only: still Discover's
    r = client.patch(f"/api/projects/{pid}/apps/{aid}/cases/{cid}", json={"steps": [GOTO, CLICK]})
    assert r.status_code == 200 and r.json()["source"] == "user"
    assert client.patch(f"/api/projects/{pid}/apps/{aid}/cases/{cid}",
                        json={"steps": [{"do": "goto", "url": "https://evil.example/"}]}).status_code == 422
    assert client.patch(f"/api/projects/{pid}/apps/{aid}/cases/{cid}", json={"status": "obsolete"}).status_code == 422
    assert client.patch(f"/api/projects/{pid}/apps/{aid}/cases/{cid}", json={}).status_code == 422


def test_cases_of_another_project_cannot_be_edited(client, app_ids, project, database):
    pid, aid = app_ids
    other = project("Other", "other")["id"]
    cid = _insert_case(database, aid)
    assert client.patch(f"/api/projects/{other}/apps/{aid}/cases/{cid}", json={"title": "x"}).status_code == 404
    other_app = client.post(f"/api/projects/{other}/apps", json={"name": "W", "environment": {"base_url": URL}}).json()["id"]
    assert client.patch(f"/api/projects/{other}/apps/{other_app}/cases/{cid}", json={"title": "x"}).status_code == 404


def test_disabled_cases_and_suites_decide_what_runs(client, app_ids, database):
    pid, aid = app_ids
    a = _insert_case(database, aid, "a", suites=("smoke", "regression"))
    b = _insert_case(database, aid, "b")
    _insert_case(database, aid, "c", status="obsolete")
    client.patch(f"/api/projects/{pid}/apps/{aid}/cases/{b}", json={"status": "disabled"})
    with transaction() as con:
        assert [c["id"] for c in repo.runnable_cases(con, aid)] == [a]
        assert [c["id"] for c in repo.runnable_cases(con, aid, "smoke")] == [a]


def test_flipping_case_is_quarantined_and_stable_one_is_not(client, project, app_ids, database):
    pid, aid = app_ids
    flaky, broken = _insert_case(database, aid, "flaky"), _insert_case(database, aid, "broken")
    with psycopg.connect(database, autocommit=True) as con:
        last_run = None
        for flaky_status, broken_status in [("PASS", "PASS"), ("FAIL", "FAIL"), ("PASS", "FAIL"), ("FAIL", "FAIL")]:
            last_run = con.execute("INSERT INTO runs (project_id, kind, lock_key, state) VALUES (%s, 'execute', 'k', 'done') RETURNING id",
                                   (pid,)).fetchone()[0]
            for cid, st in ((flaky, flaky_status), (broken, broken_status)):
                con.execute("INSERT INTO results (run_id, test_case_id, status) VALUES (%s, %s, %s)", (last_run, cid, st))
    with transaction() as con:
        assert repo.update_flaky(con, last_run) == [flaky]
    states = {c["id"]: c["status"] for c in client.get(f"/api/projects/{pid}/apps/{aid}/cases").json()}
    assert states == {flaky: "quarantined", broken: "active"}
    # a person releases it
    assert client.patch(f"/api/projects/{pid}/apps/{aid}/cases/{flaky}", json={"status": "active"}).json()["status"] == "active"
