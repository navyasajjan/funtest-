"""Runs as seen by the API. Every read takes the project id: a run is only found through its own project."""
from typing import Any

from psycopg import Connection
from psycopg.types.json import Jsonb

from app.events import repo as events


def create(con: Connection, project_id: int, kind: str, params: dict[str, Any], lock_key: str,
           environment_id: int | None = None) -> dict[str, Any]:
    row = con.execute("INSERT INTO runs (project_id, kind, params, lock_key, environment_id) VALUES (%s, %s, %s, %s, %s) RETURNING *",
                      (project_id, kind, Jsonb(params), lock_key, environment_id)).fetchone()
    events.emit(con, row["id"], "state", {"state": "queued", "done": 0, "total": 0, "error": None})
    return row


def get(con: Connection, project_id: int, run_id: int) -> dict[str, Any] | None:
    return con.execute("SELECT * FROM runs WHERE id = %s AND project_id = %s", (run_id, project_id)).fetchone()


def list_for_project(con: Connection, project_id: int, limit: int = 50) -> list[dict[str, Any]]:
    return con.execute("SELECT * FROM runs WHERE project_id = %s ORDER BY id DESC LIMIT %s", (project_id, limit)).fetchall()


def request_abort(con: Connection, project_id: int, run_id: int) -> dict[str, Any] | None:
    """A queued run ends at once; an active one is flagged and its worker stops at the next check."""
    row = con.execute("UPDATE runs SET state = 'aborted', ended_at = now() "
                      "WHERE id = %s AND project_id = %s AND state = 'queued' RETURNING *", (run_id, project_id)).fetchone()
    if row:
        events.emit(con, run_id, "state", {"state": "aborted", "done": row["progress_done"],
                                           "total": row["progress_total"], "error": None})
        return row
    con.execute("UPDATE runs SET abort_requested = true WHERE id = %s AND project_id = %s "
                "AND state IN ('running', 'waiting_otp')", (run_id, project_id))
    return get(con, project_id, run_id)


# One record per level of a level run: its state, when it started and ended, and what it found and tested.
NAVIGATION_KINDS = ("page", "link", "tab", "launch")  # the rest are functional checks (buttons, cards, search, video)


def create_levels(con: Connection, run_id: int, levels: list[tuple[int, str]]) -> None:
    with con.cursor() as cur:
        cur.executemany("INSERT INTO run_levels (run_id, level, name) VALUES (%s, %s, %s)", [(run_id, n, name) for n, name in levels])


def set_level(con: Connection, run_id: int, level: int, state: str, stats: dict[str, Any] | None = None) -> dict[str, Any]:
    return con.execute("""UPDATE run_levels SET state = %s,
                              started_at = CASE WHEN %s = 'running' THEN now() ELSE started_at END,
                              ended_at = CASE WHEN %s IN ('done', 'aborted', 'error') THEN now() ELSE ended_at END,
                              stats = stats || %s
                          WHERE run_id = %s AND level = %s RETURNING *""",
                       (state, state, state, Jsonb(stats or {}), run_id, level)).fetchone()


def end_open_levels(con: Connection, run_id: int, state: str) -> list[dict[str, Any]]:
    """A run that stopped early: its levels still queued or running end with the run's state."""
    return con.execute("""UPDATE run_levels SET state = %s, ended_at = now(),
                              started_at = coalesce(started_at, CASE WHEN state = 'running' THEN now() END)
                          WHERE run_id = %s AND state IN ('queued', 'running') RETURNING *""", (state, run_id)).fetchall()


def levels_for_run(con: Connection, project_id: int, run_id: int) -> list[dict[str, Any]]:
    """Each level's record with its results counted from the results table: all, navigation and functional."""
    rows = con.execute("""SELECT l.* FROM run_levels l JOIN runs r ON r.id = l.run_id
                          WHERE l.run_id = %s AND r.project_id = %s ORDER BY l.level""", (run_id, project_id)).fetchall()
    counts = con.execute("""SELECT x.level, x.status, c.kind = ANY(%s) AS nav, count(*) AS n
                            FROM results x JOIN test_cases c ON c.id = x.test_case_id
                            WHERE x.run_id = %s GROUP BY 1, 2, 3""", (list(NAVIGATION_KINDS), run_id)).fetchall()
    for r in rows:
        r["results"] = {"all": {}, "navigation": {}, "functional": {}}
        for c in counts:
            if c["level"] == r["level"]:
                for group in ("all", "navigation" if c["nav"] else "functional"):
                    g = r["results"][group]
                    g[c["status"]] = g.get(c["status"], 0) + c["n"]
    return rows


def set_paused(con: Connection, project_id: int, run_id: int, paused: bool) -> dict[str, Any] | None:
    row = con.execute("UPDATE runs SET paused = %s WHERE id = %s AND project_id = %s AND state IN ('running', 'waiting_otp') "
                      "RETURNING *", (paused, run_id, project_id)).fetchone()
    if row:
        events.emit(con, run_id, "state", {"state": row["state"], "done": row["progress_done"], "total": row["progress_total"],
                                           "error": None, "paused": paused})
    return row
