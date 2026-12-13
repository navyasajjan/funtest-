"""Phase 5 through the API: APK upload checks, then explore and test on the scripted device (T-DROID, T-INT-2)."""
import io
import zipfile

import pytest

from app.engine.android import device as devices
from app.worker import run_one

from .fake_android import PKG, FakeDevice


def apk_bytes(manifest: bool = True, dex: bool = True) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        if manifest:
            z.writestr("AndroidManifest.xml", b"\x03\x00\x08\x00binary-xml")
        if dex:
            z.writestr("classes.dex", b"dex\n035\x00")
        z.writestr("res/raw/x", b"x")
    return buf.getvalue()


def upload(client, pid, body: bytes, name="Movies app"):
    return client.post(f"/api/projects/{pid}/apps/android", params={"name": name}, content=body,
                       headers={"Content-Type": "application/octet-stream"})


@pytest.mark.parametrize("body,why", [(b"hello", "not a zip"), (apk_bytes(manifest=False), "no manifest"),
                                       (apk_bytes(dex=False), "no code"), (b"", "empty")])
def test_files_that_are_not_android_apps_are_refused(client, project, body, why):
    assert upload(client, project()["id"], body).status_code == 422, why


def test_same_apk_twice_is_stored_once(client, project):
    pid = project()["id"]
    a = upload(client, pid, apk_bytes(), "One").json()["environments"][0]
    b = upload(client, pid, apk_bytes(), "Two").json()["environments"][0]
    assert a["base_url"] == b["base_url"] and a["apk_size"] == b["apk_size"] > 0
    assert upload(client, pid, apk_bytes(), "One").status_code == 409  # name taken


def test_android_app_explored_and_tested_end_to_end(client, project, monkeypatch):
    fake = FakeDevice()
    monkeypatch.setattr(devices, "connect", lambda: fake)
    monkeypatch.setattr("app.engine.android.engine.SETTLE_S", 0)
    pid = project()["id"]
    app = upload(client, pid, apk_bytes()).json()
    env = app["environments"][0]["id"]
    run = lambda: client.post(f"/api/projects/{pid}/runs", json={"kind": "full", "environment_id": env})  # noqa: E731
    assert run().status_code == 409  # not approved yet
    client.post(f"/api/projects/{pid}/apps/environments/{env}/approve", json={"note": "staging build from the app team"})
    rid = run().json()["id"]
    assert run_one("w1") == rid
    got = client.get(f"/api/projects/{pid}/runs/{rid}").json()
    assert got["state"] == "done", got["error"]
    assert fake.installed and client.get(f"/api/projects/{pid}/apps/{app['id']}").json()["environments"][0]["package"] == PKG

    res = client.get(f"/api/projects/{pid}/runs/{rid}/results").json()
    by = {r["title"]: r for r in res["results"]}
    assert by["The app opens"]["status"] == "PASS"
    crash = by["Tap “Crash me” on “Demo Movies”"]
    assert (crash["status"], crash["severity"]) == ("FAIL", "critical") and "crashed" in crash["actual"]
    assert {e["type"] for e in crash["evidence"]} >= {"screenshot", "console"}
    assert by["Tap “Delete account” on “Demo Movies”"]["status"] == "BLOCKED"
    assert by["Tap “Do nothing” on “Demo Movies”"]["status"] == "FAIL"
    assert by["Tap “Share” on “Demo Movies”"]["status"] == "PASS"
    assert "delete" not in fake.taps
    passed = {t for t, r in by.items() if r["status"] == "PASS"}
    assert {"Tap “Movies” on “Demo Movies”", "Tap “Dark mode” on “Settings”", "Tap “Play” on “Movie details”"} <= passed
    model = client.get(f"/api/projects/{pid}/apps/{app['id']}/model").json()
    assert "android" in model["features"] and model["stats"]["screen_types"] == 4


def test_no_device_is_a_clear_error(client, project, monkeypatch):
    def none():
        raise devices.DeviceError("No Android device is connected: start an emulator or plug in a phone (check `adb devices`)")
    monkeypatch.setattr(devices, "connect", none)
    pid = project()["id"]
    env = upload(client, pid, apk_bytes()).json()["environments"][0]["id"]
    client.post(f"/api/projects/{pid}/apps/environments/{env}/approve", json={"note": "staging build"})
    rid = client.post(f"/api/projects/{pid}/runs", json={"kind": "discover", "environment_id": env}).json()["id"]
    run_one("w1")
    got = client.get(f"/api/projects/{pid}/runs/{rid}").json()
    assert got["state"] == "error" and "No Android device" in got["error"]
