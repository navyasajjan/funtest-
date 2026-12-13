"""Phase 5 engine: screen reading on real dumps, exploring, writing and running tests on a scripted app (T-DROID)."""
from pathlib import Path

from app.engine.android.engine import Driver, explore, generate, run_case
from app.engine.android.ui import find, read
from app.projects.schemas import DEFAULT_NEVER_CLICK

from .fake_android import PKG, FakeDevice

FIX = Path(__file__).parent / "fixtures" / "android"
MEDIA3 = "androidx.media3.demo.main"


def test_reads_real_screens_from_a_device():
    home = read((FIX / "home.xml").read_text(encoding="utf-8"), MEDIA3)
    assert home.package == MEDIA3 and home.title == "ExoPlayer"
    assert {c.role for c in home.controls} == {"card", "button"}
    player = read((FIX / "player.xml").read_text(encoding="utf-8"), MEDIA3)
    assert player.has_video and not home.has_video
    dialog = read((FIX / "dialog.xml").read_text(encoding="utf-8"), MEDIA3)
    assert dialog.fingerprint not in (home.fingerprint, player.fingerprint)


def test_locator_ladder():
    home = read((FIX / "home.xml").read_text(encoding="utf-8"), MEDIA3)
    first = home.controls[0]
    assert find(home, first.locator) is first
    assert find(home, {"rid": "gone", "name": first.name}) is first      # id changed: found by name
    assert find(home, {"rid": "x", "name": "not there"}) is None


def _explore(dev=None):
    dev = dev or FakeDevice()
    drv = Driver(dev, PKG, settle_s=0)
    found = explore(drv, DEFAULT_NEVER_CLICK, read_only=True, max_screens=20, max_minutes=1,
                    shots=Path("C:/Users/Sai Navya/AppData/Local/Temp/claude/s/004651132403/scratchpad/droidshots"),
                    log=lambda m: None, should_stop=lambda: False)
    return drv, dev, found


def test_explore_finds_every_screen_and_what_each_tap_does():
    drv, dev, found = _explore()
    titles = sorted(f.title for f in found)
    assert titles == ["Demo Movies", "Movie details", "Movies", "Settings"]
    home = next(f for f in found if f.title == "Demo Movies")
    assert home.outcomes == {"Movies": "screen", "Settings": "screen", "Crash me": "crash", "Delete account": "blocked",
                             "Do nothing": "nothing", "Share": "left"}
    assert "delete" not in dev.taps                      # never pressed
    movies = next(f for f in found if f.title == "Movies")
    assert sum(1 for k in movies.outcomes if k.startswith("Movie ")) == 1   # one card per list, not all three


def test_explore_goes_back_instead_of_restarting_and_reports_progress(tmp_path):
    from app.engine.android.engine import _is_ad
    dev = FakeDevice()
    launches, steps = [], []
    real_launch = dev.launch
    dev.launch = lambda p: (launches.append(p), real_launch(p))
    explore(Driver(dev, PKG, settle_s=0), DEFAULT_NEVER_CLICK, read_only=True, max_screens=20, max_minutes=1,
            shots=tmp_path, log=lambda m: None, should_stop=lambda: False, progress=lambda d, t: steps.append((d, t)))
    assert len(launches) < len(dev.taps) / 2          # was one restart per tap
    assert steps[-1] == (1, 1) and all(d < t for d, t in steps[:-1])
    assert _is_ad("Ad") and _is_ad("Ad 1 of 2") and not _is_ad("Adventure") and not _is_ad("Add to list")


def test_written_tests_run_with_the_right_verdicts(tmp_path):
    drv, dev, found = _explore()
    cases = generate(found, DEFAULT_NEVER_CLICK, read_only=True)
    by = {c.key.split(":", 2)[-1] if ":" in c.key else c.key: c for c in cases}
    assert by["Delete account"].blocked_reason
    assert by["Share"].expected == {"leaves_app": True}
    verdict = {}
    for name in ("launch", "Movies", "Crash me", "Do nothing", "Share", "Dark mode", "Play"):
        c = by[name]
        out = run_case(drv, {"steps": c.steps, "expected": c.expected}, tmp_path / name)
        verdict[name] = (out.status, out.severity)
    assert verdict == {"launch": ("PASS", None), "Movies": ("PASS", None), "Crash me": ("FAIL", "critical"),
                       "Do nothing": ("FAIL", "minor"), "Share": ("PASS", None), "Dark mode": ("PASS", None), "Play": ("PASS", None)}
    crash = run_case(drv, {"steps": by["Crash me"].steps, "expected": {}}, tmp_path / "again")
    assert "crashed" in crash.actual and any(t == "console" for t, _, _ in crash.evidence)


