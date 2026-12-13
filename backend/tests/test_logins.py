"""Phase 3: logins, one-time codes and sessions (T-AUTH-1..6), end to end against the demo login site."""
import sys
import threading
import time
from pathlib import Path

import psycopg
import pytest

from app.core.config import get_settings
from app.engine.totp import totp
from app.worker import run_one

from .conftest import load_demo

site = load_demo("site_login")

WRONG = "Wr0ng-Password-xyz"


@pytest.fixture
def demo():
    site.state.reset()
    srv, url = site.serve()
    yield url
    srv.shutdown()


@pytest.fixture
def env(client, project, demo):
    pid = project()["id"]
    app = client.post(f"/api/projects/{pid}/apps", json={"name": "Members site", "environment": {"base_url": demo}}).json()
    eid = app["environments"][0]["id"]
    client.post(f"/api/projects/{pid}/apps/environments/{eid}/approve", json={"note": "our own demo site"})
    return {"pid": pid, "app": app["id"], "env": eid, "url": demo}


def save_login(client, e, otp="totp", password=site.PASSWORD, **extra):
    body = {"login_url": e["url"] + "/login", "username": site.USER, "password": password, "otp_method": otp, **extra}
    if otp == "totp" and "otp_secret" not in extra:
        body["otp_secret"] = site.TOTP_SECRET
    return client.put(f"/api/projects/{e['pid']}/apps/environments/{e['env']}/login", json=body)


def start(client, e, kind, **params) -> int:
    r = client.post(f"/api/projects/{e['pid']}/runs", json={"kind": kind, "environment_id": e["env"], "params": params})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def run(client, e, rid) -> dict:
    assert run_one("w1") == rid
    return client.get(f"/api/projects/{e['pid']}/runs/{rid}").json()


def log_lines(client, e, rid) -> list[str]:
    return [ln for ev in client.get(f"/api/projects/{e['pid']}/runs/{rid}/events").json() if ev["type"] == "log" for ln in ev["payload"]["lines"]]


