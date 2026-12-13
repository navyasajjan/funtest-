"""Saving what a test did: each step as an action the moment it happens, then the result with its evidence."""
from typing import Any

from app.core.config import get_settings
from app.core.db import transaction
from app.discovery import repo as knowledge
from app.engine.context import RunContext
from app.engine.web.execute import Outcome
from app.results import repo as results


def recorder(ctx: RunContext, env: dict[str, Any], case: dict[str, Any]):
    """Each step of a test goes to the actions table the moment it is done."""
    return lambda a: ctx.record(env["app_id"], {**a, "phase": "test", "case_id": case["id"], "level": case.get("level"),
                                                "chosen_by": "test", "reason": a.get("reason") or f"Test: {case['title']}"})


def save_result(ctx: RunContext, case: dict[str, Any], out: Outcome) -> int:
    """The result, its evidence, and its actions linked to it (the last one marked with what the test proved)."""
    with transaction() as con:
        rid = results.save(con, ctx.id, case["id"], out.status, out.severity, out.actual, out.reason,
                           out.duration_ms, out.steps, out.evidence, get_settings().runs_dir)
        knowledge.link_result(con, ctx.id, case["id"], rid, knowledge.proved(case.get("expected") or {}, case["kind"], out.status))
    return rid
