from fastapi import APIRouter, HTTPException, Response, status

from app.apps import repo as apps
from app.core.db import transaction
from app.core.secrets import SecretsUnavailable
from app.engine.web.urls import same_origin
from app.logins import repo
from app.logins.schemas import LoginInfo, LoginSave

router = APIRouter(prefix="/api/projects/{project_id}/apps/environments/{env_id}/login", tags=["logins"])


def _env_or_404(con, project_id: int, env_id: int) -> dict:
    env = apps.get_environment(con, project_id, env_id)
    if not env:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "environment not found")
    return env


@router.get("", response_model=LoginInfo | None)
def get_login(project_id: int, env_id: int) -> dict | None:
    with transaction() as con:
        _env_or_404(con, project_id, env_id)
        row = repo.info(con, env_id)
    return row


@router.put("", response_model=LoginInfo)
def save_login(project_id: int, env_id: int, body: LoginSave) -> dict:
    """Save (or replace) the site's login. The password and secret are encrypted and never shown again."""
    with transaction() as con:
        env = _env_or_404(con, project_id, env_id)
        if not same_origin(body.login_url, env["base_url"]):
            raise HTTPException(422, "the login page must be on the same site as the address being tested")
        try:
            repo.save(con, env_id, body)
        except SecretsUnavailable as e:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e)) from None
        return repo.info(con, env_id)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def delete_login(project_id: int, env_id: int) -> Response:
    """Forget the login and the saved session."""
    with transaction() as con:
        _env_or_404(con, project_id, env_id)
        if not repo.remove(con, env_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "no login saved")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
