"""Run events: stored for replay, announced with NOTIFY so every API process can push them to WebSockets.

The NOTIFY payload carries only ids (Postgres caps it at 8000 bytes); listeners read the row.
NOTIFY is sent on commit, so a listener never sees an event whose row is not yet visible.
"""
import json
from typing import Any

from psycopg import Connection
from psycopg.types.json import Jsonb

CHANNEL = "run_events"


def emit(con: Connection, run_id: int, type_: str, payload: dict[str, Any] | None = None) -> int:
    row = con.execute("INSERT INTO run_events (run_id, type, payload) VALUES (%s, %s, %s) RETURNING id",
                      (run_id, type_, Jsonb(payload or {}))).fetchone()
    con.execute("SELECT pg_notify(%s, %s)", (CHANNEL, json.dumps({"run_id": run_id, "id": row["id"]})))
    return row["id"]


def since(con: Connection, run_id: int, after_id: int = 0, limit: int = 1000) -> list[dict[str, Any]]:
    return con.execute("SELECT id, type, payload, at FROM run_events WHERE run_id = %s AND id > %s ORDER BY id LIMIT %s",
                       (run_id, after_id, limit)).fetchall()


def get(con: Connection, event_id: int) -> dict[str, Any] | None:
    return con.execute("SELECT id, run_id, type, payload, at FROM run_events WHERE id = %s", (event_id,)).fetchone()
