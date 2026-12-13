"""Phase 6: the AI layer with a fake Groq client (no network, no cost) (T-AI-1..4)."""
import httpx
import pytest

from app.engine import ai as ai_mod
from app.engine.ai import Advice, Labels, Ai, AiCase, AiPlan, Verdict
from app.worker import run_one

from .conftest import load_demo

shop = load_demo("site_shop")


def groq_reply(answer, usage=(1000, 500)):
    """What Groq's chat completions endpoint returns: the answer as JSON text. A str answer is sent as is."""
    text = answer if isinstance(answer, str) else answer.model_dump_json()
    body = {"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1]}}
    return httpx.Response(200, json=body, request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"))


class FakeClient:
    """Stands in for the httpx client pointed at Groq. An int answer is an HTTP error status."""

    def __init__(self, answers, usage=(1000, 500)):
        self.answers, self.calls, self.usage = list(answers), [], usage

    def post(self, path, json):
        assert path == "/chat/completions"
        self.calls.append(json)
        ans = self.answers.pop(0) if self.answers else None
        if isinstance(ans, int):
            return httpx.Response(ans, request=httpx.Request("POST", "https://api.groq.com/openai/v1" + path))
        return groq_reply(ans if ans is not None else "{}", self.usage)


def ai(mode="text", budget=1.0, client=None, notes=None):
    notes = notes if notes is not None else []
    return Ai(mode, budget, lambda t: t.replace("hunter2", "•••"), notes.append, lambda: client), notes


def prompt_text(call) -> str:
    content = call["messages"][1]["content"]
    return content if isinstance(content, str) else " ".join(c.get("text", "") for c in content)


def test_off_means_no_calls_at_all():
    def boom():
        raise AssertionError("the AI client must not even be created when AI is off")
    a = Ai("off", 1.0, str, print, boom)
    assert a.propose_cases("map", []) == [] and a.second_look("t", {}, b"img") is None


def test_request_shape_and_scrubbing():
    c = FakeClient([AiPlan(cases=[])])
    a, _ = ai(client=c)
    a.propose_cases("- https://shop.test/ password hunter2", ["Open home"])
    kw = c.calls[0]
    assert kw["model"] and kw["response_format"]["json_schema"]["name"] == "AiPlan"
    assert kw["messages"][0]["role"] == "system" and isinstance(kw["messages"][1]["content"], str)  # text only: a plain string
    assert "hunter2" not in prompt_text(kw) and "•••" in prompt_text(kw)


def test_budget_cap_stops_further_calls():
    c = FakeClient([AiPlan(cases=[]), AiPlan(cases=[])], usage=(5_000_000, 500_000))  # $0.55 + $0.17 = $0.72 a call
    a, notes = ai(budget=1.0, client=c)
    a.propose_cases("m", [])
    a.propose_cases("m", [])
    a.propose_cases("m", [])
    assert len(c.calls) == 2 and not a.on and any("budget" in n for n in notes)


def test_bad_answers_and_errors_mean_no_help_not_a_crash():
    c = FakeClient(['{"cases": "not a list"}', 429, AiPlan(cases=[])])
    a, notes = ai(client=c)
    assert a.propose_cases("m", []) == [] and any("did not fit" in n for n in notes)
    assert a.propose_cases("m", []) == [] and any("HTTP 429" in n for n in notes) and a.on  # rate limit: skip, stay on
    a2, notes2 = ai(client=FakeClient([401]))
    assert a2.propose_cases("m", []) == [] and not a2.on and any("GROQ_API_KEY" in n for n in notes2)
    a3, notes3 = ai(client=None)  # no key configured
    assert a3.propose_cases("m", []) == [] and not a3.on and any("GROQ_API_KEY" in n for n in notes3)


def test_second_look_only_with_screens():
    c = FakeClient([Verdict(worked="no", reason="error banner")])
    assert ai(mode="text", client=c)[0].second_look("t", {}, b"img") is None and not c.calls
    v = ai(mode="screens", client=c)[0].second_look("t", {"dom_changes": True}, b"\xff\xd8img")
    part = c.calls[0]["messages"][1]["content"][0]
    assert v.worked == "no" and part["type"] == "image_url" and part["image_url"]["url"].startswith("data:image/jpeg;base64,")


# ── End to end on the demo shop ─────────────────────────────────────────────

@pytest.fixture
def shop_env(client, project):
    srv, url = shop.serve()
    shop.set_variant("v1")
    pid = project()["id"]
    p = client.get(f"/api/projects/{pid}").json()
    client.patch(f"/api/projects/{pid}", json={"settings": {**p["settings"], "ai_mode": "screens"}})
    app = client.post(f"/api/projects/{pid}/apps", json={"name": "Shop", "environment": {"base_url": url}}).json()
    env = app["environments"][0]["id"]
    client.post(f"/api/projects/{pid}/apps/environments/{env}/approve", json={"note": "our own demo site"})
    yield {"pid": pid, "app": app["id"], "env": env, "url": url}
    srv.shutdown()


def link(name):
    return {"do": "click", "target": {"role": "link", "name": name}}


def test_ai_tests_are_trialled_and_bad_ideas_dropped(client, shop_env, monkeypatch):
    u = shop_env["url"]
    plan = AiPlan(cases=[
        AiCase(title="Browse to a product from the menu", why="journey", steps=[{"do": "goto", "url": u + "/"}, link("Products"), link("Blue Lamp")],
               expected={"url_template": "/products/{n}"}),
        AiCase(title="Add to wishlist", why="made up", steps=[{"do": "goto", "url": u + "/"}, {"do": "click", "target": {"role": "button", "name": "Wishlist"}}],
               expected={"dom_changes": True}),
        AiCase(title="Visit partner site", why="off site", steps=[{"do": "goto", "url": "https://partner.example/"}], expected={"status_ok": True}),
        AiCase(title="Delete the account", why="unsafe", steps=[{"do": "goto", "url": u + "/account"}, {"do": "click", "target": {"role": "button", "name": "Delete account"}}],
               expected={"dom_changes": True}),
    ])
    verdicts = [Verdict(worked="no", reason="nothing useful shown")] + [Verdict(worked="yes", reason="fine")] * 30
    # the order the run asks in: is the start page the site itself? (once, then learned), feature names, tests, checks
    fake = FakeClient([Advice(kind="app", reason="the shop"), Labels(labels=[]), plan, *verdicts], usage=(2000, 300))
    monkeypatch.setattr(ai_mod, "default_client", lambda: fake)
    pid, env = shop_env["pid"], shop_env["env"]
    rid = client.post(f"/api/projects/{pid}/runs", json={"kind": "full", "environment_id": env}).json()["id"]
    assert run_one("w1") == rid
    assert client.get(f"/api/projects/{pid}/runs/{rid}").json()["state"] == "done"

    ai_cases = [c for c in client.get(f"/api/projects/{pid}/apps/{shop_env['app']}/cases").json() if c["source"] == "ai"]
    assert [c["title"] for c in ai_cases] == ["Browse to a product from the menu"]   # only the real journey survived

    results = client.get(f"/api/projects/{pid}/runs/{rid}/results").json()["results"]
    doubted = [r for r in results if "AI look" in r["reason"]]
    assert len(doubted) == 1 and doubted[0]["status"] == "INCONCLUSIVE"            # one pass downgraded
    assert all(r["status"] != "PASS" or "AI" not in r["reason"] for r in results)    # nothing upgraded
    planted = {"nav:Old offers->/old-offers", "button:/products/{n}:Add to cart", "button:/products/{n}:Check stock", "tab:/:Deals"}
    assert all(r["status"] == "FAIL" for r in results if r["key"] in planted)        # failures untouched by the AI
