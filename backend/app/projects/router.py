from fastapi import APIRouter, HTTPException, Response, status

from app.core.db import transaction
from app.projects import repo
from app.projects.schemas import Project, ProjectCreate, ProjectUpdate

router = APIRouter(prefix="/api/projects", tags=["projects"])


def get_or_404(project_id: int) -> dict:
    with transaction() as con:
        row = repo.get(con, project_id)
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "project not found")
    return row


@router.get("", response_model=list[Project])
def list_projects() -> list[dict]:
    with transaction() as con:
        return repo.list_all(con)


@router.post("", response_model=Project, status_code=status.HTTP_201_CREATED)
def create_project(body: ProjectCreate) -> dict:
    with transaction() as con:
        try:
            return repo.create(con, body)
        except repo.SlugTaken:
            raise HTTPException(status.HTTP_409_CONFLICT, f"slug '{body.slug}' is already used") from None


@router.get("/{project_id}", response_model=Project)
def get_project(project_id: int) -> dict:
    return get_or_404(project_id)


@router.patch("/{project_id}", response_model=Project)
def update_project(project_id: int, body: ProjectUpdate) -> dict:
    with transaction() as con:
        row = repo.update(con, project_id, body)
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "project not found")
    return row


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: int) -> Response:
    with transaction() as con:
        if not repo.delete(con, project_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "project not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
