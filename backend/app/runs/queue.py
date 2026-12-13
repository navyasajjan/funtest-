"""The run queue, kept in the runs table (no Redis/Celery).

- claim: FOR UPDATE SKIP LOCKED, so racing workers never take the same run.
- lock: the unique index runs_one_active_per_lock lets only one run per lock_key be active; a run whose key is
  busy stays queued until the active one ends.
- heartbeat + reap_stale: a run whose worker died is marked 'error' instead of 'running' forever.
Every state change also writes a run event (the WebSocket feed) in the same transaction.
"""
from typing import Any

from psycopg import errors

from app.core.db import transaction
from app.events import repo as events

ACTIVE = ("running", "waiting_otp")

_CLAIM = """
WITH next AS (
    SELECT q.id FROM runs q
    WHERE q.state = 'queued'
      AND NOT EXISTS (SELECT 1 FROM runs a WHERE a.lock_key = q.lock_key AND a.state IN ('running', 'waiting_otp'))
    ORDER BY q.id
    FOR UPDATE SKIP LOCKED
    LIMIT 1
)
UPDATE runs r SET state = 'running', worker = %s, claimed_at = now(), heartbeat_at = now()
FROM next WHERE r.id = next.id
RETURNING r.*
"""


def _state_payload(row: dict[str, Any]) -> dict[str, Any]:
    return {"state": row["state"], "done": row["progress_done"], "total": row["progress_total"], "error": row["error"],
            "paused": bool(row.get("paused"))}


def claim(worker: str) -> dict[str, Any] | None:
    """Take the oldest runnable run, or None. Losing a race on the lock index also returns None (try again later)."""
    try:
        with transaction() as con:
            row = con.execute(_CLAIM, (worker,)).fetchone()
            if row:
                events.emit(con, row["id"], "state", _state_payload(row))
            return row
    except errors.UniqueViolation:
        return None


def heartbeat(run_id: int) -> tuple[bool, bool]:
    """Mark the run alive. Returns (abort asked, paused)."""
    with transaction() as con:
        row = con.execute("UPDATE runs SET heartbeat_at = now() WHERE id = %s AND state IN ('running', 'waiting_otp') "
                          "RETURNING abort_requested, paused", (run_id,)).fetchone()
        return (bool(row["abort_requested"]), bool(row["paused"])) if row else (False, False)


def progress(run_id: int, done: int, total: int) -> None:
    with transaction() as con:
        row = con.execute("UPDATE runs SET progress_done = %s, progress_total = %s WHERE id = %s RETURNING *",
                          (done, total, run_id)).fetchone()
        if row:
            events.emit(con, run_id, "state", _state_payload(row))


def set_waiting(run_id: int, waiting: bool) -> None:
    """running ⇄ waiting_otp (the run waits for a person to type a one-time code)."""
    frm, to = ("running", "waiting_otp") if waiting else ("waiting_otp", "running")
    with transaction() as con:
        row = con.execute("UPDATE runs SET state = %s WHERE id = %s AND state = %s RETURNING *", (to, run_id, frm)).fetchone()
        if row:
            events.emit(con, run_id, "state", _state_payload(row))


def otp_channel(run_id: int) -> str:
    return f"otp_{int(run_id)}"


def help_channel(run_id: int) -> str:
    return f"help_{int(run_id)}"


def finish(run_id: int, state: str, error: str | None = None) -> bool:
    """End an active run. False if it was not active (never started, or already ended/reaped)."""
    if state not in ("done", "aborted", "error"):
        raise ValueError(f"not an end state: {state}")
    with transaction() as con:
        row = con.execute("UPDATE runs SET state = %s, error = %s, ended_at = now() "
                          "WHERE id = %s AND state IN ('running', 'waiting_otp') RETURNING *",
                          (state, error, run_id)).fetchone()
        if row:
            events.emit(con, run_id, "state", _state_payload(row))
        return row is not None


def reap_stale(stale_after_s: float) -> list[int]:
    """Mark active runs with no heartbeat for stale_after_s as 'error'. Returns their ids."""
    with transaction() as con:
        rows = con.execute("UPDATE runs SET state = 'error', ended_at = now(), "
                           "error = 'no heartbeat for ' || %s::int || ' s: the worker stopped' "
                           "WHERE state IN ('running', 'waiting_otp') AND heartbeat_at < now() - make_interval(secs => %s) "
                           "RETURNING *", (int(stale_after_s), stale_after_s)).fetchall()
        for row in rows:
            events.emit(con, row["id"], "state", _state_payload(row))
        return [r["id"] for r in rows]
