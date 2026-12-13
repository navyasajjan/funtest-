"""Builds the onboarding helpers for a run (learned steps, the AI, a person) and stores what worked afterwards."""
from pathlib import Path
from typing import Any

from app.core.db import transaction
from app.discovery import repo as discovery
from app.engine import ai as ai_mod
from app.engine.context import RunContext
from app.engine.observe import Observation
from app.engine.onboard import Helpers
from app.projects.schemas import ProjectSettings


def run_ai(ctx: RunContext, s: ProjectSettings) -> ai_mod.Ai:
    """One AI per run, so the run's budget covers every call it makes."""
    if getattr(ctx, "ai", None) is None:
        ctx.ai = ai_mod.Ai(s.ai_mode, s.ai_budget_usd, ctx.scrub, ctx.log, lambda: ai_mod.default_client())  # type: ignore[attr-defined]
    return ctx.ai  # type: ignore[attr-defined]


def helpers(ctx: RunContext, env: dict[str, Any], s: ProjectSettings, purpose: str, run_dir: Path,
            use_ai: bool = True, ask_person: bool = True) -> Helpers:
    with transaction() as con:
        learned = discovery.learned(con, env["app_id"], purpose)

    def ask(obs: Observation, prompt: str) -> str | None:
        choices = [{"id": e.id, "name": e.name} for e in obs.elements if e.enabled and e.name and e.role != "input"]
        ctx.log("Stuck: asking you what to press (see the box above)")
        answer = ctx.wait_for_help(prompt, obs.screenshot, choices, run_dir / "help.img")
        if answer is None:
            ctx.log("No answer came, so this step was skipped.")
        return answer

    return Helpers(learned=learned, ai=run_ai(ctx, s) if use_ai else None, ask=ask if ask_person else None,
                   never_click=s.never_click, log=ctx.log)


def remember(env: dict[str, Any], purpose: str, h: Helpers) -> None:
    if h.used:
        with transaction() as con:
            discovery.remember(con, env["app_id"], purpose, h.used)


def name_features(ctx: RunContext, s: ProjectSettings, app_id: int, version: int) -> None:
    """With AI on, one call names the features of all screens of this model (better names than the rules give)."""
    ai = run_ai(ctx, s)
    if not ai.on:
        return
    with transaction() as con:
        rows = con.execute("""SELECT s.id, s.fingerprint, s.template, s.title, s.feature,
                                     (SELECT string_agg(e.name, ', ') FROM (SELECT name FROM elements WHERE screen_id = s.id
                                      AND name <> '' LIMIT 12) e) AS names
                              FROM screens s JOIN app_models m ON m.id = s.model_id WHERE m.app_id = %s AND m.version = %s""",
                           (app_id, version)).fetchall()
    if not rows:
        return
    lines = [f"{r['fingerprint']}: {r['template']} | {r['title']} | elements: {r['names'] or '-'} | rules said: {r['feature']}"
             for r in rows[:150]]
    names = ai.label_screens("Screens (key: address | title | elements | a first guess):\n" + "\n".join(lines))
    if not names:
        return
    with transaction() as con:
        for r in rows:
            if r["fingerprint"] in names:
                con.execute("UPDATE screens SET feature = %s WHERE id = %s", (names[r["fingerprint"]][:40], r["id"]))
    ctx.log(f"AI named the features of {len(names)} screens.")
