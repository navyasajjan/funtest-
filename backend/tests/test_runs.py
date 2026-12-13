"""Runs end to end through the API and the worker, plus project isolation (T-ISO)."""
import psycopg

from app.worker import run_one


def _start(client, pid: int, **params) -> dict:
    r = client.post(f"/api/projects/{pid}/runs", json={"kind": "ping", "params": {"pause_s": 0, **params}})
    assert r.status_code == 201, r.text
    return r.json()


def test_ping_run_goes_queued_to_done_with_events(client, project):
    pid = project()["id"]
    run = _start(client, pid, steps=3)
    assert run["state"] == "queued"
    assert run_one("w1") == run["id"]
    got = client.get(f"/api/projects/{pid}/runs/{run['id']}").json()
    assert (got["state"], got["progress_done"], got["progress_total"]) == ("done", 3, 3)

    evs = client.get(f"/api/projects/{pid}/runs/{run['id']}/events").json()
    states = [e["payload"]["state"] for e in evs if e["type"] == "state"]
    assert states[0] == "queued" and states[1] == "running" and states[-1] == "done"
    lines = [ln for e in evs if e["type"] == "log" for ln in e["payload"]["lines"]]
    assert lines == ["step 1 of 3", "step 2 of 3", "step 3 of 3", "ping finished"]
    ids = [e["id"] for e in evs]
    assert ids == sorted(ids)
    # polling fallback: only what came after `since`
    tail = client.get(f"/api/projects/{pid}/runs/{run['id']}/events", params={"since": ids[-2]}).json()
    assert [e["id"] for e in tail] == [ids[-1]]


def test_unknown_kind_is_422(client, project):
    pid = project()["id"]
    assert client.post(f"/api/projects/{pid}/runs", json={"kind": "rm-rf"}).status_code == 422
    assert client.post("/api/projects/999999/runs", json={"kind": "ping"}).status_code == 404


def test_abort_queued_run_ends_it_at_once(client, project):
    pid = project()["id"]
    rid = _start(client, pid)["id"]
    assert client.post(f"/api/projects/{pid}/runs/{rid}/abort").json()["state"] == "aborted"
    assert run_one("w1") is None  # nothing left to claim


def test_abort_running_run_stops_at_next_check(client, project, database):
    pid = project()["id"]
    rid = _start(client, pid, steps=50, pause_s=0.05)["id"]
    with psycopg.connect(database, autocommit=True) as con:  # flag it as the API would mid-run
        con.execute("UPDATE runs SET abort_requested = true WHERE id = %s", (rid,))
    run_one("w1", heartbeat_s=0.05)
    got = client.get(f"/api/projects/{pid}/runs/{rid}").json()
    assert got["state"] == "aborted" and got["progress_done"] < 50


def test_handler_crash_marks_run_error_not_worker(client, project, monkeypatch):
    from app.engine import registry

    def boom(ctx):
        raise RuntimeError("driver exploded")
    monkeypatch.setitem(registry.HANDLERS, "ping", boom)
    pid = project()["id"]
    rid = _start(client, pid)["id"]
    assert run_one("w1") == rid
    got = client.get(f"/api/projects/{pid}/runs/{rid}").json()
    assert got["state"] == "error" and "driver exploded" in got["error"]


def test_one_active_run_per_project_but_projects_run_in_parallel(client, project):
    a, b = project("A", "a")["id"], project("B", "b")["id"]
    a1, a2, b1 = _start(client, a)["id"], _start(client, a)["id"], _start(client, b)["id"]
    from app.runs import queue
    assert queue.claim("w1")["id"] == a1
    assert queue.claim("w2")["id"] == b1   # B is not held up by A
    assert queue.claim("w3") is None       # a2 waits for a1
    assert a2


def test_isolation_runs_are_only_reachable_through_their_project(client, project):
    """T-ISO-1: project A's routes never return project B's run or its events."""
    a, b = project("A", "a")["id"], project("B", "b")["id"]
    rb = _start(client, b)["id"]
    run_one("w1")
    for path in (f"/api/projects/{a}/runs/{rb}", f"/api/projects/{a}/runs/{rb}/events"):
        assert client.get(path).status_code == 404, path
    assert client.post(f"/api/projects/{a}/runs/{rb}/abort").status_code == 404
    assert client.get(f"/api/projects/{a}/runs").json() == []
    assert [r["id"] for r in client.get(f"/api/projects/{b}/runs").json()] == [rb]


def test_every_run_route_is_project_scoped(client):
    """Assembly check: each HTTP /runs route sits under /api/projects/{project_id}, so none can skip the scope.
    (The WebSocket's scope is pinned by test_ws.test_run_of_another_project_is_refused.)"""
    routes = [p for p in client.get("/openapi.json").json()["paths"] if "/runs" in p]
    assert len(routes) >= 4, routes
    for path in routes:
        assert path.startswith("/api/projects/{project_id}/runs"), path
