import re
from typing import Any

from fastapi import APIRouter, HTTPException, Response, status
from psycopg import errors
from psycopg.types.json import Jsonb

from app.apps import repo as apps
from app.core.db import transaction
from app.engine.web.urls import same_origin
from app.testcases import repo
from app.testcases.export import to_pytest
from app.testcases.schemas import CaseCreate, CaseUpdate

router = APIRouter(prefix="/api/projects/{project_id}/apps/{app_id}", tags=["test cases"])


def _app_or_404(con, project_id: int, app_id: int) -> dict[str, Any]:
    app = apps.get(con, project_id, app_id)
    if not app:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "app not found")
    return app


def _check_urls(app: dict[str, Any], steps: list[dict[str, Any]]) -> None:
    """A case may only open pages of its own app: the platform must not be usable to visit other sites."""
    homes = [e["base_url"] for e in app["environments"]]
    for s in steps:
        if s["do"] == "goto" and not any(same_origin(s["url"], h) for h in homes):
            raise HTTPException(422, f"{s['url']} is not on this app's sites ({', '.join(homes)})")


@router.get("/cases")
def list_cases(project_id: int, app_id: int) -> list[dict[str, Any]]:
    with transaction() as con:
        return repo.list_cases(con, project_id, app_id)


@router.post("/cases", status_code=status.HTTP_201_CREATED)
def create_case(project_id: int, app_id: int, body: CaseCreate) -> dict[str, Any]:
    """A case a person writes. Discover never changes or retires it."""
    data = body.model_dump(exclude_none=True)
    slug = re.sub(r"[^a-z0-9]+", "-", body.title.lower()).strip("-")[:60] or "case"
    with transaction() as con:
        app = _app_or_404(con, project_id, app_id)
        _check_urls(app, data["steps"])
        version = con.execute("SELECT coalesce(max(version), 0) AS v FROM app_models WHERE app_id = %s", (app_id,)).fetchone()["v"]
        try:
            with con.transaction():
                return con.execute("""
                    INSERT INTO test_cases (app_id, key, title, kind, template, steps, expected, source, status, priority,
                                            suites, first_model, last_model)
                    VALUES (%s, %s, %s, 'custom', 'user', %s, %s, 'user', 'active', %s, %s, %s, %s) RETURNING *""",
                                   (app_id, f"user:{slug}", body.title, Jsonb(data["steps"]), Jsonb(data["expected"]),
                                    body.priority, body.suites, version, version)).fetchone()
        except errors.UniqueViolation:
            raise HTTPException(status.HTTP_409_CONFLICT, "a case with this title already exists") from None


@router.patch("/cases/{case_id}")
def update_case(project_id: int, app_id: int, case_id: int, body: CaseUpdate) -> dict[str, Any]:
    fields = body.model_dump(exclude_unset=True, exclude_none=True)
    with transaction() as con:
        app = _app_or_404(con, project_id, app_id)
        if not con.execute("SELECT 1 FROM test_cases WHERE id = %s AND app_id = %s", (case_id, app_id)).fetchone():
            raise HTTPException(status.HTTP_404_NOT_FOUND, "test case not found")
        if not fields:
            raise HTTPException(422, "nothing to change")
        sets, vals = [], []
        if "steps" in fields:
            _check_urls(app, fields["steps"])
        if "steps" in fields or "expected" in fields:
            sets += ["source = 'user'", "changed_at = now()"]  # edited by a person: Discover leaves it alone from now on
        for k, v in fields.items():  # keys come from CaseUpdate, never free text
            sets.append(f"{k} = %s")
            vals.append(Jsonb(v) if k in ("steps", "expected") else v)
        return con.execute(f"UPDATE test_cases SET {', '.join(sets)}, updated_at = now() WHERE id = %s RETURNING *",
                           (*vals, case_id)).fetchone()


@router.get("/cases/{case_id}/export")
def export_case(project_id: int, app_id: int, case_id: int) -> Response:
    """Download a website test as a stand-alone pytest + Playwright file."""
    with transaction() as con:
        app = _app_or_404(con, project_id, app_id)
        case = con.execute("SELECT * FROM test_cases WHERE id = %s AND app_id = %s", (case_id, app_id)).fetchone()
    if not case:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "test case not found")
    if app["kind"] != "web":
        raise HTTPException(422, "only website tests can be exported as Playwright files")
    filename, source = to_pytest(case)
    return Response(source, media_type="text/x-python", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/model")
def latest_model(project_id: int, app_id: int) -> dict[str, Any]:
    """What the last Discover found: features, screen types, and what changed since the one before."""
    with transaction() as con:
        m = repo.latest_model(con, project_id, app_id)
    if not m:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no Discover has finished for this app yet")
    return m
