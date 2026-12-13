from pathlib import Path
from typing import Any

from psycopg import Connection
from psycopg.types.json import Jsonb

STATUSES = ("PASS", "FAIL", "BLOCKED", "INCONCLUSIVE")


def save(con: Connection, run_id: int, case_id: int, status: str, severity: str | None, actual: str, reason: str,
         duration_ms: int, steps: list[dict[str, Any]], evidence: list[tuple[str, str, int | None]], runs_dir: Path) -> int:
    rid = con.execute("""INSERT INTO results (run_id, test_case_id, status, severity, actual, reason, duration_ms, steps, level)
                         VALUES (%s, %s, %s, %s, %s, %s, %s, %s, (SELECT level FROM test_cases WHERE id = %s)) RETURNING id""",
                      (run_id, case_id, status, severity, actual, reason, duration_ms, Jsonb(steps), case_id)).fetchone()["id"]
    root = runs_dir.resolve()
    with con.cursor() as cur:
        cur.executemany("INSERT INTO evidence (result_id, step_n, type, path) VALUES (%s, %s, %s, %s)",
                        [(rid, n, t, Path(p).resolve().relative_to(root).as_posix()) for t, p, n in evidence])
    return rid


def list_for_run(con: Connection, project_id: int, run_id: int) -> list[dict[str, Any]]:
    rows = con.execute("""
        SELECT x.*, c.key, c.title, c.kind, c.expected, c.priority, c.source,
               CASE WHEN prev.status IS NULL THEN 'new_test'
                    WHEN x.status = 'FAIL' AND prev.status = 'PASS' THEN 'new_failure'
                    WHEN x.status = 'FAIL' AND prev.status = 'FAIL' THEN 'still_failing'
                    WHEN x.status = 'PASS' AND prev.status = 'FAIL' THEN 'fixed'
                    ELSE '' END AS change
        FROM results x JOIN test_cases c ON c.id = x.test_case_id JOIN runs r ON r.id = x.run_id
        LEFT JOIN LATERAL (SELECT p.status FROM results p WHERE p.test_case_id = x.test_case_id AND p.run_id < x.run_id
                           ORDER BY p.run_id DESC LIMIT 1) prev ON true
        WHERE x.run_id = %s AND r.project_id = %s
        ORDER BY array_position(ARRAY['FAIL','INCONCLUSIVE','BLOCKED','PASS'], x.status),
                 array_position(ARRAY['critical','major','minor'], x.severity), x.id""", (run_id, project_id)).fetchall()
    if rows:
        ev = con.execute("SELECT id, result_id, step_n, type FROM evidence WHERE result_id = ANY(%s) ORDER BY id",
                         ([r["id"] for r in rows],)).fetchall()
        for r in rows:
            r["evidence"] = [e for e in ev if e["result_id"] == r["id"]]
    return rows


def summary(rows: list[dict[str, Any]]) -> dict[str, int]:
    return {s: sum(1 for r in rows if r["status"] == s) for s in STATUSES}


def evidence_path(con: Connection, project_id: int, evidence_id: int) -> str | None:
    row = con.execute("""SELECT e.path FROM evidence e JOIN results x ON x.id = e.result_id JOIN runs r ON r.id = x.run_id
                         WHERE e.id = %s AND r.project_id = %s""", (evidence_id, project_id)).fetchone()
    return row["path"] if row else None
