"""Web driver + run/replay loop against the local fixture site. The LLM is replaced by a scripted fake."""
import json
import re
import threading
from pathlib import Path

import pytest

import core
import serve
from web import WebDriver

SECRETS = {"TEST_USER": "alice_fixture", "TEST_PASS": "hunter2pw"}


@pytest.fixture(scope="module")
def site():
    s = serve.server()
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_address[1]}"
    s.shutdown()


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    for k, v in SECRETS.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(core, "ROOT", tmp_path)


def scripted(monkeypatch, script):
    """Fake decide(): each item is (tool, element-name-or-None, args); finds the ref by name in the observation."""
    it = iter(script)
    prompts = []

    def fake(messages, tools):
        prompts.append(messages)
        tool, name, args = next(it)
        args = dict(args)
        if name:
            kind, _, label = name.rpartition(":")  # "button:Sign in" pins the kind when names repeat
            m = re.search(rf'^\[(\d+)\]\*? {re.escape(kind) if kind else r"\w+"} "{re.escape(label)}"',
                          messages[1]["content"], re.M)
            assert m, f"{name} not on screen:\n{messages[1]['content']}"
            args["ref"] = int(m.group(1))
        return {"tool": tool, "args": args}
    monkeypatch.setattr(core, "decide", fake)
    return prompts


LOGIN_FORM = [
    ("type", "Username", {"text": "{{TEST_USER}}"}),
    ("type", "Password", {"text": "{{TEST_PASS}}"}),
    ("tap", "button:Sign in", {}),
    ("assert_text", None, {"text": "Welcome"}),
    ("type", "Full name", {"text": "Ann Lee"}),
    ("select", "Topic", {"option": "Shipping"}),
    ("type", "Message", {"text": "Where is my parcel?"}),
    ("tap", "Submit", {}),
    ("assert_text", None, {"text": "your message was sent"}),
    ("done", None, {"passed": True, "reason": "logged in and submitted the form"}),
]


def all_output(root: Path) -> str:
    return "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in root.rglob("*") if p.suffix in (".json", ".html"))


def test_run_then_replay_without_llm(site, monkeypatch, tmp_path, capsys):
    prompts = scripted(monkeypatch, LOGIN_FORM)
    d = WebDriver(site + "/index.html")
    try:
        data = core.run(d, "web", "Log in and submit the contact form", "login_form", {"url": site + "/index.html"})
    finally:
        d.close()
    assert data["passed"], data["reason"]
    assert data["llm_calls"] == 10
    test = json.loads((tmp_path / "tests" / "login_form.json").read_text())
    assert test["steps"][0] == {"tool": "type", "args": {"text": "{{TEST_USER}}"},
                                "locator": {"by": "role", "role": "textbox", "value": "Username"}}
    assert test["steps"][2]["locator"] == {"by": "testid", "value": "login-btn"}

    def no_llm(*a):
        raise AssertionError("replay must not call the LLM")
    monkeypatch.setattr(core, "decide", no_llm)
    d = WebDriver(site + "/index.html")
    try:
        rep = core.replay(d, test)
    finally:
        d.close()
    assert rep["passed"], rep["reason"]
    assert rep["llm_calls"] == 0
    # no secret anywhere: reports, recorded test, console output, prompts sent to the LLM
    text = all_output(tmp_path) + capsys.readouterr().out + json.dumps(prompts)
    assert "Welcome, {{TEST_USER}}" in text  # the page echoed the username: it was masked, not dropped
    for v in SECRETS.values():
        assert v not in text


def test_replay_reports_missing_element(site, monkeypatch, tmp_path):
    test = {"name": "broken", "platform": "web", "target": {"url": site + "/index.html"}, "steps": [
        {"tool": "type", "args": {"text": "x"}, "locator": {"by": "label", "value": "Username"}},
        {"tool": "tap", "locator": {"by": "testid", "value": "no-such-button"}}]}
    d = WebDriver(site + "/index.html")
    try:
        rep = core.replay(d, test)
    finally:
        d.close()
    assert not rep["passed"] and rep["failed_step"] == 2
    assert "element not found" in rep["actual"]


def test_console_error_and_500_fail_the_run(site, monkeypatch):
    scripted(monkeypatch, [("tap", "Diagnostics", {}), ("tap", "Back to contact", {}), ("tap", "Broken report", {}),
                           ("assert_text", None, {"text": "500"}), ("done", None, {"passed": True, "reason": "ok"})])
    d = WebDriver(site + "/index.html")
    try:
        d.page.evaluate("sessionStorage.setItem('user','u')")
        d.page.goto(site + "/form.html")
        data = core.run(d, "web", "visit pages", "errs", {"url": site})
    finally:
        d.close()
    errors = [e for s in data["steps"] for e in s["fatal"]]
    assert any("Diagnostics widget failed" in e for e in errors)
    assert any("http 500" in e for e in errors)
    assert not data["passed"] and "app error" in data["reason"]
    scripted(monkeypatch, [("tap", "Diagnostics", {}), ("assert_text", None, {"text": "Diagnostics"}),
                           ("done", None, {"passed": True, "reason": "ok"})])
    d = WebDriver(site + "/index.html")
    try:
        d.page.evaluate("sessionStorage.setItem('user','u')")
        d.page.goto(site + "/form.html")
        data_ok = core.run(d, "web", "g", "errs2", {"url": site}, allow_errors=True)
    finally:
        d.close()
    assert data_ok["passed"]


def test_offsite_navigation_is_blocked(site, monkeypatch):
    scripted(monkeypatch, [("tap", "Help (external site)", {}), ("done", None, {"passed": True, "reason": "x"})])
    d = WebDriver(site + "/index.html")
    try:
        data = core.run(d, "web", "open help", "offsite", {"url": site})
    finally:
        d.close()
    assert not data["passed"] and "outside 127.0.0.1" in data["reason"]
    assert "example.com" in data["reason"]


def test_destructive_and_bad_actions_are_rejected_and_counted(site, monkeypatch):
    scripted(monkeypatch, [("tap", "Delete account", {}), ("press", None, {"key": "up"}), ("tap", None, {"ref": 99}),
                           ("assert_text", None, {"text": "Contact us"}), ("done", None, {"passed": True, "reason": "ok"})])
    d = WebDriver(site + "/index.html")
    try:
        d.page.evaluate("sessionStorage.setItem('user','u')")
        d.page.goto(site + "/form.html")
        data = core.run(d, "web", "g", "guard", {"url": site}, max_steps=6)
        assert d.page.get_by_text("Account deleted!").count() == 0  # the click never happened
    finally:
        d.close()
    kinds = [s["kind"] for s in data["steps"]]
    assert kinds[:3] == ["rejected"] * 3
    assert "destructive" in data["steps"][0]["result"] and "not allowed on web" in data["steps"][1]["result"]
    assert data["passed"]


def test_step_budget(site, monkeypatch):
    scripted(monkeypatch, [("scroll", None, {"direction": "down"})] * 3)
    d = WebDriver(site + "/index.html")
    try:
        data = core.run(d, "web", "g", "budget", {"url": site}, max_steps=3)
    finally:
        d.close()
    assert not data["passed"] and "budget" in data["reason"] and data["llm_calls"] == 3