def test_a_vanished_control_is_inconclusive_not_failed(tmp_path):
    drv, _, found = _explore()
    case = {"steps": [{"do": "launch"}, {"do": "tap", "target": {"rid": "gone", "name": "Old button"}}], "expected": {"changes": True}}
    assert run_case(drv, case, tmp_path).status == "INCONCLUSIVE"


def test_screen_read_retries_while_the_app_is_starting(monkeypatch):
    """uiautomator says 'dumped' but leaves no file (or an empty one) while an app animates: read again, don't crash."""
    from app.engine.android import device
    monkeypatch.setattr(device.time, "sleep", lambda s: None)
    dev = device.Adb("emulator-5554", "adb")
    answers = iter(["", "ERROR: could not get idle state.", "<?xml version='1.0' ?><hierarchy rotation=\"0\"></hierarchy>"])
    monkeypatch.setattr(dev, "_run", lambda *a, **k: next(answers) if a[0] == "exec-out" else "")
    assert "<hierarchy" in dev.dump()

    monkeypatch.setattr(dev, "_run", lambda *a, **k: "")
    try:
        dev.dump()
        raise AssertionError("should have given up")
    except device.DeviceError as e:
        assert "could not read the screen" in str(e)


def test_reinstalling_the_same_app_keeps_its_name(monkeypatch):
    from app.engine.android import device
    dev = device.Adb("emulator-5554", "adb")
    monkeypatch.setattr(dev, "_run", lambda *a, **k: "package:ahaflix.tv\n" if a[:2] == ("shell", "pm") else "")
    assert dev.install(Path("app.apk"), known="ahaflix.tv") == "ahaflix.tv"
    try:
        dev.install(Path("app.apk"))
        raise AssertionError("no new app and none known must be an error")
    except device.DeviceError:
        pass


def test_start_waits_past_the_splash_screen(monkeypatch):
    from app.engine.android import engine
    monkeypatch.setattr(engine.time, "sleep", lambda s: None)
    screens = iter(["<hierarchy><node package='%s' class='android.widget.FrameLayout' bounds='[0,0][100,100]'/></hierarchy>" % PKG] * 2
                   + ["<hierarchy><node package='%s' class='android.widget.Button' text='Play' clickable='true' "
                      "bounds='[0,0][100,100]'/></hierarchy>" % PKG])

    screens = list(screens)

    class Dev:
        def stop(self, p): pass
        def clear_log(self): pass
        def launch(self, p): pass
        def dump(self): return screens.pop(0) if len(screens) > 1 else screens[0]  # then it stays on the last
    assert [c.name for c in engine.Driver(Dev(), PKG).fresh_start().controls] == ["Play"]


def test_start_gets_past_pop_ups_and_a_language_choice(monkeypatch):
    """An offer pop-up, then a language screen whose Save stays greyed out until a choice is made, then home."""
    from app.engine.android import engine
    monkeypatch.setattr(engine.time, "sleep", lambda s: None)
    node = "<node package='%s' class='android.view.View' clickable='true' enabled='%s' %s bounds='[0,%d][100,%d]'/>"
    offer = "<hierarchy>" + node % (PKG, "true", "content-desc='Close'", 0, 50) + node % (PKG, "true", "text='Grab Now'", 50, 99) + "</hierarchy>"
    lang = lambda saved: ("<hierarchy>" + node % (PKG, "true", "text='Telugu'", 0, 50)
                          + node % (PKG, "true" if saved else "false", "text='Save Preference'", 50, 99) + "</hierarchy>")
    home = "<hierarchy>" + node % (PKG, "true", "content-desc='Search'", 0, 50) + "</hierarchy>"
    state = {"screen": offer}
    taps = []

    class Dev:
        def stop(self, p): pass
        def clear_log(self): pass
        def launch(self, p): state["screen"] = offer
        def dump(self): return state["screen"]
        def tap(self, x, y):
            taps.append((state["screen"], y))
            if state["screen"] == offer and y < 50: state["screen"] = lang(False)
            elif state["screen"] == lang(False) and y < 50: state["screen"] = lang(True)
            elif state["screen"] == lang(True) and y > 50: state["screen"] = home
    lines = []
    drv = engine.Driver(Dev(), PKG, settle_s=0, log=lines.append)
    assert [c.name for c in drv.fresh_start().controls] == ["Search"]
    assert len(taps) == 3 and "Grab Now" not in str(lines)
    assert lines == ["On start, got past: “Close”, “Telugu”, “Save Preference”"]
    drv.fresh_start()
    assert len(lines) == 1  # said once per run, not on every replay


