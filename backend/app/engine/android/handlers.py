"""Android run kinds (discover / execute), called by the web handlers when the app is an APK."""
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psycopg

from app.core.config import get_settings
from app.core.db import transaction
from app.engine.android import device as devices
from app.engine.recording import recorder, save_result
from app.engine.android.engine import Driver, explore, generate, run_case
from app.engine import getting_in
from app.engine.context import RunContext
from app.engine.web.crawl import Screen
from app.engine.web.execute import Outcome
from app.projects.schemas import ProjectSettings
from app.results import repo as results
from app.testcases import repo as cases

LOCK_WAIT_S = 600


@contextmanager
def _device(ctx: RunContext):
    """The first device, held for this run only: two runs never tap the same phone at once."""
    dev = devices.connect()
    with psycopg.connect(get_settings().database_url, autocommit=True) as con:
        key = f"android-device:{dev.serial}"
        deadline = time.monotonic() + LOCK_WAIT_S
        while not con.execute("SELECT pg_try_advisory_lock(hashtext(%s))", (key,)).fetchone()[0]:
            if time.monotonic() > deadline:
                raise RuntimeError(f"The device {dev.serial} is busy with another run.")
            ctx.check_abort()
            time.sleep(2)
        try:
            yield dev
        finally:
            con.execute("SELECT pg_advisory_unlock(hashtext(%s))", (key,))


def _install(ctx: RunContext, dev, env: dict[str, Any]) -> str:
    apk = get_settings().runs_dir / env["apk_path"]
    ctx.log(f"Installing the app on {dev.serial}")
    package = dev.install(Path(apk), env["package"])
    with transaction() as con:
        con.execute("UPDATE environments SET package = %s, base_url = %s WHERE id = %s", (package, f"app://{package}", env["id"]))
    ctx.log(f"Installed {package}")
    return package


def discover(ctx: RunContext, env: dict[str, Any], s: ProjectSettings, run_dir: Path, max_level: int = 3,
             only_levels: list[int] | None = None) -> dict[str, Any]:
    read_only = not (env["mode"] == "full" and s.safety_mode == "full")
    t0 = time.monotonic()
    with _device(ctx) as dev:
        package = _install(ctx, dev, env)
        drv = Driver(dev, package, log=ctx.log)
        drv.helpers = getting_in.helpers(ctx, env, s, "start", run_dir)
        try:
            found = explore(drv, s.never_click, read_only, max_screens=min(s.max_pages, 60), max_minutes=s.max_minutes,
                            shots=run_dir / "screens", log=ctx.log, should_stop=ctx.should_stop, progress=ctx.progress,
                            record=lambda a: ctx.record(env["app_id"], {**a, "phase": "discover", "connector": "adb"}),
                            max_level=max_level)
        finally:
            getting_in.remember(env, "start", drv.helpers)
    ctx.check_abort()
    dups: list[dict[str, Any]] = []
    specs = generate(found, s.never_click, read_only, dups)
    screens = [Screen(f.fingerprint, f"app://{package}/{f.fingerprint}", f"app:{f.title or f.fingerprint}", 200,
                      {"h1": f.title, "title": f.title, "headings": [], "skeleton": f.fingerprint, "forms": [],
                       "videos": int(f.has_video), "links": [],
                       "buttons": [_control(c, f) for c in f.controls if c.role != "tab"],
                       "tabs": [_control(c, f) for c in f.controls if c.role == "tab"], "search": []},
                      screenshot=Path(f.screenshot).resolve().relative_to(get_settings().runs_dir.resolve()).as_posix() if f.screenshot else None,
                      level=f.level)
               for f in found]
    features = sorted({"navigation", "android"} | ({"video_player"} if any(f.has_video for f in found) else set()))
    stats = {"visited": len(found), "screen_types": len(found), "skipped_same_type": 0, "stopped_by": "done",
             "seconds": round(time.monotonic() - t0, 1)}
    from app.engine.web.handlers import _store  # imported here: the web handlers import this module
    links = [(f.fingerprint, name, to) for f in found for name, to in f.targets.items()]
    version, counts, diff = _store(ctx, env, s, screens, features, stats, specs, max_level, only_levels, links)
    ctx.log(f"Found {len(found)} screens; tests v{version}: {counts['new']} new, {counts['changed']} changed, "
            f"{counts['obsolete']} retired.")
    ctx.emit("discover", {"version": version, "features": features, **stats, "cases": len(specs), "diff": diff})
    return {"screens": [{"level": sc.level, "title": sc.facts["h1"], "template": sc.template, "screenshot": sc.screenshot}
                        for sc in screens], "specs": specs, "duplicates": dups}


def _control(c, f) -> dict[str, Any]:
    """A control as stored in the app model: its locator, box and what tapping it did while exploring."""
    x1, y1, x2, y2 = c.bounds
    return {"name": c.name, "locator": c.locator, "box": [x1, y1, x2 - x1, y2 - y1], "role": c.role,
            "outcome": f.outcomes.get(c.name)}


def execute(ctx: RunContext, env: dict[str, Any], todo: list[dict[str, Any]], run_dir: Path, deadline: float,
            s: ProjectSettings | None = None, done0: int = 0, total: int | None = None) -> dict[str, int]:
    counts = {"PASS": 0, "FAIL": 0, "BLOCKED": 0, "INCONCLUSIVE": 0}
    with _device(ctx) as dev:
        package = env["package"] or _install(ctx, dev, env)
        drv = Driver(dev, package, log=ctx.log)
        if s is not None:
            drv.helpers = getting_in.helpers(ctx, env, s, "start", run_dir)
        for i, case in enumerate(todo, start=1):
            ctx.check_abort()
            if case["blocked_reason"]:
                out = Outcome("BLOCKED", actual="Not run.", reason=f"Safety rule: {case['blocked_reason']}.")
            elif time.monotonic() > deadline:
                out = Outcome("BLOCKED", actual="Not run.", reason="The run's time budget was used up.")
            else:
                try:
                    out = run_case(drv, case, run_dir / f"case-{case['id']}", on_action=recorder(ctx, env, case),
                                   keep_video=s is None or s.recording == "everything")
                except devices.DeviceError:
                    raise  # the device is gone: the run stops, it does not mark every test failed
                except Exception as e:
                    out = Outcome("INCONCLUSIVE", reason=f"Engine error: {str(e).splitlines()[0][:300]}")
                if case["status"] == "quarantined" and out.status == "FAIL":
                    out.status, out.severity, out.reason = "INCONCLUSIVE", None, f"Flaky test (quarantined), failed this time: {out.reason}"
            rid = save_result(ctx, case, out)
            counts[out.status] += 1
            ctx.emit("result", {"result_id": rid, "case_id": case["id"], "key": case["key"], "title": case["title"],
                                "status": out.status, "severity": out.severity, "reason": out.reason, "level": case.get("level")})
            ctx.log(f"{out.status:<12} {case['title']}" + (f" — {out.actual}" if out.status == "FAIL" else ""))
            ctx.progress(done0 + i, total or len(todo))
    getting_in.remember(env, "start", drv.helpers)
    return counts
