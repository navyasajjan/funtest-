from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Response, status
from fastapi.responses import FileResponse, HTMLResponse
from starlette.concurrency import run_in_threadpool

from app.projects import repo as projects
from app.results import report
from app.results import repo as results

from app.apps import repo as apps
from app.core.config import get_settings
from app.core.db import transaction
from app.discovery import repo

router = APIRouter(prefix="/api/projects/{project_id}/apps/{app_id}", tags=["discovery"])


def _app_or_404(con, project_id: int, app_id: int) -> None:
    if not apps.get(con, project_id, app_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "app not found")


@router.get("/map")
def get_map(project_id: int, app_id: int) -> dict[str, Any]:
    """Screens grouped by feature, the links between them, and the learned steps for getting in."""
    with transaction() as con:
        _app_or_404(con, project_id, app_id)
        m = repo.app_map(con, project_id, app_id)
        if m is None:
            return {"version": None, "screens": [], "links": [], "unlinked": [], "steps": repo.list_steps(con, app_id)}
    return m


@router.get("/screens/{screen_id}/screenshot")
def screen_shot(project_id: int, app_id: int, screen_id: int) -> FileResponse:
    with transaction() as con:
        rel = repo.screenshot_path(con, project_id, app_id, screen_id)
    root = get_settings().runs_dir.resolve()
    f = (root / rel).resolve() if rel else None
    if not f or root not in f.parents or not f.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no screenshot")
    return FileResponse(f, media_type="image/png" if Path(f).suffix == ".png" else "image/jpeg")


@router.delete("/learned/{step_id}", status_code=status.HTTP_204_NO_CONTENT)
def forget_step(project_id: int, app_id: int, step_id: int) -> Response:
    """Forget one learned step: the next run works that screen out again."""
    with transaction() as con:
        _app_or_404(con, project_id, app_id)
        if not repo.forget(con, app_id, step_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "no such step")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _file(rel: str | None) -> FileResponse:
    """A stored file, only from inside RUNS_DIR."""
    root = get_settings().runs_dir.resolve()
    f = (root / rel).resolve() if rel else None
    if not f or root not in f.parents or not f.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such file")
    kinds = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webm": "video/webm", ".mp4": "video/mp4"}
    return FileResponse(f, media_type=kinds.get(f.suffix.lower(), "application/octet-stream"))


def _model(con, project_id: int, app_id: int) -> dict[str, Any] | None:
    _app_or_404(con, project_id, app_id)
    return repo.latest_model(con, project_id, app_id)


@router.get("/overview")
def get_overview(project_id: int, app_id: int) -> dict[str, Any]:
    """Everything the Overview shows, counted from stored rows."""
    with transaction() as con:
        _app_or_404(con, project_id, app_id)
        return repo.overview(con, project_id, app_id)


@router.get("/screens")
def list_screens(project_id: int, app_id: int) -> list[dict[str, Any]]:
    with transaction() as con:
        m = _model(con, project_id, app_id)
        return repo.screens(con, m["id"]) if m else []


@router.get("/screens/{screen_id}")
def get_screen(project_id: int, app_id: int, screen_id: int) -> dict[str, Any]:
    """One screen with its elements (and what each proved), what was understood, and the actions taken on it."""
    with transaction() as con:
        m = _model(con, project_id, app_id)
        s = repo.screen(con, app_id, m["id"], screen_id) if m else None
    if not s:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such screen in the latest map")
    return s


@router.get("/elements")
def list_elements(project_id: int, app_id: int, screen_id: int | None = None, status_: str | None = Query(None, alias="status"),
                  kind: str | None = None, q: str | None = None, limit: int = Query(500, ge=1, le=5000)) -> list[dict[str, Any]]:
    with transaction() as con:
        m = _model(con, project_id, app_id)
        return repo.elements(con, app_id, m["id"], screen_id, status_, kind, q, limit) if m else []


@router.get("/actions")
def list_actions(project_id: int, app_id: int, run_id: int | None = None, case_id: int | None = None,
                 status_: str | None = Query(None, alias="status"), phase: str | None = None, screen: str | None = None,
                 q: str | None = None, before_id: int | None = None, limit: int = Query(100, ge=1, le=1000)) -> list[dict[str, Any]]:
    """Every recorded action, newest first; page with before_id."""
    with transaction() as con:
        _app_or_404(con, project_id, app_id)
        return repo.actions(con, app_id, run_id, case_id, status_, phase, screen, q, before_id, limit)


