"""Android: explore an app by tapping, write tests from what was found, run them (PLAN Phase 5).

Explore: launch, read the screen, tap each control once (one card per list: they are all the same kind), note what
happened (new screen, same screen changed, nothing, left the app, crash), and queue new screens with the taps that
reach them. Tests always start from a fresh launch, so one failure can't break the next.
Every control and screen gets a level (levels.py): level 1 screens are explored first, and controls above
`max_level` are not tapped. The other cards of a list are listed as duplicates, not tapped.
"""
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.engine.android.device import Device
from app.engine.android.ui import AD_LABEL, AppScreen, Control, find, read
from app.engine.generate import CaseSpec
from app.engine.levels import classify
from app.engine.observe import AndroidConnector
from app.engine.onboard import Helpers, get_in
from app.engine.web.crawl import blocked_word
from app.engine.web.execute import Outcome

SETTLE_S = 1.5
MAX_SWIPES = 3  # how far down a list to look for a control before saying it is gone


@dataclass
class Found:
    fingerprint: str
    title: str
    path: list[dict[str, Any]]               # taps from launch to this screen
    controls: list[Control]
    has_video: bool
    outcomes: dict[str, str] = field(default_factory=dict)  # control name → screen | changed | nothing | left | crash
    screenshot: str | None = None
    targets: dict[str, str] = field(default_factory=dict)   # control name → the screen it opened (the app map's links)
    level: int = 1
    ad: bool = False


def control_level(c: Control, f: Found) -> int:
    return classify(c.role, c.name, main=not f.path and c.role == "tab", page_level=f.level)


