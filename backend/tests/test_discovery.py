"""PLAN-AI end to end: an unseen age gate passed by the AI once then learned, a person unblocking a login, the app map
(features, links between screens, learned steps) for a website and an Android app."""
import threading
import time

from app.engine import ai as ai_mod
from app.engine.ai import Advice, AiPlan, Labels, ScreenLabel, Verdict
from app.engine.android import device as devices
from app.worker import run_one

from .conftest import load_demo
from .fake_android import FakeDevice
from .test_ai import groq_reply
from .test_android_api import apk_bytes, upload

site = load_demo("site_login")
shop = load_demo("site_shop")


class ScreenReadingClient:
    """A stand-in for the Groq client that answers by reading the request, like the real model would."""

    def __init__(self):
        self.calls: list[str] = []

    def post(self, path, json):
        schema = {s.__name__: s for s in (Advice, Labels, AiPlan)}.get(json["response_format"]["json_schema"]["name"])
        content = json["messages"][1]["content"]
        text = content if isinstance(content, str) else next(c["text"] for c in content if c["type"] == "text")
        self.calls.append(json["response_format"]["json_schema"]["name"])
        if schema is Advice:
            el = next((ln.split(" ")[0] for ln in text.splitlines() if "] Yes, I am" in ln), None)
            ans = Advice(kind="age_gate", element=el, reason="an age gate") if el else Advice(kind="app", reason="the site")
        elif schema is Labels:
            keys = [ln.split(":")[0] for ln in text.splitlines() if ln[:12].isalnum() and ":" in ln]
            ans = Labels(labels=[ScreenLabel(screen=k, feature="Members area") for k in keys])
        elif schema is AiPlan:
            ans = AiPlan(cases=[])
        else:
            ans = Verdict(worked="yes", reason="fine")
        return groq_reply(ans, (1000, 200))


def _site_env(client, project, url, ai_mode="off"):
    pid = project()["id"]
    p = client.get(f"/api/projects/{pid}").json()
    client.patch(f"/api/projects/{pid}", json={"settings": {**p["settings"], "ai_mode": ai_mode}})
    app = client.post(f"/api/projects/{pid}/apps", json={"name": "Site", "environment": {"base_url": url}}).json()
    env = app["environments"][0]["id"]
    client.post(f"/api/projects/{pid}/apps/environments/{env}/approve", json={"note": "our own demo site"})
    return {"pid": pid, "app": app["id"], "env": env, "url": url}


def _run(client, e, kind) -> dict:
    rid = client.post(f"/api/projects/{e['pid']}/runs", json={"kind": kind, "environment_id": e["env"]}).json()["id"]
    assert run_one("w1") == rid
    return client.get(f"/api/projects/{e['pid']}/runs/{rid}").json()


def test_an_unseen_age_gate_is_passed_by_the_ai_once_then_from_memory(client, project, monkeypatch):
    site.state.reset()
    site.state.gate = True
    srv, url = site.serve()
    try:
        fake = ScreenReadingClient()
        monkeypatch.setattr(ai_mod, "default_client", lambda: fake)
        e = _site_env(client, project, url, ai_mode="text")
        run = _run(client, e, "full")
        assert run["state"] == "done", run["error"]
        assert fake.calls.count("Advice") == 2  # the gate (it picked a real element), then "is this the site itself?"

        res = {r["key"]: r for r in client.get(f"/api/projects/{e['pid']}/runs/{run['id']}/results").json()["results"]}
        wave = next(r for k, r in res.items() if k.startswith("button:") and "Wave" in k)
        assert wave["status"] == "PASS", wave  # tests ran with the gate already passed

        m = client.get(f"/api/projects/{e['pid']}/apps/{e['app']}/map").json()
        assert [(s["element_name"], s["source"]) for s in m["steps"] if s["action"] == "tap"] == [("Yes, I am", "ai")]
        assert m["screens"] and {s["feature"] for s in m["screens"]} == {"Members area"}  # the AI's names
        assert m["links"], "links between screens are part of the map"

        before = fake.calls.count("Advice")
        assert _run(client, e, "full")["state"] == "done"
        assert fake.calls.count("Advice") == before  # second run: from memory, no AI
    finally:
        srv.shutdown()


