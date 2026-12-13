"""Phase 4: does the video really play (T-MEDIA-1..7, T-DEMO-9..14)."""
import pytest

from app.engine.generate import generate
from app.engine.web.crawl import Screen
from app.engine.web.media import FROZEN_S, change, longest_freeze, mean
from app.worker import run_one

from .conftest import load_demo

ott = load_demo("site_ott")

STILL, OTHER = bytes([120] * 576), bytes([120, 200] * 288)
NOISY_STILL = bytes([120 + (i % 3) for i in range(576)])  # codec noise on a still picture


def s(t):
    return {"t": t}


def test_freeze_needs_the_clock_moving_and_the_picture_still():
    assert change(STILL, NOISY_STILL) < 1.5                                    # noise is not motion
    assert longest_freeze([s(0), s(1), s(2), s(3)], [STILL, NOISY_STILL, STILL, NOISY_STILL]) == 3
    assert longest_freeze([s(0), s(1), s(2), s(3)], [STILL, OTHER, STILL, OTHER]) == 0      # moving picture
    assert longest_freeze([s(5), s(5), s(5), s(5)], [STILL] * 4) == 0                       # paused, not frozen
    assert longest_freeze([s(0), s(1), s(2), s(3), s(4)], [OTHER, STILL, STILL, OTHER, OTHER]) == 1  # longest run only
    assert FROZEN_S > 1


def test_brightness():
    assert mean(bytes([0] * 10)) == 0 and mean(bytes([255] * 10)) == 255


def test_pages_with_a_player_get_a_media_case():
    def screen(path, videos):
        facts = {"h1": path, "title": path, "links": [], "buttons": [], "tabs": [], "search": [], "forms": [], "videos": videos, "skeleton": "s"}
        return Screen(path, "https://ott.test" + path, path, 200, facts)
    cases = generate([screen("/", 0), screen("/watch/{slug}", 1)], [])
    media = [c for c in cases if c.kind == "media"]
    assert [c.key for c in media] == ["media:/watch/{slug}"]
    assert media[0].priority == 1 and "smoke" in media[0].suites


@pytest.fixture(scope="module")
def ott_url():
    srv, url = ott.serve()
    yield url
    srv.shutdown()


def test_demo_video_site_planted_faults(client, project, ott_url):
    pid = project()["id"]
    app = client.post(f"/api/projects/{pid}/apps", json={"name": "Videos", "environment": {"base_url": ott_url}}).json()
    env = app["environments"][0]["id"]
    client.post(f"/api/projects/{pid}/apps/environments/{env}/approve", json={"note": "our own demo site"})
    rid = client.post(f"/api/projects/{pid}/runs", json={"kind": "full", "environment_id": env}).json()["id"]
    assert run_one("w1") == rid
    assert client.get(f"/api/projects/{pid}/runs/{rid}").json()["state"] == "done"
    by = {r["key"]: r for r in client.get(f"/api/projects/{pid}/runs/{rid}/results").json()["results"]}

    def media(name):
        return by[f"media:/watch/{name}"]

    good = media("good")
    assert good["status"] == "PASS", (good["actual"], good["reason"])
    assert "subtitles" in good["actual"] and "pause and seek" in good["actual"]
    expect = {"black": ("critical", "black"), "silent": ("critical", "No sound"), "frozen": ("critical", "froze"),
              "nosubs": ("major", "Subtitles"), "slow": ("major", "Buffering")}
    for name, (severity, words) in expect.items():
        r = media(name)
        assert (r["status"], r["severity"]) == ("FAIL", severity), (name, r["actual"])
        assert words in r["actual"], (name, r["actual"])
    assert "froze" not in media("black")["reason"]  # one finding per fault, not two
    types = {e["type"] for e in media("frozen")["evidence"]}
    assert {"screenshot", "video", "console"} <= types       # frames + recording + measurements

    # audio-only and subtitles-only reruns: only that check decides, and each check is its own line
    def rerun(checks):
        r = client.post(f"/api/projects/{pid}/runs", json={"kind": "execute", "environment_id": env,
                                                          "params": {"kinds": ["media"], "checks": checks}}).json()["id"]
        assert run_one("w1") == r
        return {x["key"]: x for x in client.get(f"/api/projects/{pid}/runs/{r}/results").json()["results"]}

    sound = rerun(["sound"])
    assert sound["media:/watch/silent"]["status"] == "FAIL"
    assert sound["media:/watch/nosubs"]["status"] == "PASS"  # its subtitle fault is not part of a sound check
    lines = [s for s in sound["media:/watch/good"]["steps"] if s["do"] == "check"]
    assert [s["check"] for s in lines] == ["playback", "sound"] and all(s["ok"] for s in lines)
    subs = rerun(["subtitles"])
    assert subs["media:/watch/nosubs"]["status"] == "FAIL" and subs["media:/watch/silent"]["status"] != "FAIL"
