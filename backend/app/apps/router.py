from fastapi import APIRouter, HTTPException, Response, status

from app.apps import repo
from app.apps.schemas import App, AppCreate, Environment, EnvironmentApprove
from app.core.db import transaction
from app.projects.router import get_or_404 as project_or_404

router = APIRouter(prefix="/api/projects/{project_id}/apps", tags=["apps"])


@router.get("", response_model=list[App])
def list_apps(project_id: int) -> list[dict]:
    project_or_404(project_id)
    with transaction() as con:
        return repo.list_for_project(con, project_id)


@router.post("", response_model=App, status_code=status.HTTP_201_CREATED)
def create_app(project_id: int, body: AppCreate) -> dict:
    project_or_404(project_id)
    with transaction() as con:
        try:
            return repo.create(con, project_id, body)
        except repo.NameTaken:
            raise HTTPException(status.HTTP_409_CONFLICT, f"an app named '{body.name}' already exists in this project") from None


@router.get("/{app_id}", response_model=App)
def get_app(project_id: int, app_id: int) -> dict:
    with transaction() as con:
        row = repo.get(con, project_id, app_id)
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "app not found")
    return row


@router.delete("/{app_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_app(project_id: int, app_id: int) -> Response:
    with transaction() as con:
        if not repo.delete(con, project_id, app_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "app not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/environments/{env_id}/approve", response_model=Environment)
def approve_environment(project_id: int, env_id: int, body: EnvironmentApprove) -> dict:
    """Nothing runs against an environment until someone records where the site owner's written OK is."""
    with transaction() as con:
        row = repo.approve(con, project_id, env_id, body.note)
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "environment not found")
    return row
