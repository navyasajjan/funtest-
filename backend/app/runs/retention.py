"""Old evidence files are removed after each project's retention_days; results stay, so history and trends remain."""
import shutil
from pathlib import Path

from app.core.config import get_settings
from app.core.db import transaction


def purge() -> list[int]:
    """Delete evidence of runs that ended longer ago than their project keeps it. Returns the run ids cleaned."""
    root = get_settings().runs_dir.resolve()
    with transaction() as con:
        old = con.execute("""
            SELECT r.id, r.project_id FROM runs r JOIN projects p ON p.id = r.project_id
            WHERE r.ended_at IS NOT NULL
              AND r.ended_at < now() - make_interval(days => coalesce((p.settings->>'retention_days')::int, 30))
              AND (EXISTS (SELECT 1 FROM results x JOIN evidence e ON e.result_id = x.id WHERE x.run_id = r.id)
                   OR EXISTS (SELECT 1 FROM actions a WHERE a.run_id = r.id AND (a.before_shot IS NOT NULL OR a.after_shot IS NOT NULL)))""").fetchall()
        for r in old:
            con.execute("DELETE FROM evidence WHERE result_id IN (SELECT id FROM results WHERE run_id = %s)", (r["id"],))
            con.execute("UPDATE actions SET before_shot = NULL, after_shot = NULL WHERE run_id = %s", (r["id"],))
    for r in old:
        d = (root / str(r["project_id"]) / str(r["id"])).resolve()
        if root in d.parents:  # never outside RUNS_DIR
            shutil.rmtree(d, ignore_errors=True)
    return [r["id"] for r in old]


def run_dir(project_id: int, run_id: int) -> Path:
    return get_settings().runs_dir / str(project_id) / str(run_id)
