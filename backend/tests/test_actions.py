"""Every action is recorded (phase 1 of EXPLORER_PLAN v3): test steps on Android and the web, with pictures, boxes and
what each proved; pause and resume; and the app workspace views that read those records."""
import threading
import time

import pytest

from app.engine.android import device as devices
from app.engine.android.engine import Driver, run_case
from app.engine.context import RunContext
from app.runs import queue
from app.worker import run_one

from .conftest import load_demo
from .fake_android import FakeDevice
from .test_android_api import apk_bytes, upload


@pytest.fixture
def android_run(client, project, monkeypatch):
    fake = FakeDevice()
    monkeypatch.setattr(devices, "connect", lambda: fake)
    monkeypatch.setattr("app.engine.android.engine.SETTLE_S", 0)
    pid = project()["id"]
    app = upload(client, pid, apk_bytes()).json()
    env = app["environments"][0]["id"]
    client.post(f"/api/projects/{pid}/apps/environments/{env}/approve", json={"note": "staging build"})
    rid = client.post(f"/api/projects/{pid}/runs", json={"kind": "full", "environment_id": env}).json()["id"]
    assert run_one("w1") == rid
    assert client.get(f"/api/projects/{pid}/runs/{rid}").json()["state"] == "done"
    return {"pid": pid, "app": app["id"], "run": rid, "base": f"/api/projects/{pid}/apps/{app['id']}"}


def test_every_android_test_step_is_recorded_with_pictures_and_box(client, android_run):
    base = android_run["base"]
    acts = client.get(f"{base}/actions", params={"phase": "test", "limit": 1000}).json()
    assert acts, "test steps must be recorded"
    taps = [a for a in acts if a["kind"] == "tap"]
    assert taps and all(a["connector"] == "adb" and a["has_after"] and a["result_id"] for a in taps)
    assert all(len(a["element"]["bounds"]) == 4 for a in taps if a["status"] != "not_found")
    assert any(a["has_before"] for a in taps)  # a tap after launch has the launch screen as its before picture
    one = next(a for a in taps if a["has_before"])
    assert client.get(f"{base}/actions/{one['id']}/before").status_code == 200
    assert client.get(f"{base}/actions/{one['id']}/after").status_code == 200

    # what each test proved sits on its last action: a click alone is never "verified"
    by_case = {a["case_title"]: a for a in sorted(acts, key=lambda a: a["id"])}  # last action per case wins
    assert by_case["Tap “Crash me” on “Demo Movies”"]["status"] == "failed"
    assert by_case["The app opens"]["status"] == "functionally_verified"
    assert by_case["Tap “Movies” on “Demo Movies”"]["status"] == "interacted"


def test_every_android_test_keeps_its_video(client, android_run):
    pid, run = android_run["pid"], android_run["run"]
    res = client.get(f"/api/projects/{pid}/runs/{run}/results").json()["results"]
    ran = [r for r in res if r["status"] != "BLOCKED"]
    assert ran and all(any(e["type"] == "video" for e in r["evidence"]) for r in ran)


def test_workspace_views_read_the_records(client, android_run):
    base = android_run["base"]
    ov = client.get(f"{base}/overview").json()
    assert ov["screens"] == 4 and ov["elements"] > 0 and ov["actions"] > 0 and ov["results"].get("PASS")
    screens = client.get(f"{base}/screens").json()
    home = next(s for s in screens if s["title"] == "Demo Movies")
    detail = client.get(f"{base}/screens/{home['id']}").json()
    names = {e["name"]: e for e in detail["elements"]}
    assert names["Crash me"]["status"] == "failed" and names["Crash me"]["data"]["box"]
    assert detail["actions"]
    j = client.get(f"{base}/journeys").json()
    assert len(j["nodes"]) == 4 and j["edges"]
    assert client.get(f"{base}/elements", params={"status": "failed"}).json()
    assert any(e["type"] == "video" for e in client.get(f"{base}/evidence").json())


def test_workspace_is_not_shown_to_another_project(client, project, android_run):
    other = project("Other", "other")["id"]
    assert client.get(f"/api/projects/{other}/apps/{android_run['app']}/overview").status_code == 404
    acts = client.get(f"{android_run['base']}/actions").json()
    assert client.get(f"/api/projects/{other}/apps/{android_run['app']}/actions/{acts[0]['id']}/after").status_code == 404


def test_android_test_scrolls_to_a_control_below_the_fold(tmp_path):
    fake = FakeDevice()
    drv = Driver(fake, "com.demo.movies", settle_s=0, start_wait_s=0)
    seen: list[dict] = []
    case = {"steps": [{"do": "launch"}, {"do": "tap", "target": {"rid": "settings", "name": "Settings", "nth": 0, "role": "button"}},
                      {"do": "tap", "target": {"rid": "about", "name": "About", "nth": 0, "role": "button"}}],
            "expected": {"changes": True}}
    out = run_case(drv, case, tmp_path, on_action=seen.append, keep_video=True)
    assert out.status == "PASS", out.reason
    assert fake.swipes >= 1 and "about" in fake.taps
    assert [a["kind"] for a in seen] == ["launch", "tap", "scroll", "tap"]
    assert seen[-1]["before_shot"] and seen[-1]["element"]["bounds"]
    assert any(t == "video" for t, _, _ in out.evidence)


