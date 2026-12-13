from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import FileResponse

from app.core.config import get_settings
from app.core.db import transaction
from app.apps import repo as apps
from app.engine import levels as lv
from app.engine.web.media import CHECKS
from app.engine.registry import HANDLERS, NEEDS_ENVIRONMENT
from app.events import repo as events
from app.projects.router import get_or_404 as project_or_404
from app.runs import queue, repo
from app.runs.schemas import HelpAnswer, OtpCode, Run, RunCreate, RunEvent

router = APIRouter(prefix="/api/projects/{project_id}/runs", tags=["runs"])


def run_or_404(con, project_id: int, run_id: int) -> dict:
    row = repo.get(con, project_id, run_id)
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "run not found")
    return row


@router.post("", response_model=Run, status_code=status.HTTP_201_CREATED)
def create_run(project_id: int, body: RunCreate) -> dict:
    project_or_404(project_id)
    if body.kind not in HANDLERS:
        raise HTTPException(422,f"unknown run kind '{body.kind}'; known: {sorted(HANDLERS)}")
    if body.kind == "levels":  # which levels to run is checked here, so a bad choice never reaches a worker
        try:
            body.params = {**body.params, "levels": lv.parse(body.params.get("levels"))}
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
    with transaction() as con:
        if body.kind not in NEEDS_ENVIRONMENT:
            return repo.create(con, project_id, body.kind, body.params, lock_key=f"project:{project_id}")
        if body.environment_id is None:
            raise HTTPException(422, f"a '{body.kind}' run needs an environment_id")
        env = apps.get_environment(con, project_id, body.environment_id)
        if not env:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "environment not found in this project")
        if body.kind == "execute":
            body.params = {**body.params, **_rerun_filters(body.params)}
        if body.kind == "execute" and "case_ids" in body.params:  # "Test selected": only this app's own cases
            ids = body.params["case_ids"]
            if not isinstance(ids, list) or not 0 < len(ids) <= 5000 or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
                raise HTTPException(422, "case_ids must be a list of 1 to 5000 test ids")
            ids = sorted(set(ids))
            mine = {r["id"] for r in con.execute("SELECT id FROM test_cases WHERE app_id = %s AND id = ANY(%s)", (env["app_id"], ids))}
            if len(mine) != len(ids):
                raise HTTPException(422, "some of those tests do not belong to this app")
            body.params = {**body.params, "case_ids": ids}
        if not env["approved"]:
            raise HTTPException(status.HTTP_409_CONFLICT, "this environment is not approved yet: record the site owner's written OK first")
        # one run per environment: two runs on one site or login would log each other out (PLAN S10)
        return repo.create(con, project_id, body.kind, body.params, lock_key=f"env:{env['id']}", environment_id=env["id"])


@router.get("", response_model=list[Run])
def list_runs(project_id: int, limit: int = Query(50, ge=1, le=500)) -> list[dict]:
    project_or_404(project_id)
    with transaction() as con:
        return repo.list_for_project(con, project_id, limit)


@router.get("/{run_id}", response_model=Run)
def get_run(project_id: int, run_id: int) -> dict:
    with transaction() as con:
        return run_or_404(con, project_id, run_id)


@router.post("/{run_id}/abort", response_model=Run)
def abort_run(project_id: int, run_id: int) -> dict:
    with transaction() as con:
        run_or_404(con, project_id, run_id)
        return repo.request_abort(con, project_id, run_id)


CASE_KINDS = {"page", "link", "nav", "tab", "launch", "button", "card", "search", "media", "form"}


def _rerun_filters(params: dict[str, Any]) -> dict[str, Any]:
    """kinds, checks and failed_only for the Quick Testing presets; anything else is refused before a worker sees it."""
    out: dict[str, Any] = {}
    for key, known in (("kinds", CASE_KINDS), ("checks", set(CHECKS))):
        if key in params:
            v = params[key]
            if not isinstance(v, list) or not v or not all(isinstance(x, str) for x in v) or set(v) - known:
                raise HTTPException(422, f"{key} must be a non-empty list from {sorted(known)}")
            out[key] = sorted(set(v))
    if "failed_only" in params:
        out["failed_only"] = bool(params["failed_only"])
    return out


@router.post("/{run_id}/pause", response_model=Run)
def pause_run(project_id: int, run_id: int) -> dict:
    """The run stops before its next action and waits (its browser or app stays open) until resumed or stopped."""
    return _set_paused(project_id, run_id, True)


@router.post("/{run_id}/resume", response_model=Run)
def resume_run(project_id: int, run_id: int) -> dict:
    return _set_paused(project_id, run_id, False)


def _set_paused(project_id: int, run_id: int, paused: bool) -> dict:
    with transaction() as con:
        run_or_404(con, project_id, run_id)
        row = repo.set_paused(con, project_id, run_id, paused)
        if row is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "only a running run can be paused or resumed")
        return row


@router.post("/{run_id}/otp", status_code=status.HTTP_202_ACCEPTED)
def send_otp(project_id: int, run_id: int, body: OtpCode) -> dict:
    """Hand a one-time code to the run waiting for it. The code goes straight to the worker (NOTIFY): it is not
    written to any table, event or log, and it is useless once the login is done."""
    with transaction() as con:
        run = run_or_404(con, project_id, run_id)
        if run["state"] != "waiting_otp":
            raise HTTPException(status.HTTP_409_CONFLICT, "this run is not waiting for a code")
        con.execute("SELECT pg_notify(%s, %s)", (queue.otp_channel(run_id), body.code))
    return {"sent": True}


@router.post("/{run_id}/help", status_code=status.HTTP_202_ACCEPTED)
def send_help(project_id: int, run_id: int, body: HelpAnswer) -> dict:
    """Tell a run that is stuck what to press (it asked with a help_required event)."""
    with transaction() as con:
        run = run_or_404(con, project_id, run_id)
        if run["state"] != "waiting_otp":
            raise HTTPException(status.HTTP_409_CONFLICT, "this run is not waiting for you")
        con.execute("SELECT pg_notify(%s, %s)", (queue.help_channel(run_id), body.answer))
    return {"sent": True}


@router.get("/{run_id}/help/screen")
def help_screen(project_id: int, run_id: int) -> FileResponse:
    """The screen the run is stuck on."""
    with transaction() as con:
        run_or_404(con, project_id, run_id)
    f = get_settings().runs_dir / str(int(project_id)) / str(int(run_id)) / "help.img"
    if not f.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no screen")
    return FileResponse(f, media_type="image/png" if f.read_bytes()[:4] == b"\x89PNG" else "image/jpeg")


@router.get("/{run_id}/events", response_model=list[RunEvent])
def list_events(project_id: int, run_id: int, since: int = Query(0, ge=0)) -> list[dict]:
    """The polling fallback for the WebSocket: events after `since`."""
    with transaction() as con:
        run_or_404(con, project_id, run_id)
        return events.since(con, run_id, since)
