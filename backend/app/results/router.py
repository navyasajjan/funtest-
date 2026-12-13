from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse, HTMLResponse

from app.core.config import get_settings
from app.core.db import transaction
from app.projects import repo as projects
from app.results import report, repo
from app.runs import repo as runs

router = APIRouter(prefix="/api/projects/{project_id}", tags=["results"])

MEDIA = {".jpg": "image/jpeg", ".png": "image/png", ".webm": "video/webm", ".zip": "application/zip", ".json": "application/json"}


@router.get("/runs/{run_id}/results")
def list_results(project_id: int, run_id: int) -> dict[str, Any]:
    with transaction() as con:
        if not runs.get(con, project_id, run_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "run not found")
        rows = repo.list_for_run(con, project_id, run_id)
    return {"summary": repo.summary(rows), "results": rows}


@router.get("/runs/{run_id}/levels")
def list_levels(project_id: int, run_id: int) -> list[dict[str, Any]]:
    """A level run's record for each level: state, start and end, screens, controls, duplicates skipped, results."""
    with transaction() as con:
        if not runs.get(con, project_id, run_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "run not found")
        return runs.levels_for_run(con, project_id, run_id)


@router.get("/runs/{run_id}/report", response_class=HTMLResponse)
def run_report(project_id: int, run_id: int) -> HTMLResponse:
    with transaction() as con:
        run = runs.get(con, project_id, run_id)
        if not run:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "run not found")
        project = projects.get(con, project_id)
        rows = repo.list_for_run(con, project_id, run_id)
    html = report.render(project, run, rows, repo.summary(rows), f"/api/projects/{project_id}/evidence")
    return HTMLResponse(html, headers={"Content-Disposition": f'inline; filename="run-{run_id}-report.html"'})


@router.get("/evidence/{evidence_id}")
def get_evidence(project_id: int, evidence_id: int) -> FileResponse:
    """Evidence is served only through its own project, and only from inside RUNS_DIR."""
    with transaction() as con:
        rel = repo.evidence_path(con, project_id, evidence_id)
    root = get_settings().runs_dir.resolve()
    f = (root / rel).resolve() if rel else None
    if not f or root not in f.parents or not f.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "evidence not found")
    return FileResponse(f, media_type=MEDIA.get(Path(f).suffix, "application/octet-stream"))