def test_a_control_that_is_nowhere_is_not_found_not_failed(tmp_path):
    drv = Driver(FakeDevice(), "com.demo.movies", settle_s=0, start_wait_s=0)
    seen: list[dict] = []
    case = {"steps": [{"do": "launch"}, {"do": "tap", "target": {"rid": "gone", "name": "Gone", "nth": 0, "role": "button"}}]}
    out = run_case(drv, case, tmp_path, on_action=seen.append)
    assert out.status == "INCONCLUSIVE" and seen[-1]["status"] == "not_found"
    assert not any(t == "video" for t, _, _ in out.evidence)  # kept only for failures unless asked


def test_pause_holds_the_run_between_actions_until_resumed():
    ctx = RunContext({"id": 0, "params": {}})
    ctx.emit = lambda *a: None  # no run row behind this context
    ctx.paused = True
    threading.Timer(0.6, lambda: setattr(ctx, "paused", False)).start()
    t0 = time.monotonic()
    ctx.check_abort()
    assert time.monotonic() - t0 >= 0.5


def test_pause_and_resume_through_the_api(client, project):
    pid = project()["id"]
    rid = client.post(f"/api/projects/{pid}/runs", json={"kind": "ping"}).json()["id"]
    assert client.post(f"/api/projects/{pid}/runs/{rid}/pause").status_code == 409  # queued: nothing to pause
    assert queue.claim("w1")["id"] == rid
    assert client.post(f"/api/projects/{pid}/runs/{rid}/pause").json()["paused"] is True
    assert queue.heartbeat(rid) == (False, True)
    assert client.post(f"/api/projects/{pid}/runs/{rid}/resume").json()["paused"] is False
    assert queue.heartbeat(rid) == (False, False)


shop = load_demo("site_shop")


@pytest.fixture(scope="module")
def shop_url():
    srv, url = shop.serve()
    yield url
    srv.shutdown()


def test_web_test_steps_are_recorded_with_box_and_video(client, project, shop_url):
    pid = project()["id"]
    app = client.post(f"/api/projects/{pid}/apps", json={"name": "Demo shop", "environment": {"base_url": shop_url}}).json()
    env = app["environments"][0]["id"]
    client.post(f"/api/projects/{pid}/apps/environments/{env}/approve", json={"note": "our own demo site"})
    rid = client.post(f"/api/projects/{pid}/runs", json={"kind": "full", "environment_id": env}).json()["id"]
    assert run_one("w1") == rid
    base = f"/api/projects/{pid}/apps/{app['id']}"
    acts = client.get(f"{base}/actions", params={"phase": "test", "limit": 1000}).json()
    taps = [a for a in acts if a["kind"] == "tap" and a["status"] != "not_found"]
    assert taps and all(a["connector"] == "playwright" and a["has_before"] and a["has_after"] for a in taps)
    assert all(a["element"]["bounds"] and a["element"]["properties"]["tag"] for a in taps)
    assert {a["status"] for a in acts} >= {"navigation_verified", "failed"}
    res = client.get(f"/api/projects/{pid}/runs/{rid}/results").json()["results"]
    passed = [r for r in res if r["status"] == "PASS"]
    assert passed and all(any(e["type"] == "video" for e in r["evidence"]) for r in passed)  # kept for every test
    els = client.get(f"{base}/elements").json()
    assert els and any(e["data"].get("box") for e in els)


def test_reports_in_every_format_match_the_dashboard(client, android_run):
    base = android_run["base"]
    ov = client.get(f"{base}/overview").json()
    d = client.get(f"{base}/reports/discovery.json").json()
    assert d["overview"]["screens"] == ov["screens"] and len(d["elements"]) == ov["elements"]
    csv_text = client.get(f"{base}/reports/discovery.csv").text
    assert csv_text.splitlines()[0].startswith("screen_title") and len(csv_text.splitlines()) == ov["elements"] + 1
    html = client.get(f"{base}/reports/discovery.html")
    assert html.status_code == 200 and "Application discovery report" in html.text and "Crash me" in html.text
    f = client.get(f"{base}/reports/functional.json").json()
    assert f["run"]["id"] == android_run["run"] and sum(f["summary"].values()) == len(f["results"])
    assert client.get(f"{base}/reports/functional.csv").text.count("\n") == len(f["results"]) + 1
    pdf = client.get(f"{base}/reports/functional.pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert client.get(f"{base}/reports/other.html").status_code == 404


def test_quick_test_presets_run_only_their_kinds(client, android_run):
    pid, run = android_run["pid"], android_run["run"]
    env = client.get(f"/api/projects/{pid}/runs/{run}").json()["environment_id"]
    bad = client.post(f"/api/projects/{pid}/runs", json={"kind": "execute", "environment_id": env, "params": {"kinds": ["rocket"]}})
    assert bad.status_code == 422
    rid = client.post(f"/api/projects/{pid}/runs", json={"kind": "execute", "environment_id": env, "params": {"kinds": ["launch"]}}).json()["id"]
    assert run_one("w1") == rid
    res = client.get(f"/api/projects/{pid}/runs/{rid}/results").json()["results"]
    assert [r["kind"] for r in res] == ["launch"]
    rid = client.post(f"/api/projects/{pid}/runs", json={"kind": "execute", "environment_id": env, "params": {"failed_only": True}}).json()["id"]
    assert run_one("w1") == rid
    res = client.get(f"/api/projects/{pid}/runs/{rid}/results").json()["results"]
    assert res and all(r["title"] in ("Tap “Crash me” on “Demo Movies”", "Tap “Do nothing” on “Demo Movies”") for r in res)
