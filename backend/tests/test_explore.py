"""Exploring by pressing (EXPLORER_PLAN v3, phases 3-4): one AI call per step within max_steps, rejected picks count,
no caching per screen type, and a replay that makes zero AI calls."""
from types import SimpleNamespace

import pytest

from app.engine import ai as ai_mod
from app.engine.ai import Ai, NextStep
from app.engine.android import device as devices
from app.engine.explore import explore, replay
from app.engine.observe import Element, Observation
from app.worker import run_one

from .conftest import load_demo
from .fake_android import FakeDevice
from .test_android_api import apk_bytes, upload

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16

# a small app: Home has a nav bar (Movies, Settings) and content; Movies opens Details; "Do nothing" does nothing
APP = {
    "home": [("Movies", "movies", True), ("Settings", "settings", True), ("Do nothing", None, False), ("Delete account", "home", False)],
    "movies": [("Movie 1", "details", False)],
    "details": [("Play", None, False)],
    "settings": [("Dark mode", None, False)],
}


class FakeApp:
    platform = "android"

    def __init__(self):
        self.stack, self.toggles, self.presses = ["home"], 0, []

    def observe(self, screenshot: bool = False) -> Observation:
        here = self.stack[-1]
        els = [Element(f"a{i}", "button", name, in_nav=nav, bounds=[0, i * 100, 300, 80])
               for i, (name, _, nav) in enumerate(APP[here], start=1)]
        return Observation("android", here, f"{here}:{self.toggles}", here.title(), els, [here], PNG if screenshot else None, key=here)

    def act(self, element_id: str) -> None:
        name, to, _ = APP[self.stack[-1]][int(element_id[1:]) - 1]
        self.presses.append(name)
        if to and to != self.stack[-1]:
            self.stack.append(to)
        elif name in ("Play", "Dark mode"):
            self.toggles += 1

    def back(self) -> None:
        if len(self.stack) > 1:
            self.stack.pop()

    def restart(self) -> None:
        self.stack = ["home"]


class FakeLLM:
    """Answers next_step calls from a list (one element id each); counts every call."""

    def __init__(self, picks):
        self.picks, self.calls = list(picks), 0
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))

    def _parse(self, **kw):
        self.calls += 1
        el = self.picks.pop(0) if self.picks else "a1"
        out = NextStep(app_type="streaming", screen_kind="home", summary="a screen", element=el, level=1, reason="main navigation")
        return SimpleNamespace(parsed_output=out, usage=SimpleNamespace(input_tokens=10, output_tokens=10), stop_reason="end_turn")


def test_rules_press_navigation_first_and_record_every_step(tmp_path):
    app, rec = FakeApp(), []
    res = explore(app, max_steps=40, never_click=["delete"], record=rec.append, shots=tmp_path)
    assert app.presses[:2] == ["Movies", "Movie 1"]  # main navigation first, then down that branch
    assert {"Movies", "Settings", "Movie 1", "Play", "Dark mode", "Do nothing"} <= set(app.presses)
    assert "Delete account" not in app.presses
    by = {r.get("element", {}).get("name"): r for r in rec if r["kind"] == "tap"}
    assert by["Movies"]["status"] == "navigation_verified" and by["Movies"]["after_shot"]
    assert by["Do nothing"]["status"] == "failed" and by["Play"]["status"] == "interacted"
    assert by["Delete account"]["status"] == "blocked"
    assert all(r["reason"] for r in rec)
    assert ("home", "Movies", "movies") in res.links and res.stopped_by == "done"
    assert len(app.presses) == len(set(app.presses))  # never the same press twice on one kind of screen


def test_ai_run_stops_at_max_steps_one_call_per_step(tmp_path):
    llm = FakeLLM([])
    a = Ai("screens", 0.05, str, print, lambda: llm)
    res = explore(FakeApp(), max_steps=3, never_click=[], record=lambda r: None, ai=a, shots=tmp_path)
    assert (res.steps, llm.calls, res.stopped_by) == (3, 3, "steps")


def test_rejected_ai_picks_count_toward_the_budget(tmp_path):
    llm, rec = FakeLLM(["nope", "a99", "a1", "a1"]), []
    a = Ai("text", 1.0, str, print, lambda: llm)
    res = explore(FakeApp(), max_steps=4, never_click=[], record=rec.append, ai=a, shots=tmp_path)
    assert res.steps == 4 and llm.calls == 4 and res.rejected == 2
    rejected = [r for r in rec if r["status"] == "blocked"]
    assert len(rejected) == 2 and all(r["reason"].startswith("Rejected") and r["understanding"] for r in rejected)


def test_no_spending_cap_while_exploring(tmp_path):
    llm = FakeLLM([])
    a = Ai("text", 0.05, str, print, lambda: llm)
    a.budget.spent = 99.0  # far over the spending cap used by other AI features
    res = explore(FakeApp(), max_steps=5, never_click=[], record=lambda r: None, ai=a, shots=tmp_path)
    assert llm.calls == 5 and res.steps == 5


