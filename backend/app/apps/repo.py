"""Apps and environments. Every read goes through the project id."""
from typing import Any

from psycopg import Connection, errors

from app.apps.schemas import AppCreate, EnvironmentCreate


class NameTaken(Exception):
    pass


def create(con: Connection, project_id: int, data: AppCreate) -> dict[str, Any]:
    try:
        with con.transaction():
            app = con.execute("INSERT INTO apps (project_id, kind, name, description) VALUES (%s, %s, %s, %s) RETURNING *",
                              (project_id, data.kind, data.name, data.description)).fetchone()
            add_environment(con, app["id"], data.environment)
    except errors.UniqueViolation as e:
        raise NameTaken(data.name) from e
    return get(con, project_id, app["id"])


def add_environment(con: Connection, app_id: int, data: EnvironmentCreate) -> dict[str, Any]:
    return con.execute("INSERT INTO environments (app_id, name, base_url, mode) VALUES (%s, %s, %s, %s) RETURNING *",
                       (app_id, data.name, data.base_url, data.mode)).fetchone()


def _with_envs(con: Connection, apps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not apps:
        return []
    envs = con.execute("SELECT * FROM environments WHERE app_id = ANY(%s) ORDER BY id", ([a["id"] for a in apps],)).fetchall()
    for a in apps:
        a["environments"] = [e for e in envs if e["app_id"] == a["id"]]
    return apps


def list_for_project(con: Connection, project_id: int) -> list[dict[str, Any]]:
    return _with_envs(con, con.execute("SELECT * FROM apps WHERE project_id = %s ORDER BY name", (project_id,)).fetchall())


def get(con: Connection, project_id: int, app_id: int) -> dict[str, Any] | None:
    row = con.execute("SELECT * FROM apps WHERE id = %s AND project_id = %s", (app_id, project_id)).fetchone()
    return _with_envs(con, [row])[0] if row else None


def delete(con: Connection, project_id: int, app_id: int) -> bool:
    return con.execute("DELETE FROM apps WHERE id = %s AND project_id = %s", (app_id, project_id)).rowcount == 1


def get_environment(con: Connection, project_id: int, env_id: int) -> dict[str, Any] | None:
    """The environment with its app and project settings, only if it belongs to this project."""
    return con.execute("""
        SELECT e.*, a.name AS app_name, a.kind AS app_kind, a.project_id, p.settings AS project_settings
        FROM environments e JOIN apps a ON a.id = e.app_id JOIN projects p ON p.id = a.project_id
        WHERE e.id = %s AND a.project_id = %s""", (env_id, project_id)).fetchone()


def approve(con: Connection, project_id: int, env_id: int, note: str) -> dict[str, Any] | None:
    return con.execute("""
        UPDATE environments e SET approved = true, approved_note = %s
        FROM apps a WHERE a.id = e.app_id AND e.id = %s AND a.project_id = %s RETURNING e.*""",
                       (note, env_id, project_id)).fetchone()
