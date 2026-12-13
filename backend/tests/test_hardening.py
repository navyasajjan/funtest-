"""Phase 7: re-test failures, what changed since the last run, export to a runnable pytest file, evidence retention."""
import subprocess
import sys

import psycopg

from app.core.config import get_settings
from app.runs import retention
from app.worker import run_one

from .conftest import load_demo

shop = load_demo("site_shop")


def test_retest_failures_changes_and_runnable_exports(client, project, tmp_path):
    srv, url = shop.serve()
    shop.set_variant("v1")
    try:
        pid = project()["id"]
        app = client.post(f"/api/projects/{pid}/apps", json={"name": "Shop", "environment": {"base_url": url}}).json()
        env, aid = app["environments"][0]["id"], app["id"]
        client.post(f"/api/projects/{pid}/apps/environments/{env}/approve", json={"note": "our own demo site"})

        def run(kind, **params):
            rid = client.post(f"/api/projects/{pid}/runs", json={"kind": kind, "environment_id": env, "params": params}).json()["id"]
            assert run_one("w1") == rid
            return client.get(f"/api/projects/{pid}/runs/{rid}/results").json()

        first = run("full")
        assert {r["change"] for r in first["results"]} == {"new_test"}
        failed = {r["key"] for r in first["results"] if r["status"] in ("FAIL", "INCONCLUSIVE")}
        assert len(failed) >= 5

        again = run("execute", suite="failed")                      # only what failed last time
        assert {r["key"] for r in again["results"]} == failed
        assert {r["change"] for r in again["results"] if r["status"] == "FAIL"} == {"still_failing"}

        cases = {c["key"]: c for c in client.get(f"/api/projects/{pid}/apps/{aid}/cases").json()}
        expect = {"nav:Products->/products": None, "tab:/:Deals": "JavaScript errors", "nav:Old offers->/old-offers": "answered 404"}
        for key, why in expect.items():
            should_pass = why is None
            r = client.get(f"/api/projects/{pid}/apps/{aid}/cases/{cases[key]['id']}/export")
            assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
            f = tmp_path / r.headers["content-disposition"].split('filename="')[1].rstrip('"')
            f.write_text(r.text, encoding="utf-8")
            out = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(f)],
                                 capture_output=True, text=True, timeout=120, cwd=tmp_path)
            assert (out.returncode == 0) == should_pass, (key, out.stdout[-800:])
            assert why is None or why in out.stdout, (key, out.stdout[-800:])  # failed for the right reason
    finally:
        srv.shutdown()


def test_retention_removes_old_files_but_keeps_results(client, project, database):
    pid = project()["id"]
    with psycopg.connect(database, autocommit=True) as con:
        con.execute("UPDATE projects SET settings = settings || '{\"retention_days\": 7}' WHERE id = %s", (pid,))
        app = con.execute("INSERT INTO apps (project_id, kind, name) VALUES (%s, 'web', 'A') RETURNING id", (pid,)).fetchone()[0]
        case = con.execute("""INSERT INTO test_cases (app_id, key, title, kind, template, steps, first_model, last_model)
                              VALUES (%s, 'k', 't', 'page', 'x', '[]', 1, 1) RETURNING id""", (app,)).fetchone()[0]
        made = {}
        for label, age in (("old", "10 days"), ("recent", "1 day")):
            rid = con.execute(f"""INSERT INTO runs (project_id, kind, lock_key, state, ended_at)
                                  VALUES (%s, 'execute', %s, 'done', now() - interval '{age}') RETURNING id""", (pid, label)).fetchone()[0]
            res = con.execute("INSERT INTO results (run_id, test_case_id, status) VALUES (%s, %s, 'FAIL') RETURNING id", (rid, case)).fetchone()[0]
            d = get_settings().runs_dir / str(pid) / str(rid)
            d.mkdir(parents=True, exist_ok=True)
            (d / "step-1.jpg").write_bytes(b"\xff\xd8x")
            con.execute("INSERT INTO evidence (result_id, step_n, type, path) VALUES (%s, 1, 'screenshot', %s)",
                        (res, f"{pid}/{rid}/step-1.jpg"))
            made[label] = (rid, d)
    assert retention.purge() == [made["old"][0]]
    assert not made["old"][1].exists() and made["recent"][1].exists()
    with psycopg.connect(database) as con:
        kept = con.execute("SELECT count(*) FROM results").fetchone()[0]
        evid = con.execute("SELECT count(*) FROM evidence").fetchone()[0]
    assert kept == 2 and evid == 1  # every result stays; only the old run's evidence is gone
    assert retention.purge() == []    # nothing left to do
