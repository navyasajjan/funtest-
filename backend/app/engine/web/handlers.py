"""Web run kinds: discover (explore → app model → test cases), execute (run the cases), full (both), levels (discover
up to the highest level asked for, then test each level asked for, in order, each with its own record)."""
import time
from pathlib import Path
from typing import Any

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright
from psycopg.types.json import Jsonb

from app.apps import repo as apps
from app.engine.recording import recorder as _recorder, save_result
from app.core.config import get_settings
from app.core.db import transaction
from app.engine import getting_in
from app.engine.context import Aborted, RunContext
from app.engine.observe import WebConnector
from app.engine.onboard import get_in
from app.engine import levels as lv
from app.engine.generate import detect_features, generate
from app.engine.web.crawl import Budget, Screen, crawl
from app.engine import ai as ai_mod
from app.engine.ai import Ai, describe_map
from app.engine.android import handlers as android
from app.engine.web.crawl import blocked_word
from app.engine.web.urls import same_origin
from app.engine.totp import totp
from app.engine.web.execute import Outcome, run_case

BROWSER_ARGS = ["--autoplay-policy=no-user-gesture-required"]  # videos may start with sound, as for a person who pressed play
from app.engine.web.login import LoginError, is_logged_in, log_in
from app.logins import repo as logins
from app.core import secrets
from app.projects.schemas import ProjectSettings
from app.results import repo as results
from app.runs import repo as runs
from app.testcases import repo as cases


def _environment(ctx: RunContext) -> tuple[dict[str, Any], ProjectSettings]:
    with transaction() as con:
        env = apps.get_environment(con, ctx.run["project_id"], ctx.run["environment_id"])
    if not env:
        raise RuntimeError("the run has no environment in this project")
    if not env["approved"]:
        raise RuntimeError("the environment is not approved: record the site owner's written OK first")
    return env, ProjectSettings(**env["project_settings"])