def _apk_with_manifest(tmp_path, package="ahaflix.tv"):
    """A minimal APK whose binary AndroidManifest.xml says <manifest package="...">, as Android's build tools write it."""
    import struct
    import zipfile
    strs = ["manifest", "package", package]
    offs, body = [], b""
    for t in strs:
        offs.append(len(body))
        body += struct.pack("<H", len(t)) + t.encode("utf-16-le") + b"\0\0"
    while len(body) % 4:
        body += b"\0"
    start = 28 + 4 * len(strs)
    pool = struct.pack("<HHIIIIII", 1, 28, start + len(body), len(strs), 0, 0, start, 0) + b"".join(struct.pack("<I", o) for o in offs) + body
    elem = (struct.pack("<HHIII", 0x0102, 16, 56, 1, 0xFFFFFFFF) + struct.pack("<IIHHHHHH", 0xFFFFFFFF, 0, 20, 20, 1, 0, 0, 0)
            + struct.pack("<IIIHBBI", 0xFFFFFFFF, 1, 2, 8, 0, 3, 2))
    apk = tmp_path / "app.apk"
    with zipfile.ZipFile(apk, "w") as z:
        z.writestr("AndroidManifest.xml", struct.pack("<HHI", 3, 8, 8 + len(pool) + len(elem)) + pool + elem)
        z.writestr("classes.dex", b"dex")
    return apk


def test_the_package_name_is_read_from_the_apk(tmp_path):
    from app.engine.android.apk import package_name
    assert package_name(_apk_with_manifest(tmp_path)) == "ahaflix.tv"
    bad = tmp_path / "bad.apk"
    bad.write_bytes(b"not a zip")
    assert package_name(bad) is None


def test_an_app_already_on_the_device_is_updated_with_no_uninstalling(tmp_path, monkeypatch):
    """Left there by an earlier failed run, and no name saved: before, this needed uninstalling by hand."""
    from app.engine.android import device
    dev = device.Adb("emulator-5554", "adb")
    calls = []

    def run(*a, **k):
        calls.append(a[:2])
        return "package:ahaflix.tv\npackage:com.other\n" if a[:2] == ("shell", "pm") else ""
    monkeypatch.setattr(dev, "_run", run)
    assert dev.install(_apk_with_manifest(tmp_path)) == "ahaflix.tv"
    assert ("uninstall", "ahaflix.tv") not in calls


def test_a_refused_update_replaces_the_old_copy(tmp_path, monkeypatch):
    from app.engine.android import device
    dev = device.Adb("emulator-5554", "adb")
    calls, refused = [], []

    def run(*a, **k):
        calls.append(a[:2])
        if a[0] == "install" and not refused:
            refused.append(1)
            raise device.DeviceError("adb install -r failed: Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE: signatures do not match]")
        return "package:ahaflix.tv\n" if a[:2] == ("shell", "pm") else ""
    monkeypatch.setattr(dev, "_run", run)
    assert dev.install(_apk_with_manifest(tmp_path)) == "ahaflix.tv"
    assert ("uninstall", "ahaflix.tv") in calls and [c for c in calls if c[0] == "install"].__len__() == 2


def test_a_compose_home_screen_with_a_banner_ad_is_the_app_with_a_tab_bar():
    """aha-like: the first words on screen are an ad's "Ad" label, and the bottom bar is plain Compose views."""
    from app.engine.android.ui import read
    node = lambda b, **kw: f'<node package="{PKG}" class="{kw.pop("cls", "android.view.View")}" bounds="{b}" ' + " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in kw.items()) + ">"
    tab = lambda x, w: node(f"[{x},2198][{x + 216},2334]", clickable="true") + node(f"[{x},2198][{x + 216},2334]", content_desc=w) + "</node>" + node(f"[{x},2280][{x + 216},2334]", text=w) + "</node></node>"
    xml = ('<?xml version="1.0"?><hierarchy>' + node("[0,0][1080,2424]", cls="android.widget.FrameLayout")
           + node("[0,310][1080,1055]", clickable="true", content_desc="Test Ad : Mansion House") + node("[150,950][190,990]", text="Ad") + "</node>"
           + node("[800,950][1040,1020]", text="Know more") + "</node></node>"
           + node("[913,154][1039,280]", clickable="true", content_desc="Search") + "</node>"
           + "".join(tab(x, w) for x, w in [(0, "Home"), (216, "Movies"), (432, "Shows"), (648, "Watch Free"), (864, "My Aha")])
           + "</node></hierarchy>")
    s = read(xml, PKG)
    assert not s.is_ad and s.title == "Home"
    assert [c.name for c in s.controls if c.role == "tab"] == ["Home", "Movies", "Shows", "Watch Free", "My Aha"]
    assert not any("Ad" in c.name for c in s.controls) and "Know more" not in s.texts  # the ad is neither tested nor "a change"
    alone = ('<?xml version="1.0"?><hierarchy>' + node("[0,0][1080,2424]", cls="android.widget.FrameLayout")
             + node("[0,0][1080,100]", text="Ad 1 of 2") + "</node>" + node("[980,0][1080,100]", clickable="true", content_desc="Skip") + "</node>"
             + "</node></hierarchy>")
    assert read(alone, PKG).is_ad  # a full-screen ad is still an ad
