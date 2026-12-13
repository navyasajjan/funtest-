import pytest

import core
from core import Element, Observation, allowed_package, fill, guard, mask, same_host, validate


def obs(platform="web", names=("Username", "Delete account", "Network")):
    return Observation(platform, "s", "a", [Element(i, "button", n, focused=(i == 3)) for i, n in enumerate(names, 1)])


@pytest.mark.parametrize("platform,action,why", [
    ("web", {"tool": "tap", "args": {"ref": 1}}, ""),
    ("web", {"tool": "fly", "args": {}}, "unknown tool"),
    ("web", {"tool": "press", "args": {"key": "up"}}, "not allowed on web"),
    ("androidtv", {"tool": "tap", "args": {"ref": 1}}, "not allowed on androidtv"),
    ("android", {"tool": "select", "args": {"ref": 1, "option": "x"}}, "not allowed on android"),
    ("web", {"tool": "tap", "args": {}}, "missing args"),
    ("web", {"tool": "tap", "args": {"ref": 9}}, "no element [9]"),
    ("web", {"tool": "tap", "args": {"ref": 1, "x": 2}}, "unexpected args"),
    ("web", {"tool": "wait", "args": {"seconds": 9}}, "between"),
    ("web", {"tool": "scroll", "args": {"direction": "left"}}, "must be one of"),
    ("androidtv", {"tool": "press", "args": {"key": "jump"}}, "must be one of"),
    ("androidtv", {"tool": "press", "args": {"key": "center"}}, ""),
    ("android", {"tool": "swipe", "args": {"direction": "left"}}, ""),
    ("web", {"tool": "done", "args": {"passed": "yes", "reason": "r"}}, "must be boolean"),
    ("web", {"tool": "type", "args": {"ref": 1, "text": 5}}, "must be string"),
])
def test_validate(platform, action, why):
    got = validate(action, platform, obs(platform))
    assert (why in got) if why else got == ""


def test_validate_coerces_numeric_strings():
    a = {"tool": "tap", "args": {"ref": "2"}}
    assert validate(a, "web", obs()) == "" and a["args"]["ref"] == 2


def test_destructive_block():
    o = obs()
    assert "destructive" in guard({"tool": "tap", "args": {"ref": 2}}, o, False)
    assert guard({"tool": "tap", "args": {"ref": 2}}, o, True) == ""
    assert guard({"tool": "tap", "args": {"ref": 1}}, o, False) == ""
    assert guard({"tool": "assert_visible", "args": {"ref": 2}}, o, False) == ""  # looking is fine
    tv = obs("androidtv", ("Home", "x", "Subscribe now"))  # [3] focused
    assert "destructive" in guard({"tool": "press", "args": {"key": "center"}}, tv, False)
    assert guard({"tool": "press", "args": {"key": "down"}}, tv, False) == ""
    assert core.DESTRUCTIVE.search("Remove from list") and not core.DESTRUCTIVE.search("Payments history")


def test_host_allowlist():
    assert same_host("http://127.0.0.1:8000/a", "127.0.0.1")
    assert same_host("about:blank", "shop.test")
    assert not same_host("https://example.com/", "127.0.0.1")
    assert not same_host("https://shop.test.evil.com/", "shop.test")


def test_package_allowlist():
    assert allowed_package("ahaflix.tv", "ahaflix.tv")
    assert allowed_package("com.google.android.permissioncontroller", "ahaflix.tv")
    assert not allowed_package("com.google.android.youtube", "ahaflix.tv")
    assert not allowed_package("com.google.android.tvlauncher", "ahaflix.tv")


def test_secret_fill_and_mask(monkeypatch):
    monkeypatch.setenv("TEST_USER", "alice@x.io")
    monkeypatch.setenv("TEST_PASS", "Pa55\"word")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_live_123")
    assert fill("{{TEST_USER}}/{{TEST_PASS}}") == 'alice@x.io/Pa55"word'
    with pytest.raises(ValueError):
        fill("{{TEST_MISSING}}")
    assert fill("{{GROQ_API_KEY}}") == "{{GROQ_API_KEY}}"  # only TEST_* can ever be typed
    m = mask({"a": ['hi alice@x.io pw=Pa55"word', "key gsk_live_123"]})
    assert m == {"a": ["hi {{TEST_USER}} pw={{TEST_PASS}}", "key {{GROQ_API_KEY}}"]}


def test_verdict_rules():
    ok = {"n": 1, "kind": "assert", "ok": True, "fatal": [], "action": "a", "result": "r"}
    bad = dict(ok, n=2, ok=False)
    crash = {"n": 3, "kind": "action", "ok": True, "fatal": ["FATAL EXCEPTION"], "action": "t", "result": "r"}
    done = {"passed": True, "reason": "fine"}
    assert core.verdict([ok], done, False, "")["passed"]
    v = core.verdict([ok, bad], done, False, "")
    assert not v["passed"] and v["failed_step"] == 2
    assert not core.verdict([ok, crash], done, False, "")["passed"]
    assert core.verdict([ok, crash], done, True, "")["passed"]  # --allow-errors
    assert not core.verdict([ok], None, False, "")["passed"]  # budget used up
    assert not core.verdict([ok], {"passed": False, "reason": "x"}, False, "")["passed"]
    assert not core.verdict([dict(ok, kind="action")], done, False, "")["passed"]  # nothing verified
    assert not core.verdict([ok], done, False, "left the app")["passed"]


def test_env_file_loads_without_overriding(tmp_path, monkeypatch):
    import tester
    monkeypatch.setenv("TEST_USER", "from-shell")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("TEST_PASS", raising=False)
    (tmp_path / ".env").write_text("# comment\nTEST_USER=from-file\nLLM_MODEL='m1'\nTEST_PASS=\n", encoding="utf-8")
    tester.load_env(tmp_path / ".env")
    import os
    assert os.environ["TEST_USER"] == "from-shell" and os.environ["LLM_MODEL"] == "m1" and "TEST_PASS" not in os.environ
