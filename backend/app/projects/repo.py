from typing import Any

from psycopg import Connection, errors
from psycopg.types.json import Jsonb

from app.projects.schemas import ProjectCreate, ProjectUpdate


class SlugTaken(Exception):
    pass


def create(con: Connection, data: ProjectCreate) -> dict[str, Any]:
    try:
        with con.transaction():
            return con.execute("INSERT INTO projects (name, slug, description, settings) VALUES (%s, %s, %s, %s) RETURNING *",
                               (data.name, data.slug, data.description, Jsonb(data.settings.model_dump()))).fetchone()
    except errors.UniqueViolation as e:
        raise SlugTaken(data.slug) from e


def list_all(con: Connection) -> list[dict[str, Any]]:
    return con.execute("SELECT * FROM projects ORDER BY name, id").fetchall()


def get(con: Connection, project_id: int) -> dict[str, Any] | None:
    return con.execute("SELECT * FROM projects WHERE id = %s", (project_id,)).fetchone()


def update(con: Connection, project_id: int, data: ProjectUpdate) -> dict[str, Any] | None:
    fields = data.model_dump(exclude_unset=True)
    if not fields:
        return get(con, project_id)
    if "settings" in fields:
        fields["settings"] = Jsonb(fields["settings"])
    sets = ", ".join(f"{k} = %s" for k in fields)  # keys come from the schema, never from the client
    return con.execute(f"UPDATE projects SET {sets}, updated_at = now() WHERE id = %s RETURNING *",
                       (*fields.values(), project_id)).fetchone()


def delete(con: Connection, project_id: int) -> bool:
    return con.execute("DELETE FROM projects WHERE id = %s", (project_id,)).rowcount == 1
