"""T-MIG: every migration applies to an empty database, rolls back cleanly, and applies again."""
import psycopg

from app.core import migrate

from .conftest import ADMIN_URL

SCRATCH = "funtest_migcheck"
URL = ADMIN_URL.rsplit("/", 1)[0] + f"/{SCRATCH}"


def _tables(url: str) -> set[str]:
    with psycopg.connect(url) as con:
        return {r[0] for r in con.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}


def test_up_down_up():
    with psycopg.connect(ADMIN_URL, autocommit=True) as con:
        con.execute(f"DROP DATABASE IF EXISTS {SCRATCH} WITH (FORCE)")
        con.execute(f"CREATE DATABASE {SCRATCH}")
    try:
        applied = migrate.up(URL)
        assert applied and applied == sorted(applied)
        assert {"projects", "runs", "run_events"} <= _tables(URL)
        assert migrate.up(URL) == []  # nothing twice
        while migrate.down(URL):
            pass
        assert _tables(URL) == {"schema_migrations"}
        assert migrate.up(URL) == applied
    finally:
        with psycopg.connect(ADMIN_URL, autocommit=True) as con:
            con.execute(f"DROP DATABASE IF EXISTS {SCRATCH} WITH (FORCE)")