def leak_sweep(database, *values: str) -> None:
    """None of these values may appear in any table, saved file, run evidence or event."""
    with psycopg.connect(database) as con:
        tables = [r[0] for r in con.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")]
        dump = "\n".join(str(con.execute(f'SELECT coalesce(string_agg(t::text, E\'\\n\'), \'\') FROM "{t}" t').fetchone()[0]) for t in tables)
    files = [f for d in (get_settings().runs_dir, get_settings().secrets_dir) if d.exists() for f in d.rglob("*") if f.is_file()]
    for v in values:
        assert v not in dump, f"found in the database: {v[:3]}…"
        for f in files:
            assert v.encode() not in f.read_bytes(), f"found in {f.name}"


# ── API ─────────────────────────────────────────────────────────────────────

def test_saved_login_is_encrypted_and_never_shown_back(client, env, database):
    r = save_login(client, env)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body == {**body, "username": site.USER, "otp_method": "totp", "password_set": True}
    assert "password" not in body and "otp_secret" not in body and site.PASSWORD not in r.text
    got = client.get(f"/api/projects/{env['pid']}/apps/environments/{env['env']}/login")
    assert site.PASSWORD not in got.text and site.TOTP_SECRET not in got.text
    leak_sweep(database, site.PASSWORD, site.TOTP_SECRET)


@pytest.mark.parametrize("change", [
    {"otp_method": "totp", "otp_secret": "not base32 !"},
    {"otp_method": "none", "otp_secret": site.TOTP_SECRET},
    {"login_url": "https://evil.example/login"},
    {"password": ""},
    {"username": ""},
])
def test_bad_logins_are_refused(client, env, change):
    body = {"login_url": env["url"] + "/login", "username": site.USER, "password": site.PASSWORD, "otp_method": "none", **change}
    assert client.put(f"/api/projects/{env['pid']}/apps/environments/{env['env']}/login", json=body).status_code == 422


def test_validation_errors_do_not_echo_the_password(client, env):
    body = {"login_url": "https://evil.example/login", "username": site.USER, "password": "Echo-Me-123", "otp_method": "none"}
    r = client.put(f"/api/projects/{env['pid']}/apps/environments/{env['env']}/login", json=body)
    assert r.status_code == 422 and "Echo-Me-123" not in r.text


def test_logins_are_scoped_to_their_project(client, env, project):
    save_login(client, env)
    other = project("Other", "other")["id"]
    base = f"/api/projects/{other}/apps/environments/{env['env']}/login"
    assert client.get(base).status_code == 404
    assert client.delete(base).status_code == 404
    assert client.put(base, json={"login_url": env["url"] + "/login", "username": "x", "password": "y"}).status_code == 404


def test_no_secret_key_means_a_clear_503(client, env, monkeypatch):
    monkeypatch.setattr(get_settings(), "secret_key", "")
    r = save_login(client, env)
    assert r.status_code == 503 and "SECRET_KEY" in r.json()["detail"]


def test_otp_endpoint_only_for_a_waiting_run(client, env):
    rid = client.post(f"/api/projects/{env['pid']}/runs", json={"kind": "ping"}).json()["id"]
    assert client.post(f"/api/projects/{env['pid']}/runs/{rid}/otp", json={"code": "123456"}).status_code == 409
    assert client.post(f"/api/projects/{env['pid']}/runs/{rid}/otp", json={"code": "12; DROP"}).status_code == 422


# ── End to end ──────────────────────────────────────────────────────────────

def test_totp_login_then_tests_run_signed_in(client, env, database):
    save_login(client, env)
    state = run(client, env, start(client, env, "full"))
    assert state["state"] == "done", state["error"]
    model = client.get(f"/api/projects/{env['pid']}/apps/{env['app']}/model").json()
    assert {"/members", "/orders"} <= {s["template"] for s in model["screens"]}  # members-only pages were explored
    res = client.get(f"/api/projects/{env['pid']}/runs/{state['id']}/results").json()
    by = {r["key"]: r for r in res["results"]}
    assert by["page:/orders"]["status"] == "PASS"
    assert by["button:/members:Say hello"]["status"] == "PASS"
    assert by["nav:Log out->/logout"]["status"] == "BLOCKED"  # never pressed
    assert site.state.login_posts == 1 and len(site.state.sessions) == 1  # logged in once, never logged out
    info = client.get(f"/api/projects/{env['pid']}/apps/environments/{env['env']}/login").json()
    assert info["session_saved_at"] is not None
    leak_sweep(database, site.PASSWORD, site.TOTP_SECRET)

    # a second run reuses the session: no new login
    assert run(client, env, start(client, env, "execute"))["state"] == "done"
    assert site.state.login_posts == 1


def test_code_typed_by_a_person(client, env, database, monkeypatch):
    monkeypatch.setattr(get_settings(), "otp_wait_s", 30)  # fail fast, not after 5 minutes
    save_login(client, env, otp="manual")
    rid = start(client, env, "login")
    sent: list[str] = []

    def person() -> None:
        for _ in range(200):
            if client.get(f"/api/projects/{env['pid']}/runs/{rid}").json()["state"] == "waiting_otp":
                code = totp(site.TOTP_SECRET)
                sent.append(code)
                assert client.post(f"/api/projects/{env['pid']}/runs/{rid}/otp", json={"code": code}).status_code == 202
                return
            time.sleep(0.1)

    t = threading.Thread(target=person)
    t.start()
    state = run(client, env, rid)
    t.join()
    assert state["state"] == "done", state["error"]
    assert sent and site.state.otp_posts == 1
    events = client.get(f"/api/projects/{env['pid']}/runs/{rid}/events").json()
    assert any(e["type"] == "otp_required" for e in events)
    assert [e["payload"]["state"] for e in events if e["type"] == "state"].count("waiting_otp") == 1
    leak_sweep(database, site.PASSWORD, sent[0])


def test_wrong_password_is_tried_once_only(client, env):
    save_login(client, env, otp="none", password=WRONG)
    state = run(client, env, start(client, env, "login"))
    assert state["state"] == "error" and "not accept the username or password" in state["error"]
    assert site.state.login_posts == 1


def test_captcha_stops_the_login(client, env):
    site.state.captcha = True
    save_login(client, env)
    state = run(client, env, start(client, env, "login"))
    assert state["state"] == "error" and "captcha" in state["error"]
    assert site.state.login_posts == 0


def test_two_step_login(client, env):
    site.state.two_step = True
    save_login(client, env)
    assert run(client, env, start(client, env, "login"))["state"] == "done"
    assert site.state.login_posts == 1


def test_expired_session_logs_in_again_once(client, env):
    save_login(client, env)
    assert run(client, env, start(client, env, "login"))["state"] == "done"
    site.expire_sessions()
    rid = start(client, env, "discover")
    state = run(client, env, rid)
    assert state["state"] == "done", state["error"]
    assert site.state.login_posts == 2
    assert any("No working login session" in ln for ln in log_lines(client, env, rid))


def test_no_code_in_time_stops_the_login(client, env, monkeypatch):
    monkeypatch.setattr(get_settings(), "otp_wait_s", 3)
    save_login(client, env, otp="manual")
    state = run(client, env, start(client, env, "login"))
    assert state["state"] == "error" and "No one-time code arrived" in state["error"]


def test_changing_the_login_forgets_the_old_session(client, env):
    save_login(client, env)
    assert run(client, env, start(client, env, "login"))["state"] == "done"
    save_login(client, env)  # e.g. a new password
    info = client.get(f"/api/projects/{env['pid']}/apps/environments/{env['env']}/login").json()
    assert info["session_saved_at"] is None
    assert not list(get_settings().secrets_dir.glob("session-*.bin"))


def test_app_style_login_pop_up_then_email_then_code(client, env, database):
    """A language pop-up hides the form, email sits behind a tab, the site sends a code and asks no password, no <form>."""
    site.state.app_style = True
    body = {"login_url": env["url"] + "/login", "username": site.USER, "otp_method": "totp", "otp_secret": site.TOTP_SECRET,
            "before_clicks": ["Telugu", "Save Preference", "Email"]}
    r = client.put(f"/api/projects/{env['pid']}/apps/environments/{env['env']}/login", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["before_clicks"] == ["Telugu", "Save Preference", "Email"] and r.json()["password_set"] is False
    state = run(client, env, start(client, env, "login"))
    assert state["state"] == "done", state["error"]
    assert site.state.login_posts == 1 and site.state.otp_posts == 1 and len(site.state.sessions) == 1

    # the saved session is recognised: the next run does not log in again
    assert run(client, env, start(client, env, "discover"))["state"] == "done"
    assert site.state.login_posts == 1
    site.expire_sessions()  # and a dead one is noticed
    assert run(client, env, start(client, env, "discover"))["state"] == "done"
    assert site.state.login_posts == 2


def test_app_style_login_works_with_no_help(client, env):
    """Nothing set up: the engine passes the pop-up and finds the Email tab by itself, and uses no password."""
    site.state.app_style = True
    save_login(client, env)  # a password is saved, but this site never asks for it
    rid = start(client, env, "login")
    state = run(client, env, rid)
    assert state["state"] == "done", state["error"]
    assert site.state.login_posts == 1 and site.state.otp_posts == 1
    lines = log_lines(client, env, rid)
    assert any("Save Preference" in ln for ln in lines) and any("pressing “Email”" in ln for ln in lines)
    assert run(client, env, start(client, env, "discover"))["state"] == "done"
    assert site.state.login_posts == 1  # the saved session was recognised
    site.expire_sessions()
    assert run(client, env, start(client, env, "discover"))["state"] == "done"
    assert site.state.login_posts == 2  # and a dead one was noticed


def test_a_page_with_no_login_at_all_still_explains(client, env):
    save_login(client, env, otp="none")
    with psycopg.connect(get_settings().database_url) as con:  # point the login at a page with no form
        con.execute("UPDATE credentials SET login_url = %s", (env["url"] + "/",))
    state = run(client, env, start(client, env, "login"))
    assert state["state"] == "error" and "No login form" in state["error"]


def test_saving_again_without_a_password_keeps_the_old_one(client, env):
    save_login(client, env)
    body = {"login_url": env["url"] + "/login", "username": site.USER, "otp_method": "totp", "otp_secret": site.TOTP_SECRET}
    assert client.put(f"/api/projects/{env['pid']}/apps/environments/{env['env']}/login", json=body).json()["password_set"] is True
    assert run(client, env, start(client, env, "login"))["state"] == "done"