def test_replay_makes_zero_ai_calls_and_lands_on_the_same_screens(tmp_path):
    rec: list[dict] = []
    llm = FakeLLM([])
    explore(FakeApp(), max_steps=40, never_click=["delete"], record=rec.append,
            ai=Ai("text", 1.0, str, print, lambda: llm), shots=tmp_path / "e")
    calls = llm.calls
    recorded = [{**r, "seq": i} for i, r in enumerate(rec, 1) if r["kind"] in ("tap", "back", "restart") and r.get("status") != "blocked"]
    out: list[dict] = []
    counts = replay(FakeApp(), recorded, record=out.append, shots=tmp_path / "r")
    assert llm.calls == calls  # zero calls during the replay
    assert counts["different"] == 0 and counts["not_found"] == 0 and counts["same"] > 0
    assert all(r["chosen_by"] == "replay" for r in out)


@pytest.fixture
def android_app(client, project, monkeypatch):
    fake = FakeDevice()
    monkeypatch.setattr(devices, "connect", lambda: fake)
    monkeypatch.setattr("app.engine.android.engine.SETTLE_S", 0)
    pid = project()["id"]
    app = upload(client, pid, apk_bytes()).json()
    env = app["environments"][0]["id"]
    client.post(f"/api/projects/{pid}/apps/environments/{env}/approve", json={"note": "staging build"})
    return {"pid": pid, "app": app["id"], "env": env, "fake": fake}


def test_explore_and_replay_runs_on_android(client, android_app):
    pid, env = android_app["pid"], android_app["env"]
    run = lambda kind, **params: client.post(f"/api/projects/{pid}/runs", json={"kind": kind, "environment_id": env, "params": params}).json()["id"]  # noqa: E731
    rid = run("explore", max_steps=12)
    assert run_one("w1") == rid
    got = client.get(f"/api/projects/{pid}/runs/{rid}").json()
    assert got["state"] == "done", got["error"]
    base = f"/api/projects/{pid}/apps/{android_app['app']}"
    acts = client.get(f"{base}/actions", params={"run_id": rid, "limit": 500}).json()
    taps = [a for a in acts if a["kind"] == "tap"]
    assert taps and all(a["phase"] == "explore" and a["chosen_by"] == "rule" and a["reason"] for a in taps)
    assert sum(1 for a in taps if a["status"] != "blocked") <= 12
    assert "delete" not in android_app["fake"].taps
    assert any(a["status"] == "navigation_verified" for a in taps)

    rid2 = run("replay")
    assert run_one("w1") == rid2
    got = client.get(f"/api/projects/{pid}/runs/{rid2}").json()
    assert got["state"] == "done", got["error"]
    again = client.get(f"{base}/actions", params={"run_id": rid2, "limit": 500}).json()
    assert again and all(a["phase"] == "replay" and a["chosen_by"] == "replay" for a in again)
    assert not [a for a in again if a["status"] in ("failed", "not_found") and a["kind"] == "tap"]


def test_replay_without_an_exploration_is_a_clear_error(client, android_app):
    pid = android_app["pid"]
    rid = client.post(f"/api/projects/{pid}/runs", json={"kind": "replay", "environment_id": android_app["env"]}).json()["id"]
    run_one("w1")
    got = client.get(f"/api/projects/{pid}/runs/{rid}").json()
    assert got["state"] == "error" and "Explore" in got["error"]


def test_ai_off_makes_no_calls(tmp_path):
    def boom():
        raise AssertionError("no client when AI is off")
    res = explore(FakeApp(), max_steps=5, never_click=[], record=lambda r: None, ai=Ai("off", 1.0, str, print, boom), shots=tmp_path)
    assert res.steps == 5


def test_ai_answer_schema_is_what_the_explorer_reads():
    assert set(NextStep.model_fields) >= {"element", "reason", "level", "regions", "screen_kind", "summary"}
    assert ai_mod.EXPLORE_SYSTEM and "ONE element" in ai_mod.EXPLORE_SYSTEM


spa = load_demo("site_spa")


@pytest.fixture(scope="module")
def spa_url():
    srv, url = spa.serve()
    yield url
    srv.shutdown()


def test_web_explorer_finds_what_a_link_crawler_cannot(client, project, spa_url):
    """JS-only navigation behind a hamburger menu, an icon-only search, a clickable div: all pressed and verified."""
    pid = project()["id"]
    app = client.post(f"/api/projects/{pid}/apps", json={"name": "Spa", "environment": {"base_url": spa_url}}).json()
    env = app["environments"][0]["id"]
    client.post(f"/api/projects/{pid}/apps/environments/{env}/approve", json={"note": "our own demo site"})
    rid = client.post(f"/api/projects/{pid}/runs", json={"kind": "explore", "environment_id": env, "params": {"max_steps": 30}}).json()["id"]
    assert run_one("w1") == rid
    got = client.get(f"/api/projects/{pid}/runs/{rid}").json()
    assert got["state"] == "done", got["error"]
    acts = client.get(f"/api/projects/{pid}/apps/{app['id']}/actions", params={"run_id": rid, "limit": 500}).json()
    by = {}
    for a in sorted(acts, key=lambda a: a["id"]):
        if a["kind"] == "tap":
            by.setdefault(a["element"]["name"], a)
    reached = {a["to_screen"] for a in acts}
    assert {"/movies", "/settings", "/search", "/offers"} <= reached, reached
    assert by["Search"]["status"] == "navigation_verified"          # icon-only button, named from its svg title
    assert by["Offers"]["status"] == "navigation_verified"          # a clickable div
    assert by["Do nothing"]["status"] == "failed"
    assert by["Movies"]["element"]["properties"]["in_nav"] is True
    assert all(a["has_before"] and a["has_after"] for a in by.values() if a["status"] != "blocked")
    assert by["Movies"]["element"]["bounds"]
