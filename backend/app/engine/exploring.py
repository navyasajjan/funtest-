"""Run kinds `explore` (press through the app step by step: AI or rules, within max_steps) and `replay` (follow an
earlier exploration again with no AI). Web through Playwright, Android through adb; every step is a recorded action."""
from contextlib import contextmanager
from typing import Any

from playwright.sync_api import sync_playwright

from app.core.db import transaction
from app.discovery import repo as knowledge
from app.engine import getting_in
from app.engine.context import RunContext
from app.engine.explore import explore, replay
from app.engine.observe import AndroidConnector, WebConnector
from app.engine.web.urls import same_origin


@contextmanager
def _connector(ctx: RunContext, env: dict[str, Any], s, run_dir):
    """A connector on the app's start screen, signed in and past any start screens, like a test would be."""
    from app.engine.android import handlers as android
    from app.engine.android.engine import Driver
    from app.engine.web import handlers as web
    if env["app_kind"] == "android":
        with android._device(ctx) as dev:
            package = env["package"] or android._install(ctx, dev, env)
            drv = Driver(dev, package, log=ctx.log)
            drv.helpers = getting_in.helpers(ctx, env, s, "start", run_dir)
            drv.fresh_start()
            try:
                yield (AndroidConnector(drv), "adb", lambda o: o.url == f"app://{package}",
                       lambda: (lambda c: f"The app crashed: {c}" if c else "")(drv.dev.crash_log(package)))
            finally:
                getting_in.remember(env, "start", drv.helpers)
        return
    with sync_playwright() as p:
        browser = p.chromium.launch(args=web.BROWSER_ARGS)
        try:
            state = web._session(ctx, browser, env, s)
            bctx = browser.new_context(viewport={"width": 1280, "height": 800}, storage_state=state)
            page = bctx.new_page()
            page.goto(env["base_url"], wait_until="domcontentloaded", timeout=30_000)
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e).splitlines()[0][:200]))
            yield (WebConnector(page, env["base_url"]), "playwright", lambda o: same_origin(o.url or env["base_url"], env["base_url"]),
                   lambda: f"JavaScript error: {errors.pop(0)}" if errors else "")
        finally:
            browser.close()


def _recorder(ctx: RunContext, env: dict[str, Any], phase: str, connector: str):
    return lambda a: ctx.record(env["app_id"], {"connector": connector, **a, "phase": phase})


def explore_run(ctx: RunContext) -> None:
    from app.engine.web.handlers import _environment, _run_dir
    env, s = _environment(ctx)
    max_steps = int(ctx.params.get("max_steps") or s.max_steps)
    ai = getting_in.run_ai(ctx, s) if s.ai_mode != "off" else None
    ctx.log(f"Exploring by pressing, up to {max_steps} steps, choices by " + ("the AI (one call per step)" if ai else "the level rules"))
    with _connector(ctx, env, s, _run_dir(ctx)) as (conn, connector, same_site, problem):
        res = explore(conn, max_steps=max_steps, never_click=s.never_click, record=_recorder(ctx, env, "explore", connector),
                      ai=ai, shots=_run_dir(ctx) / "explore", should_stop=ctx.should_stop, log=ctx.log,
                      same_site=same_site, problem=problem)
    ctx.check_abort()  # stopped by a person: what was done is recorded; the run ends as stopped
    with transaction() as con:
        m = knowledge.latest_model(con, ctx.run["project_id"], env["app_id"])
        added = knowledge.add_links(con, m["id"], sorted(res.links)) if m else 0
    ctx.log(f"Explored: {res.steps} steps, {res.pressed} presses, {res.rejected} rejected, {len(res.screens)} screens, "
            f"{len(res.links)} links between screens ({added} new on the map). Stopped: {res.stopped_by}.")
    ctx.emit("explore", {"steps": res.steps, "pressed": res.pressed, "rejected": res.rejected, "screens": len(res.screens),
                         "links": len(res.links), "stopped_by": res.stopped_by})


def replay_run(ctx: RunContext) -> None:
    from app.engine.web.handlers import _environment, _run_dir
    env, s = _environment(ctx)
    with transaction() as con:
        src = ctx.params.get("from_run") or con.execute(
            "SELECT max(id) AS id FROM runs WHERE environment_id = %s AND kind = 'explore' AND state = 'done'",
            (env["id"],)).fetchone()["id"]
        acts = con.execute("""SELECT seq, kind, element, to_screen, level FROM actions
                              WHERE run_id = %s AND app_id = %s AND phase = 'explore' AND status <> 'blocked'
                                    AND kind IN ('tap', 'back', 'restart') ORDER BY seq""", (src, env["app_id"])).fetchall() if src else []
    if not acts:
        raise RuntimeError("Nothing to replay: run “Explore” on this app first.")
    ctx.log(f"Replaying {len(acts)} recorded steps of run {src}, with no AI")
    with _connector(ctx, env, s, _run_dir(ctx)) as (conn, connector, _, _problem):
        counts = replay(conn, acts, record=_recorder(ctx, env, "replay", connector), shots=_run_dir(ctx) / "replay",
                        should_stop=ctx.should_stop, log=ctx.log)
    ctx.check_abort()
    ctx.log(f"Replay done: {counts['same']} same as recorded, {counts['different']} went elsewhere, {counts['not_found']} not found.")
    ctx.emit("replay", {"from_run": src, **counts})