@router.get("/actions/{action_id}")
def get_action(project_id: int, app_id: int, action_id: int) -> dict[str, Any]:
    with transaction() as con:
        _app_or_404(con, project_id, app_id)
        row = con.execute(f"SELECT {repo.ACTION_LIST}, c.title AS case_title FROM actions x LEFT JOIN test_cases c ON c.id = x.case_id "
                          "WHERE x.id = %s AND x.app_id = %s", (action_id, app_id)).fetchone()
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such action")
    return row


@router.get("/actions/{action_id}/{which}")
def action_picture(project_id: int, app_id: int, action_id: int, which: str) -> FileResponse:
    if which not in ("before", "after"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "before or after")
    with transaction() as con:
        rel = repo.action_shot(con, project_id, app_id, action_id, which)
    return _file(rel)


@router.get("/journeys")
def get_journeys(project_id: int, app_id: int) -> dict[str, Any]:
    with transaction() as con:
        m = _model(con, project_id, app_id)
        return repo.journeys(con, m["id"], app_id) if m else {"nodes": [], "edges": [], "start": None}


@router.get("/evidence")
def list_evidence(project_id: int, app_id: int, run_id: int | None = None, type: str | None = None,
                  limit: int = Query(300, ge=1, le=2000)) -> list[dict[str, Any]]:
    with transaction() as con:
        _app_or_404(con, project_id, app_id)
        return repo.evidence(con, app_id, run_id, type, limit)


FUNCTIONAL_COLUMNS = ["id", "key", "title", "kind", "level", "status", "severity", "actual", "reason", "duration_ms", "change"]
DISCOVERY_COLUMNS = ["screen_title", "template", "screen_level", "kind", "name", "status", "actions", "locator", "data"]
CONTENT = {"html": "text/html; charset=utf-8", "json": "application/json", "csv": "text/csv; charset=utf-8", "pdf": "application/pdf"}


@router.get("/reports/{name}.{fmt}")
async def get_report(project_id: int, app_id: int, name: str, fmt: str, run_id: int | None = None) -> Response:
    """discovery or functional, as html, pdf, json or csv. functional: the given run, else this app's latest tested run."""
    if name not in ("discovery", "functional") or fmt not in CONTENT:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "reports: discovery or functional, as html, pdf, json or csv")
    body = await run_in_threadpool(_report, project_id, app_id, name, fmt, run_id)
    filename = f"{name}-report-app-{app_id}{'-run-' + str(run_id) if run_id else ''}.{fmt}"
    disposition = "inline" if fmt in ("html", "pdf") else "attachment"
    return Response(body, media_type=CONTENT[fmt], headers={"Content-Disposition": f'{disposition}; filename="{filename}"'})


def _report(project_id: int, app_id: int, name: str, fmt: str, run_id: int | None) -> bytes | str:
    with transaction() as con:
        app = apps.get(con, project_id, app_id)
        if not app:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "app not found")
        project = projects.get(con, project_id)
        if name == "discovery":
            m = repo.latest_model(con, project_id, app_id)
            data = {"app": {"id": app["id"], "name": app["name"], "kind": app["kind"]},
                    "overview": repo.overview(con, project_id, app_id),
                    "screens": repo.screens(con, m["id"]) if m else [],
                    "elements": repo.elements(con, app_id, m["id"], limit=5000) if m else [],
                    "journeys": repo.journeys(con, m["id"], app_id) if m else {"nodes": [], "edges": [], "start": None}}
            rows, columns = data["elements"], DISCOVERY_COLUMNS
            html = lambda: report.render_discovery(project, app, data)  # noqa: E731
        else:
            run = (con.execute("SELECT r.* FROM runs r WHERE r.id = %s AND r.project_id = %s", (run_id, project_id)).fetchone() if run_id
                   else con.execute("""SELECT r.* FROM runs r JOIN environments e ON e.id = r.environment_id
                                       WHERE e.app_id = %s AND r.project_id = %s AND EXISTS (SELECT 1 FROM results x WHERE x.run_id = r.id)
                                       ORDER BY r.id DESC LIMIT 1""", (app_id, project_id)).fetchone())
            if not run:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "no tested run for this app yet")
            rows = results.list_for_run(con, project_id, run["id"])
            data = {"app": {"id": app["id"], "name": app["name"]}, "run": run, "summary": results.summary(rows), "results": rows}
            columns = FUNCTIONAL_COLUMNS
            html = lambda: report.render(project, run, rows, results.summary(rows), f"/api/projects/{project_id}/evidence")  # noqa: E731
    if fmt == "json":
        return report.to_json(data)
    if fmt == "csv":
        return report.to_csv(rows, columns)
    return report.to_pdf(html()) if fmt == "pdf" else html()
