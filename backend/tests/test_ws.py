"""The live-run WebSocket (T-WS): replay, live push, order, origin check, isolation, close on end."""
import threading
import time

import pytest
from starlette.websockets import WebSocketDisconnect

from app.worker import run_one

ORIGIN = {"origin": "http://localhost:5173"}


def _start(client, pid: int, **params) -> int:
    return client.post(f"/api/projects/{pid}/runs", json={"kind": "ping", "params": {"pause_s": 0, **params}}).json()["id"]


def _drain(ws) -> list[dict]:
    out = []
    try:
        while True:
            out.append(ws.receive_json())
    except WebSocketDisconnect as e:
        assert e.code == 1000
    return out


def test_replays_a_finished_run_then_closes(client, project):
    pid = project()["id"]
    rid = _start(client, pid, steps=2)
    run_one("w1")
    with client.websocket_connect(f"/ws/projects/{pid}/runs/{rid}", headers=ORIGIN) as ws:
        evs = _drain(ws)
    assert [e["payload"]["state"] for e in evs if e["type"] == "state"][-1] == "done"
    assert [e["id"] for e in evs] == sorted(e["id"] for e in evs)


def test_since_skips_what_the_page_already_has(client, project):
    pid = project()["id"]
    rid = _start(client, pid, steps=2)
    run_one("w1")
    all_ids = [e["id"] for e in client.get(f"/api/projects/{pid}/runs/{rid}/events").json()]
    with client.websocket_connect(f"/ws/projects/{pid}/runs/{rid}?since={all_ids[2]}", headers=ORIGIN) as ws:
        assert [e["id"] for e in _drain(ws)] == all_ids[3:]


def test_pushes_live_events_while_the_run_plays(client, project):
    """Connect first, run afterwards: events must arrive through LISTEN/NOTIFY, in order, ending with done."""
    pid = project()["id"]
    rid = _start(client, pid, steps=4, pause_s=0.1)
    assert client.app.state.hub.listening.wait(5)
    with client.websocket_connect(f"/ws/projects/{pid}/runs/{rid}", headers=ORIGIN) as ws:
        first = ws.receive_json()
        assert first["payload"]["state"] == "queued"
        t0 = time.monotonic()
        worker = threading.Thread(target=run_one, args=("w1",))
        worker.start()
        evs = _drain(ws)
        worker.join()
    assert time.monotonic() - t0 < 4.5, "events came from the 5 s safety poll, not from NOTIFY"
    lines = [ln for e in evs if e["type"] == "log" for ln in e["payload"]["lines"]]
    assert lines == ["step 1 of 4", "step 2 of 4", "step 3 of 4", "step 4 of 4", "ping finished"]
    assert evs[-1]["payload"]["state"] == "done"


@pytest.mark.parametrize("headers", [{"origin": "https://evil.example"}, {}])
def test_foreign_or_missing_origin_is_refused(client, project, headers):
    pid = project()["id"]
    rid = _start(client, pid)
    client.headers.pop("Origin")  # the fixture's default origin would mask the "missing" case
    with pytest.raises(WebSocketDisconnect) as e, client.websocket_connect(f"/ws/projects/{pid}/runs/{rid}", headers=headers) as ws:
        ws.receive_json()
    assert e.value.code == 1008


def test_run_of_another_project_is_refused(client, project):
    a, b = project("A", "a")["id"], project("B", "b")["id"]
    rb = _start(client, b)
    with pytest.raises(WebSocketDisconnect) as e, client.websocket_connect(f"/ws/projects/{a}/runs/{rb}", headers=ORIGIN) as ws:
        ws.receive_json()
    assert e.value.code == 4404