class Driver:
    def __init__(self, dev: Device, package: str, settle_s: float = SETTLE_S, start_wait_s: float = 25,
                 log: Callable[[str], None] | None = None):
        self.dev, self.package, self.settle_s, self.start_wait_s = dev, package, settle_s, start_wait_s
        self.log, self._told = log, False
        self.helpers = Helpers()  # replaced by the handler with learned steps, the AI and a person

    def look(self) -> AppScreen:
        return read(self.dev.dump(), self.package)

    def fresh_start(self) -> AppScreen:
        self.dev.stop(self.package)
        self.dev.clear_log()
        self.dev.launch(self.package)
        # splash screens and loading spinners have nothing to tap: wait until the app shows something
        end = time.monotonic() + self.start_wait_s
        screen = self.look()
        while (not screen.controls or screen.package != self.package) and time.monotonic() < end:
            time.sleep(1)
            screen = self.look()
        return self._clear_start(screen)

    def _clear_start(self, screen: AppScreen) -> AppScreen:
        """Get past what stands before the app on every start (offer pop-ups, a language choice), so every start
        lands on the same home screen: otherwise steps recorded behind one pop-up cannot be replayed behind another.
        Learned steps and rules first; the AI and a person only on the run's first start (see onboard.get_in)."""
        h = self.helpers
        before = len(h.used)
        get_in(AndroidConnector(self), "start", h)
        if not self._told:
            h.ai = h.ask = None  # later starts replay what worked, without asking again
            notes = [st.element_name for st in h.used[before:] if st.action == "tap"]
            if notes and self.log:
                self.log("On start, got past: " + ", ".join(f"“{n}”" for n in notes))
            self._told = True
        return self.look()

    def tap(self, c: Control) -> AppScreen:
        self.dev.tap(*c.center)
        time.sleep(self.settle_s)
        return self.look()

    def back(self) -> AppScreen:
        self.dev.back()
        time.sleep(self.settle_s)
        return self.look()

    def swipe_up(self, scr: AppScreen) -> AppScreen:
        """Scroll the content up by about half a screen, to bring what is below the fold into view."""
        w, h = scr.size if scr.size[1] > 0 else (1080, 2000)
        self.dev.swipe(w // 2, int(h * 0.75), w // 2, int(h * 0.3))
        time.sleep(self.settle_s)
        return self.look()

    def locate(self, scr: AppScreen, loc: dict[str, Any], swipes: int = MAX_SWIPES) -> tuple[AppScreen, Control | None, int]:
        """Find a control: look again while the screen loads, then scroll down to it. Returns (screen, control, swipes)."""
        c = find(scr, loc)
        for _ in range(3):  # still loading: look again
            if c is not None:
                return scr, c, 0
            time.sleep(self.settle_s or 0)
            scr = self.look()
            c = find(scr, loc)
        n = 0
        while c is None and n < swipes:
            n += 1
            before = scr.signature
            scr = self.swipe_up(scr)
            c = find(scr, loc)
            if c is None and scr.signature == before:
                break  # nothing moved: the end of the list
        return scr, c, n

    def reach(self, path: list[dict[str, Any]]) -> AppScreen | None:
        scr = self.fresh_start()
        for loc in path:
            scr, c, _ = self.locate(scr, loc)
            if c is None:
                return None
            scr = self.tap(c)
        return scr


def _to_try(controls: list[Control], read_only: bool) -> list[Control]:
    """One card per list (the same kind of item), no text boxes when nothing may be changed."""
    seen_lists: set[str] = set()
    out = []
    for c in controls:
        if c.role == "input" and read_only:
            continue
        if c.role == "card":
            if c.rid in seen_lists:
                continue
            seen_lists.add(c.rid)
        out.append(c)
    return out


def explore(drv: Driver, never_click: list[str], read_only: bool, max_screens: int, max_minutes: float, shots: Path,
            log: Callable[[str], None], should_stop: Callable[[], bool], max_level: int = 3,
            progress: Callable[[int, int], None] = lambda done, total: None,
            record: Callable[[dict[str, Any]], None] = lambda a: None) -> list[Found]:
    """record gets every tap as it happens (an action: what, where, why, before/after pictures, what it proved)."""
    shots.mkdir(parents=True, exist_ok=True)
    start = drv.fresh_start()
    if start.package != drv.package:
        raise RuntimeError("The app did not open: its start screen never appeared.")
    deadline = time.monotonic() + max_minutes * 60
    found: dict[str, Found] = {}

    def add(scr: AppScreen, path: list[dict[str, Any]], level: int = 1) -> None:
        f = Found(scr.fingerprint, scr.title, path, scr.controls, scr.has_video, level=level, ad=scr.is_ad)
        shot = shots / f"{scr.fingerprint}.png"
        drv.dev.screenshot(shot)
        f.screenshot = str(shot)
        found[scr.fingerprint] = f
        log(f"new screen “{scr.title or scr.fingerprint}” ({len(scr.controls)} controls, level {level})")

    add(start, [])
    queue = [start.fingerprint]
    done = 0
    cur: AppScreen | None = start  # the screen on display: when Back got us there, no app restart is needed

    def total() -> int:  # grows as screens are found, so the bar can step back a little
        return sum(len(_to_try(f.controls, read_only)) for f in found.values() if not f.ad)

    while queue and len(found) <= max_screens:
        queue.sort(key=lambda fp: found[fp].level)  # main navigation first
        here = found[queue.pop(0)]
        if here.ad:
            continue  # ads change on every visit: trying their buttons only finds more ads
        for c in _to_try(here.controls, read_only):
            progress(done, max(done + 1, total()))
            done += 1
            if should_stop() or time.monotonic() > deadline:
                return list(found.values())
            level = control_level(c, here)
            if level > max_level:
                continue
            element = {"name": c.name, "role": c.role, "locator": c.locator, "bounds": _bounds(c),
                       "properties": {"resource_id": c.rid, "role": c.role}}
            why = f"Level {level}: " + ("a tab" if c.role == "tab" else "one card of this list" if c.role == "card" else "a control") + " on this screen"
            if word := blocked_word(c.name, never_click):
                here.outcomes[c.name] = "blocked"
                record({"kind": "tap", "from_screen": here.fingerprint, "to_screen": here.fingerprint, "element": element,
                        "level": level, "chosen_by": "rule", "status": "blocked", "reason": f"Not pressed: never-press word “{word}”",
                        "before_shot": here.screenshot})
                continue
            on_it = cur is not None and cur.package == drv.package and cur.fingerprint == here.fingerprint
            before = cur if on_it else drv.reach(here.path)
            if before is None:
                log(f"could not get back to “{here.title}” to try “{c.name}”")
                cur = None
                break
            cur = before
            target = find(before, c.locator)
            if target is None:
                continue
            after = cur = drv.tap(target)
            if drv.dev.crash_log(drv.package):
                here.outcomes[c.name] = "crash"
                log(f"tapping “{c.name}” crashed the app")
                cur = None  # restart next time, which also clears the crash log
            elif after.package != drv.package:
                here.outcomes[c.name] = "left"
                cur = drv.back()
            elif after.fingerprint != here.fingerprint:
                here.outcomes[c.name] = "screen"
                here.targets[c.name] = after.fingerprint
                if after.fingerprint not in found and len(found) < max_screens:
                    add(after, [*here.path, c.locator], max(level, here.level))
                    queue.append(after.fingerprint)
                cur = drv.back()
            else:
                here.outcomes[c.name] = "changed" if after.signature != before.signature else "nothing"
            outcome = here.outcomes[c.name]
            shot = shots / f"tap-{done}.png"
            if outcome == "screen" and after.fingerprint in found and found[after.fingerprint].screenshot:
                shot = Path(found[after.fingerprint].screenshot)  # the new screen was just pictured
            elif outcome != "left":
                drv.dev.screenshot(shot)
            status = {"crash": "failed", "left": "interacted", "screen": "navigation_verified", "changed": "interacted",
                      "nothing": "interacted" if c.role == "tab" else "failed"}[outcome]
            record({"kind": "tap", "from_screen": here.fingerprint, "to_screen": after.fingerprint, "element": element,
                    "level": level, "chosen_by": "rule", "status": status, "reason": why, "before_shot": here.screenshot,
                    "after_shot": str(shot) if outcome != "left" else None,
                    "verdict": {"what": {"crash": "The app crashed", "left": "Another app opened", "screen": "Opened another screen",
                                         "changed": "The screen changed", "nothing": "Nothing visible changed"}[outcome]}})
    progress(1, 1)
    return list(found.values())


def _is_ad(title: str) -> bool:
    return AD_LABEL.match(title.strip()) is not None


def generate(found: list[Found], never_click: list[str], read_only: bool,
             duplicates: list[dict[str, Any]] | None = None) -> list[CaseSpec]:
    """duplicates, when given, receives the list cards not tested because one card of the same list is."""
    cases = [CaseSpec("launch", "The app opens", "launch", "app_opens", [{"do": "launch"}], {"app_opens": True}, priority=1, level=1)]
    for f in found:
        where = f.title or "a screen"
        tried = _to_try(f.controls, read_only)
        if duplicates is not None:
            first_card = {c.rid: c.name for c in reversed(tried) if c.role == "card"}
            duplicates.extend({"kind": "card", "what": f"{c.name} on {where}", "same_as": first_card[c.rid], "level": 3,
                               "why": "another card of the same list: one card per list is tested"}
                              for c in f.controls if c.role == "card" and c not in tried and c.rid in first_card)
        for c in tried:
            word = blocked_word(c.name, never_click)
            outcome = f.outcomes.get(c.name)
            steps = [{"do": "launch"}, *({"do": "tap", "target": loc} for loc in f.path), {"do": "tap", "target": c.locator}]
            # the tab already open does nothing when tapped (Compose apps don't mark it as chosen): it just must not break
            expected = {"leaves_app": True} if outcome == "left" else {} if c.role == "tab" and outcome == "nothing" else {"changes": True}
            cases.append(CaseSpec(f"tap:{f.fingerprint}:{c.name}", f"Tap “{c.name}” on “{where}”", c.role if c.role != "card" else "card",
                                  "tap_responds", steps, expected, priority=1 if not f.path and c.role == "tab" else 2,
                                  blocked_reason=f"never-click word “{word}”" if word else None, level=control_level(c, f)))
    return cases


def _bounds(c: Control) -> list[int]:
    x1, y1, x2, y2 = c.bounds
    return [x1, y1, x2 - x1, y2 - y1]


def run_case(drv: Driver, case: dict[str, Any], out_dir: Path, on_action: Callable[[dict[str, Any]], None] | None = None,
             keep_video: bool = False) -> Outcome:
    """Run one case from a fresh start. Each step is reported to on_action as it happens (before/after pictures, the
    control's box); the screen is recorded for the whole test, kept when keep_video or the test fails."""
    out_dir.mkdir(parents=True, exist_ok=True)
    report = on_action or (lambda a: None)
    t0 = time.monotonic()
    out = Outcome("PASS")
    exp = case.get("expected") or {}
    scr = before = None
    prev_shot: str | None = None
    drv.dev.start_recording()
    for n, step in enumerate(case["steps"], start=1):
        t_step = time.monotonic()
        act: dict[str, Any] = {"connector": "adb", "before_shot": prev_shot}
        if step["do"] == "launch":
            scr = drv.fresh_start()
            note = "open the app"
            act.update(kind="launch", to_screen=scr.fingerprint)
        else:
            loc = step["target"]
            act.update(kind="tap", from_screen=scr.fingerprint if scr else None,
                       element={"name": loc.get("name", ""), "role": loc.get("role", ""), "locator": loc})
            swipes = 0
            if scr is not None:
                scr, c, swipes = drv.locate(scr, loc)
            else:
                c = None
            if swipes:
                report({"connector": "adb", "kind": "scroll", "from_screen": act["from_screen"], "to_screen": scr.fingerprint,
                        "reason": f"Scrolled {swipes} time(s) to look for “{loc.get('name')}”",
                        "verdict": {"found": c is not None, "swipes": swipes}})
            if c is None:
                out.status, out.reason = "INCONCLUSIVE", f"Could not find “{loc.get('name')}” (the app may have changed since it was explored)."
                out.steps.append({"n": n, "do": "tap", "ok": False, "note": out.reason})
                report({**act, "status": "not_found", "reason": out.reason, "verdict": {"found": False}})
                break
            act["element"].update(bounds=_bounds(c), properties={"resource_id": c.rid, "role": c.role})
            if swipes:  # the picture before the tap must show the control where it now is
                shot0 = out_dir / f"step-{n}-before.png"
                drv.dev.screenshot(shot0)
                act["before_shot"] = str(shot0)
            before = scr
            scr = drv.tap(c)
            note = f"tap “{c.name}”"
            act.update(to_screen=scr.fingerprint, verdict={"screen_changed": scr.fingerprint != before.fingerprint,
                                                            "content_changed": scr.signature != before.signature,
                                                            "left_app": scr.package != drv.package})
        shot = out_dir / f"step-{n}.png"
        drv.dev.screenshot(shot)
        prev_shot = str(shot)
        out.evidence.append(("screenshot", str(shot), n))
        out.steps.append({"n": n, "do": step["do"], "ok": True, "note": note})
        report({**act, "after_shot": str(shot), "duration_ms": int((time.monotonic() - t_step) * 1000)})

    crash = drv.dev.crash_log(drv.package)
    if crash:
        log = out_dir / "crash.txt"
        log.write_text(crash, encoding="utf-8")
        out.evidence.append(("console", str(log), None))
        out.status, out.severity = "FAIL", "critical"
        out.actual, out.reason = "The app crashed: " + crash.splitlines()[0][:200], "Tapping it should never close the app."
    elif out.status == "PASS" and scr is not None:
        if scr.package != drv.package and not exp.get("leaves_app"):
            out.status, out.severity, out.actual, out.reason = "FAIL", "critical", "The app closed or went to the background.", "The app should stay open."
        elif exp.get("app_opens") and not (scr.controls or scr.texts):
            out.status, out.severity, out.actual, out.reason = "FAIL", "critical", "The app opened to an empty screen.", "The start screen should show something."
        elif exp.get("changes") and before is not None and scr.signature == before.signature:
            out.status, out.severity, out.actual, out.reason = "FAIL", "minor", "Nothing changed on screen.", "Tapping it should do something visible."
        else:
            out.actual = "As expected."
    video = out_dir / "screen.mp4"
    if drv.dev.stop_recording(video):
        if keep_video or out.status == "FAIL":
            out.evidence.append(("video", str(video), None))
        else:
            video.unlink(missing_ok=True)
    out.duration_ms = int((time.monotonic() - t0) * 1000)
    return out