def test_a_person_unblocks_a_login_once(client, project):
    site.state.reset()
    site.state.app_style = site.state.icon_tab = True
    srv, url = site.serve()
    try:
        e = _site_env(client, project, url)
        body = {"login_url": url + "/login", "username": site.USER, "otp_method": "totp", "otp_secret": site.TOTP_SECRET}
        assert client.put(f"/api/projects/{e['pid']}/apps/environments/{e['env']}/login", json=body).status_code == 200
        rid = client.post(f"/api/projects/{e['pid']}/runs", json={"kind": "login", "environment_id": e["env"]}).json()["id"]
        seen = {}

        def person():
            for _ in range(600):
                evs = client.get(f"/api/projects/{e['pid']}/runs/{rid}/events").json()
                ask = next((x for x in evs if x["type"] == "help_required"), None)
                if ask:
                    seen["prompt"] = ask["payload"]
                    seen["screen"] = client.get(f"/api/projects/{e['pid']}/runs/{rid}/help/screen").status_code
                    pick = next(c["id"] for c in ask["payload"]["choices"] if c["name"] == "✉")
                    r = client.post(f"/api/projects/{e['pid']}/runs/{rid}/help", json={"answer": pick})
                    seen["sent"] = r.status_code
                    return
                time.sleep(0.2)

        t = threading.Thread(target=person)
        t.start()
        assert run_one("w1") == rid
        t.join()
        got = client.get(f"/api/projects/{e['pid']}/runs/{rid}").json()
        assert got["state"] == "done", got["error"]
        assert seen["sent"] == 202 and seen["screen"] == 200 and "stuck" in seen["prompt"]["prompt"]

        # the answer is remembered: logging in again asks nothing
        rid2 = client.post(f"/api/projects/{e['pid']}/runs", json={"kind": "login", "environment_id": e["env"]}).json()["id"]
        assert run_one("w1") == rid2
        assert client.get(f"/api/projects/{e['pid']}/runs/{rid2}").json()["state"] == "done"
        evs = client.get(f"/api/projects/{e['pid']}/runs/{rid2}/events").json()
        assert not any(x["type"] == "help_required" for x in evs)

        steps = client.get(f"/api/projects/{e['pid']}/apps/{e['app']}/map").json()["steps"]
        person_step = next(s for s in steps if s["source"] == "person")
        assert client.delete(f"/api/projects/{e['pid']}/apps/{e['app']}/learned/{person_step['id']}").status_code == 204
        assert client.post(f"/api/projects/{e['pid']}/runs/{rid2}/help", json={"answer": "x"}).status_code == 409
    finally:
        srv.shutdown()


def test_website_map_has_features_and_links(client, project):
    srv, url = shop.serve()
    shop.set_variant("v1")
    try:
        e = _site_env(client, project, url)
        assert _run(client, e, "discover")["state"] == "done"
        m = client.get(f"/api/projects/{e['pid']}/apps/{e['app']}/map").json()
        assert m["screens"][0]["feature"] == "Home"
        assert "Search" in {s["feature"] for s in m["screens"]}
        fps = {s["fingerprint"] for s in m["screens"]}
        assert m["links"] and all(ln["from_fp"] in fps and ln["to_fp"] in fps for ln in m["links"])
        shot = client.get(f"/api/projects/{e['pid']}/apps/{e['app']}/screens/{m['screens'][0]['id']}/screenshot")
        assert shot.status_code == 200 and shot.headers["content-type"].startswith("image/")
        other = project("Other", "other")["id"]  # scoped: another project cannot read it
        assert client.get(f"/api/projects/{other}/apps/{e['app']}/map").status_code == 404
    finally:
        srv.shutdown()


def test_android_map_links_come_from_real_taps(client, project, monkeypatch):
    fake = FakeDevice()
    monkeypatch.setattr(devices, "connect", lambda: fake)
    monkeypatch.setattr("app.engine.android.engine.SETTLE_S", 0)
    pid = project()["id"]
    app = upload(client, pid, apk_bytes()).json()
    env = app["environments"][0]["id"]
    client.post(f"/api/projects/{pid}/apps/environments/{env}/approve", json={"note": "test build"})
    rid = client.post(f"/api/projects/{pid}/runs", json={"kind": "discover", "environment_id": env}).json()["id"]
    assert run_one("w1") == rid
    m = client.get(f"/api/projects/{pid}/apps/{app['id']}/map").json()
    titles = {s["fingerprint"]: s["title"] for s in m["screens"]}
    pairs = {(titles[ln["from_fp"]], ln["element"], titles[ln["to_fp"]]) for ln in m["links"]}
    assert ("Demo Movies", "Movies", "Movies") in pairs and ("Demo Movies", "Settings", "Settings") in pairs
    assert m["screens"][0]["feature"] == "Home" and "Settings" in {s["feature"] for s in m["screens"]}