def _run_dir(ctx: RunContext) -> Path:
    d = get_settings().runs_dir / str(ctx.run["project_id"]) / str(ctx.id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _rel(p: str | None) -> str | None:
    return Path(p).resolve().relative_to(get_settings().runs_dir.resolve()).as_posix() if p else None


def _code_source(ctx: RunContext, login: logins.Login):
    if login.otp_method == "totp":
        def gen() -> str:
            code = totp(login.otp_secret or "")
            ctx.add_secret(code)
            ctx.log("Using a code from the saved authenticator secret")
            return code
        return gen
    return lambda: ctx.wait_for_otp("Type the one-time code the site just sent you.")


def _session(ctx: RunContext, browser, env: dict[str, Any], s: ProjectSettings,
             force_login: bool = False) -> dict[str, Any] | None:
    """The saved session if it still works, else one login (never more), then past any start screens (pop-ups,
    consent, language). None when the site has no saved login and no start screen to get past."""
    with transaction() as con:
        login = logins.load(con, env["id"])
    if login is None:
        return _get_in(ctx, browser, env, s, None)
    ctx.add_secret(login.password)
    ctx.add_secret(login.otp_secret)
    if not force_login:
        state = secrets.load_session(env["id"])
        if state and is_logged_in(browser, state, login, getting_in.helpers(ctx, env, s, "login", _run_dir(ctx), False, False)):
            ctx.log("Using the saved login session")
            return _get_in(ctx, browser, env, s, state)
        ctx.log("No working login session: logging in")
    h = getting_in.helpers(ctx, env, s, "login", _run_dir(ctx))
    try:
        state = log_in(browser, login, _code_source(ctx, login), ctx.log, h)
    except LoginError as e:
        raise RuntimeError(f"Login failed: {e}") from None
    finally:
        getting_in.remember(env, "login", h)
    ctx.check_abort()
    secrets.save_session(env["id"], state)
    with transaction() as con:
        logins.session_saved(con, env["id"])
    return _get_in(ctx, browser, env, s, state)


def _get_in(ctx: RunContext, browser, env: dict[str, Any], s: ProjectSettings,
            state: dict[str, Any] | None) -> dict[str, Any] | None:
    """Open the site once and get past what stands before it; the browser state carries that to every test
    (most sites remember a closed pop-up or a chosen language). Returns the state to start tests from."""
    h = getting_in.helpers(ctx, env, s, "start", _run_dir(ctx))
    bctx = browser.new_context(viewport={"width": 1280, "height": 800}, storage_state=state)
    try:
        page = bctx.new_page()
        page.goto(env["base_url"], wait_until="domcontentloaded", timeout=30_000)
        # pop-ups may appear a few seconds late: wait for one only on the run's first look; if none came then,
        # later browser sessions in the same run don't wait again
        first = not getattr(ctx, "start_checked", False)
        ctx.start_checked = True  # type: ignore[attr-defined]
        get_in(WebConnector(page), "start", h, patience_s=6 if first else 0)
        return bctx.storage_state() if h.used else state
    except PlaywrightError as e:
        ctx.log(f"Could not open {env['base_url']} to get past start screens: {str(e).splitlines()[0][:150]}")
        return state
    finally:
        bctx.close()
        getting_in.remember(env, "start", h)


def login(ctx: RunContext) -> None:
    """Log in now (the person may need to type a code) and keep the session for later runs."""
    env, s = _environment(ctx)
    if env["app_kind"] == "android":
        raise RuntimeError("Saved logins work for websites today; for an Android app, log in once on the device itself.")
    with sync_playwright() as p:
        browser = p.chromium.launch(args=BROWSER_ARGS)
        try:
            if _session(ctx, browser, env, s, force_login=True) is None:
                raise RuntimeError("This site has no saved login yet: add the username and password first.")
        finally:
            browser.close()
    ctx.log("Login saved: tests will start signed in.")


def discover(ctx: RunContext, max_level: int = 3, only_levels: list[int] | None = None) -> dict[str, Any]:
    """Explore, store what was found, bring the test cases up to date. A level run passes max_level (pages above it
    are not opened) and only_levels (only cases of those levels are touched). Returns what was found, for the level
    records: screens (with levels), specs, duplicates."""
    env, s = _environment(ctx)
    if env["app_kind"] == "android":
        return android.discover(ctx, env, s, _run_dir(ctx), max_level, only_levels)
    mode = "full" if env["mode"] == "full" and s.safety_mode == "full" else "read_only"
    scope = f", up to level {max_level}" if max_level < 3 else ""
    ctx.log(f"Discover {env['base_url']} (≤ {s.max_pages} pages, ≤ {s.max_minutes} min, {mode}{scope})")
    found: list[Screen] = []

    def on_screen(sc: Screen) -> None:
        found.append(sc)
        ctx.emit("screen", {"template": sc.template, "title": sc.facts["h1"] or sc.facts["title"], "status": sc.status})
        ctx.record(env["app_id"], {"phase": "discover", "connector": "playwright", "kind": "open", "to_screen": sc.template,
                                   "url": sc.url, "level": sc.level, "chosen_by": "rule", "after_shot": sc.screenshot,
                                   "status": "navigation_verified" if 0 < sc.status < 400 else "failed",
                                   "reason": f"Level {sc.level}: a page linked from the pages already opened",
                                   "verdict": {"http_status": sc.status, "what": f"New kind of page: {sc.facts['h1'] or sc.facts['title']}"}})
        ctx.progress(len(found), s.max_pages)

    t0 = time.monotonic()
    with sync_playwright() as p:
        browser = p.chromium.launch(args=BROWSER_ARGS)
        try:
            session = _session(ctx, browser, env, s)
            page = browser.new_context(viewport={"width": 1280, "height": 800}, storage_state=session).new_page()
            res = crawl(page, env["base_url"], Budget(max_pages=s.max_pages, max_minutes=s.max_minutes), s.never_click,
                        _run_dir(ctx) / "screens", log=ctx.log, on_screen=on_screen, should_stop=ctx.should_stop,
                        max_level=max_level)
        finally:
            browser.close()
    if res.stopped_by == "aborted":
        raise Aborted()
    for sc in res.screens:
        sc.screenshot = _rel(sc.screenshot)
    features = detect_features(res.screens)
    dups = list(res.duplicates)
    specs = generate(res.screens, s.never_click, mode, dups)
    stats = {"visited": res.visited, "screen_types": len(res.screens), "skipped_same_type": res.skipped_same_template,
             "stopped_by": res.stopped_by, "seconds": round(time.monotonic() - t0, 1)}
    version, counts, diff = _store(ctx, env, s, res.screens, features, stats, specs, max_level, only_levels)
    if only_levels is None:
        _ai_extend(ctx, env, s, res.screens, version)
    ctx.log(f"Opened {res.visited} pages: {len(res.screens)} screen types ({res.skipped_same_template} more of the same "
            f"type skipped); stopped: {res.stopped_by}. Features: {', '.join(features)}.")
    ctx.log(f"Test cases v{version}: {counts['new']} new, {counts['changed']} changed, {counts['active']} unchanged, "
            f"{counts['obsolete']} retired, {counts['missing_once']} not seen this time.")
    if diff.get("screens_added") or diff.get("screens_gone"):
        ctx.log(f"Pages added: {', '.join(diff['screens_added']) or 'none'}; gone: {', '.join(diff['screens_gone']) or 'none'}.")
    ctx.emit("discover", {"version": version, "features": features, **stats, "cases": len(specs), "diff": diff})
    return {"screens": [{"level": sc.level, "title": sc.facts["h1"] or sc.facts["title"], "template": sc.template,
                         "screenshot": sc.screenshot} for sc in res.screens], "specs": specs, "duplicates": dups}


def _store(ctx: RunContext, env: dict[str, Any], s: ProjectSettings, screens: list[Screen], features: list[str],
           stats: dict[str, Any], specs: list, max_level: int, only_levels: list[int] | None,
           links: list[tuple[str, str, str]] | None = None) -> tuple[int, dict[str, int], dict[str, Any]]:
    """A new app model version when the whole app was explored (or there is none yet); a level run that looked at
    part of the app keeps the current version, so the map and the "screens gone" list don't shrink."""
    with transaction() as con:
        version = cases.latest_version(con, env["app_id"])
        new = version is None or max_level >= 3
        if new:
            version = cases.save_model(con, env["app_id"], env["id"], ctx.id, screens, features, stats, links)
        counts = cases.sync_cases(con, env["app_id"], version, specs, only_levels)
        diff = cases.set_model_diff_counts(con, env["app_id"], version, counts) if new else {}
    if new:
        getting_in.name_features(ctx, s, env["app_id"], version)
    return version, counts, diff


def execute(ctx: RunContext) -> None:
    env, s = _environment(ctx)
    suite = "failed" if ctx.params.get("failed_only") else str(ctx.params.get("suite") or "regression")
    picked = ctx.params.get("case_ids")  # checked by the API: ids of this app's cases
    kinds = ctx.params.get("kinds")      # checked by the API: known case kinds
    with transaction() as con:
        todo = cases.runnable_cases(con, env["app_id"], suite, ids=picked, kinds=kinds)
    if kinds:
        suite = f"{suite}, only {', '.join(kinds)}"
    if picked is not None:
        suite = "picked"
        if len(todo) < len(picked):
            ctx.log(f"{len(picked) - len(todo)} of the picked tests are switched off or retired: not run.")
    if not todo:
        ctx.log(f"No test cases in the '{suite}' suite yet: run Discover first." if suite != "picked" else "None of the picked tests can run.")
        return
    ctx.log(f"Running {len(todo)} test cases ({suite}) against {env['base_url']}")
    ctx.progress(0, len(todo))
    deadline = time.monotonic() + s.max_minutes * 60
    run_dir = _run_dir(ctx)
    _finish_execute(ctx, _test(ctx, env, s, todo, run_dir, deadline))


def _test(ctx: RunContext, env: dict[str, Any], s: ProjectSettings, todo: list[dict[str, Any]], run_dir: Path,
          deadline: float, done0: int = 0, total: int | None = None) -> dict[str, int]:
    """Run these cases and save each result. Progress counts from done0 out of total (a level run counts across levels)."""
    if env["app_kind"] == "android":
        return android.execute(ctx, env, todo, run_dir, deadline, s, done0, total)
    counts = {"PASS": 0, "FAIL": 0, "BLOCKED": 0, "INCONCLUSIVE": 0}
    with sync_playwright() as p:
        browser = p.chromium.launch(args=BROWSER_ARGS)
        try:
            session = _session(ctx, browser, env, s)
            passed: list[tuple[int, dict[str, Any], Outcome]] = []
            for i, case in enumerate(todo, start=1):
                ctx.check_abort()
                if case["blocked_reason"]:
                    out = Outcome("BLOCKED", actual="Not run.", reason=f"Safety rule: {case['blocked_reason']}.")
                elif time.monotonic() > deadline:
                    out = Outcome("BLOCKED", actual="Not run.", reason="The run's time budget was used up.")
                else:
                    try:
                        out = run_case(browser, case, env["base_url"], run_dir / f"case-{case['id']}", session,
                                       on_action=_recorder(ctx, env, case), keep_all=s.recording == "everything",
                                       checks=ctx.params.get("checks"))
                    except Exception as e:  # an engine bug ends this case, not the run
                        out = Outcome("INCONCLUSIVE", reason=f"Engine error: {str(e).splitlines()[0][:300]}")
                    if case["status"] == "quarantined" and out.status == "FAIL":  # flaky: reported, not counted as a failure
                        out.status, out.severity = "INCONCLUSIVE", None
                        out.reason = f"Flaky test (quarantined), failed this time: {out.reason}"

                rid = save_result(ctx, case, out)
                counts[out.status] += 1
                if out.status == "PASS" and case["kind"] in WEAK:
                    passed.append((rid, case, out))
                ctx.emit("result", {"result_id": rid, "case_id": case["id"], "key": case["key"], "title": case["title"],
                                    "status": out.status, "severity": out.severity, "reason": out.reason, "level": case.get("level")})
                ctx.log(f"{out.status:<12} {case['title']}" + (f" — {out.actual}" if out.status == "FAIL" else ""))
                ctx.progress(done0 + i, total or len(todo))
        finally:
            browser.close()
    _second_look(ctx, s, passed, counts)
    return counts


def _finish_execute(ctx: RunContext, counts: dict[str, int]) -> None:
    with transaction() as con:
        flaky = cases.update_flaky(con, ctx.id)
    if flaky:
        ctx.log(f"{len(flaky)} test case(s) keep flipping between PASS and FAIL: quarantined (ids {flaky}).")
    ctx.log("Done: " + ", ".join(f"{v} {k}" for k, v in counts.items()))
    ctx.emit("summary", counts)


def _ai(ctx: RunContext, s: ProjectSettings) -> Ai:
    return getting_in.run_ai(ctx, s)


def _ai_extend(ctx: RunContext, env: dict[str, Any], s: ProjectSettings, screens: list[Screen], version: int) -> None:
    """AI-proposed tests, each kept only if its trial run could follow its steps on the real site."""
    ai = _ai(ctx, s)
    if not ai.on:
        return
    with transaction() as con:
        existing = [r["title"] for r in con.execute("SELECT title FROM test_cases WHERE app_id = %s", (env["app_id"],)).fetchall()]
    proposals = ai.propose_cases(describe_map(screens), existing)
    if not proposals:
        return
    kept, run_dir = 0, _run_dir(ctx) / "ai-trials"
    with sync_playwright() as p:
        browser = p.chromium.launch(args=BROWSER_ARGS)
        try:
            session = _session(ctx, browser, env, s)
            for i, pc in enumerate(proposals):
                ctx.check_abort()
                steps = [st.model_dump(exclude_none=True) for st in pc.steps]
                expected = pc.expected.model_dump(exclude_none=True)
                off_site = any(st["do"] == "goto" and not same_origin(st["url"], env["base_url"]) for st in steps)
                unsafe = any(blocked_word((st.get("target") or {}).get("name") or "", s.never_click) for st in steps)
                if steps[0]["do"] != "goto" or off_site or unsafe:
                    ctx.log(f"AI idea dropped ({'leaves the site' if off_site else 'presses a never-click control' if unsafe else 'no start page'}): {pc.title}")
                    continue
                trial = run_case(browser, {"steps": steps, "expected": expected, "kind": "ai", "priority": 2},
                                 env["base_url"], run_dir / str(i), session)
                if trial.status == "INCONCLUSIVE":
                    ctx.log(f"AI idea dropped (its steps don't match the site): {pc.title}")
                    continue
                slug = "".join(ch if ch.isalnum() else "-" for ch in pc.title.lower()).strip("-")[:60]
                with transaction() as con:
                    row = con.execute("""INSERT INTO test_cases (app_id, key, title, kind, template, steps, expected, source,
                                         status, priority, suites, first_model, last_model)
                                         VALUES (%s, %s, %s, 'ai', 'ai_journey', %s, %s, 'ai', 'new', 2, '{regression}', %s, %s)
                                         ON CONFLICT (app_id, key) DO NOTHING RETURNING id""",
                                      (env["app_id"], f"ai:{slug}", pc.title, Jsonb(steps), Jsonb(expected), version, version)).fetchone()
                kept += 1 if row else 0
        finally:
            browser.close()
    ctx.log(f"AI added {kept} of {len(proposals)} proposed tests (AI cost so far ${ai.budget.spent:.3f}).")


WEAK = ("button", "tab", "custom", "ai")  # passes resting on "something changed": worth a second look


def _second_look(ctx: RunContext, s: ProjectSettings, passed: list[tuple[int, dict[str, Any], Outcome]], counts: dict[str, int]) -> None:
    if s.ai_mode != "screens" or not passed:
        return
    ai = _ai(ctx, s)
    for rid, case, out in passed:
        shots = [p for t, p, _ in out.evidence if t == "screenshot"]
        if not ai.on or not shots:
            break
        verdict = ai.second_look(case["title"], case.get("expected") or {}, Path(shots[-1]).read_bytes())
        if verdict and verdict.worked == "no":
            with transaction() as con:
                con.execute("UPDATE results SET status = 'INCONCLUSIVE', reason = %s WHERE id = %s AND status = 'PASS'",
                            (f"The automatic check passed, but an AI look at the screen doubts it: {verdict.reason}", rid))
            counts["PASS"] -= 1
            counts["INCONCLUSIVE"] += 1
            ctx.log(f"AI second look doubts a pass: {case['title']}")


def full(ctx: RunContext) -> None:
    discover(ctx)
    execute(ctx)


def levels(ctx: RunContext) -> None:
    """Run Level 1 / 2 / 3, or several in order. Discovery goes only as deep as the highest level asked for; then each
    level asked for is tested on its own, in order, and keeps its own record (run_levels) and its own results."""
    env, s = _environment(ctx)
    picked = lv.parse(ctx.params.get("levels"))
    with transaction() as con:
        runs.create_levels(con, ctx.id, [(n, lv.LEVELS[n]) for n in picked])
    ctx.emit("levels", {"levels": [{"level": n, "name": lv.LEVELS[n], "state": "queued"} for n in picked]})
    names = ", ".join(f"{n} ({lv.LEVELS[n]})" for n in picked)
    ctx.log(f"Levels {names}: exploring up to level {max(picked)}, then testing each level in order")

    def mark(n: int, state: str, stats: dict[str, Any] | None = None) -> None:
        with transaction() as con:
            row = runs.set_level(con, ctx.id, n, state, stats)
        ctx.emit("level", {"level": n, "name": row["name"], "state": state, "stats": row["stats"]})

    try:
        found = discover(ctx, max(picked), picked)
        run_dir = _run_dir(ctx)
        with transaction() as con:
            todo = {n: cases.runnable_cases(con, env["app_id"], level=n) for n in picked}
            stored = {n: con.execute("SELECT count(*) AS n FROM test_cases WHERE app_id = %s AND level = %s",
                                     (env["app_id"], n)).fetchone()["n"] for n in picked}
        total = sum(len(t) for t in todo.values())
        deadline = time.monotonic() + s.max_minutes * 60
        done = 0
        for n in picked:
            ctx.check_abort()
            dups = [d for d in found["duplicates"] if d["level"] == n]
            screens = [sc for sc in found["screens"] if sc["level"] == n]
            elements: dict[str, int] = {}
            for sp in found["specs"]:
                if sp.level == n:
                    elements[sp.kind] = elements.get(sp.kind, 0) + 1
            mark(n, "running", {"screens": screens[:100], "screens_found": len(screens), "elements": elements,
                                "tests": len(todo[n]), "not_runnable": stored[n] - len(todo[n]),
                                "duplicates": dups[:200], "skipped_duplicates": len(dups)})
            ctx.log(f"Level {n}: {lv.LEVELS[n]} · {len(screens)} screens, {sum(elements.values())} controls, "
                    f"{len(todo[n])} tests, {len(dups)} duplicates skipped")
            counts = _test(ctx, env, s, todo[n], run_dir, deadline, done, total) if todo[n] else {}
            done += len(todo[n])
            mark(n, "done", {"counts": counts, "untested": 0})
            ctx.log(f"Level {n} done: " + (", ".join(f"{v} {k}" for k, v in counts.items()) or "nothing to test"))
    except BaseException as e:  # stopped or broken: levels not finished say so, with what was left untested
        state = "aborted" if isinstance(e, Aborted) else "error"
        with transaction() as con:
            for row in runs.end_open_levels(con, ctx.id, state):
                tested = con.execute("SELECT count(*) AS n FROM results WHERE run_id = %s AND level = %s",
                                     (ctx.id, row["level"])).fetchone()["n"]
                ended = runs.set_level(con, ctx.id, row["level"], state,
                                       {"untested": max(row["stats"].get("tests", 0) - tested, 0)})
                ctx.emit("level", {"level": row["level"], "name": row["name"], "state": state, "stats": ended["stats"]})
        raise
    with transaction() as con:
        flaky = cases.update_flaky(con, ctx.id)
    if flaky:
        ctx.log(f"{len(flaky)} test case(s) keep flipping between PASS and FAIL: quarantined (ids {flaky}).")
