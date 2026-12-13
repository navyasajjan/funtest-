"""Plain-SQL migrations: migrations/NNN_name.sql applies, migrations/NNN_name.down.sql rolls back.

Usage: python -m app.core.migrate [up|down]
"""
import sys
from pathlib import Path

import psycopg

from app.core.config import BACKEND_DIR, get_settings

MIGRATIONS = BACKEND_DIR / "migrations"


def _ups() -> list[Path]:
    return sorted(p for p in MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql") if not p.name.endswith(".down.sql"))


def _applied(con: psycopg.Connection) -> list[str]:
    con.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
    return [r[0] for r in con.execute("SELECT name FROM schema_migrations ORDER BY name")]


def up(url: str | None = None) -> list[str]:
    """Apply every migration not yet applied, each in its own transaction. Returns the names applied."""
    done: list[str] = []
    with psycopg.connect(url or get_settings().database_url, autocommit=True) as con:
        have = set(_applied(con))
        for f in _ups():
            if f.stem in have:
                continue
            with con.transaction():
                con.execute(f.read_text(encoding="utf-8"))
                con.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (f.stem,))
            done.append(f.stem)
    return done


def down(url: str | None = None) -> str | None:
    """Roll back the newest applied migration. Returns its name, or None if nothing is applied."""
    with psycopg.connect(url or get_settings().database_url, autocommit=True) as con:
        applied = _applied(con)
        if not applied:
            return None
        name = applied[-1]
        with con.transaction():
            con.execute((MIGRATIONS / f"{name}.down.sql").read_text(encoding="utf-8"))
            con.execute("DELETE FROM schema_migrations WHERE name = %s", (name,))
        return name


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "up"
    print(up() if cmd == "up" else down() if cmd == "down" else f"unknown command {cmd!r}")
