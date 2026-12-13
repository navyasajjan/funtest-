"""Tests run against a real Postgres: a throw-away database made fresh for each test session."""
import importlib.util
import os
from pathlib import Path

import psycopg
import pytest

ADMIN_URL = os.environ.get("TEST_ADMIN_URL", "postgresql://funtest:funtest@127.0.0.1:5433/funtest")
TEST_DB = "funtest_test"
TEST_URL = ADMIN_URL.rsplit("/", 1)[0] + f"/{TEST_DB}"

# Before any app module reads settings.
os.environ["DATABASE_URL"] = TEST_URL
os.environ["ALLOWED_ORIGINS"] = "http://localhost:5173"
from cryptography.fernet import Fernet  # noqa: E402
os.environ["SECRET_KEY"] = Fernet.generate_key().decode()  # a throw-away key, never the dev one


def _recreate_db() -> None:
    with psycopg.connect(ADMIN_URL, autocommit=True) as con:
        con.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
        con.execute(f"CREATE DATABASE {TEST_DB}")


@pytest.fixture(scope="session", autouse=True)
def database():
    from app.core import db, migrate
    _recreate_db()
    migrate.up(TEST_URL)
    yield TEST_URL
    db.close_pool()


@pytest.fixture(autouse=True)
def clean_tables(database):
    with psycopg.connect(database, autocommit=True) as con:
        con.execute("TRUNCATE projects, runs, run_events RESTART IDENTITY CASCADE")  # cascades to every project table


@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    from app.main import create_app
    monkeypatch.setattr(get_settings(), "runs_dir", tmp_path / "runs")
    monkeypatch.setattr(get_settings(), "secrets_dir", tmp_path / "secrets")
    with TestClient(create_app()) as c:
        c.headers.update({"X-FT-Client": "1", "Origin": "http://localhost:5173"})
        yield c


@pytest.fixture
def project(client):
    def make(name: str = "Shop demo", slug: str = "shop-demo") -> dict:
        r = client.post("/api/projects", json={"name": name, "slug": slug})
        assert r.status_code == 201, r.text
        return r.json()
    return make


def load_demo(name: str):
    """Import demo_targets/<name>/server.py under its own module name (every demo site file is called server.py)."""
    path = Path(__file__).resolve().parents[1] / "demo_targets" / name / "server.py"
    spec = importlib.util.spec_from_file_location(f"demo_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
