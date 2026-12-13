"""App models (what Discover saw) and test cases (what to run)."""
from typing import Any

from psycopg import Connection
from psycopg.types.json import Jsonb

from app.engine.generate import CaseSpec
from app.engine.features import label as label_feature
from app.engine.web.crawl import Screen
from app.engine.web.urls import template as url_template
from app.testcases import lifecycle

RUNNABLE = ("new", "active", "changed", "quarantined")


def set_model_diff_counts(con: Connection, app_id: int, version: int, counts: dict[str, int]) -> dict[str, Any]:
    return con.execute("UPDATE app_models SET diff = diff || %s WHERE app_id = %s AND version = %s RETURNING diff",
                       (Jsonb({"cases": counts}), app_id, version)).fetchone()["diff"]


def save_model(con: Connection, app_id: int, env_id: int, run_id: int, screens: list[Screen],
               features: list[str], stats: dict[str, Any], links: list[tuple[str, str, str]] | None = None) -> int:
    """Store a new model version with its screens and elements. Returns the version number."""
    con.execute("SELECT pg_advisory_xact_lock(%s)", (app_id,))  # two environments of one app may discover at once
    version = con.execute("SELECT coalesce(max(version), 0) + 1 AS v FROM app_models WHERE app_id = %s", (app_id,)).fetchone()["v"]
    before = {r["template"] for r in con.execute(
        "SELECT s.template FROM screens s JOIN app_models m ON m.id = s.model_id WHERE m.app_id = %s AND m.version = %s",
        (app_id, version - 1)).fetchall()}
    now = {s.template for s in screens}
    diff = {"from_version": version - 1 if version > 1 else None,
            "screens_added": sorted(now - before) if version > 1 else [], "screens_gone": sorted(before - now)}
    model_id = con.execute("INSERT INTO app_models (app_id, environment_id, run_id, version, features, stats, diff) "
                           "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                           (app_id, env_id, run_id, version, Jsonb(features), Jsonb(stats), Jsonb(diff))).fetchone()["id"]
    for i, s in enumerate(screens):
        f = s.facts
        feature = label_feature(s.template, f["h1"] or f["title"], start=i == 0, has_video=bool(f["videos"]),
                                has_password=any(fm.get("password") for fm in f["forms"]), has_search=bool(f["search"]))
        sid = con.execute("INSERT INTO screens (model_id, fingerprint, url, template, title, samples, screenshot, facts, feature) "
                          "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                          (model_id, s.fingerprint, s.url, s.template, f["h1"] or f["title"], s.samples, s.screenshot,
                           Jsonb({"status": s.status, "title": f["title"], "headings": f["headings"], "skeleton": f["skeleton"],
                                  "forms": f["forms"], "videos": f["videos"], "level": s.level}), feature)).fetchone()["id"]
        extra = lambda x: {k: x[k] for k in ("box", "outcome", "role") if x.get(k) is not None}  # noqa: E731
        rows = ([("link", ln["name"], ln["locator"], {"href": ln["href"], "inNav": ln["inNav"], **extra(ln)}) for ln in f["links"]]
                + [("button", b["name"], b["locator"], {"inForm": b.get("inForm", False), **extra(b)}) for b in f["buttons"]]
                + [("tab", t["name"], t["locator"], extra(t)) for t in f["tabs"]]
                + [("search", x["name"], x["locator"], extra(x)) for x in f["search"]])
        with con.cursor() as cur:
            cur.executemany("INSERT INTO elements (screen_id, kind, name, locator, data) VALUES (%s, %s, %s, %s, %s)",
                            [(sid, k, n, Jsonb(loc), Jsonb(d)) for k, n, loc, d in rows])
    if links is None:  # a website: a link to a page whose type was explored is a link between two screens
        by_template: dict[str, str] = {}
        for s in screens:
            by_template.setdefault(s.template, s.fingerprint)
        links = [(s.fingerprint, ln["name"] or ln["href"], by_template[t]) for s in screens for ln in s.facts["links"]
                 if (t := url_template(ln["href"])) in by_template and by_template[t] != s.fingerprint]
    with con.cursor() as cur:
        cur.executemany("INSERT INTO transitions (model_id, from_fp, element, to_fp) VALUES (%s, %s, %s, %s) "
                        "ON CONFLICT DO NOTHING", [(model_id, a, (e or "")[:200], b) for a, e, b in links])
    return version


def sync_cases(con: Connection, app_id: int, version: int, specs: list[CaseSpec],
               levels: list[int] | None = None) -> dict[str, int]:
    """Bring the app's cases in line with this Discover (rules in lifecycle.py). Returns counts by outcome.
    levels: only cases of these levels are touched (a level run); cases of other levels are left exactly as they are."""
    existing = con.execute("SELECT id, key, status, source, last_model, steps, expected, level FROM test_cases WHERE app_id = %s",
                           (app_id,)).fetchall()
    retire = True
    if levels is not None:
        specs = [c for c in specs if c.level in levels]
        keys = {c.key for c in specs}  # a case may have moved level since it was stored: it is still the same case
        existing = [c for c in existing if c["level"] in levels or c["key"] in keys]
        retire = False
    plan = lifecycle.plan_sync(existing, specs, version, retire)
    with con.cursor() as cur:
        cur.executemany("""
            INSERT INTO test_cases (app_id, key, title, kind, template, steps, expected, priority, suites, blocked_reason,
                                    first_model, last_model, level)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                        [(app_id, c.key, c.title, c.kind, c.template, Jsonb(c.steps), Jsonb(c.expected), c.priority, c.suites,
                          c.blocked_reason, version, version, c.level) for c in plan.inserts])
    for case_id, cols in plan.updates:
        sets, vals = [], []
        for k, v in cols.items():
            if k == "changed_at":
                sets.append("changed_at = now()")
                continue
            sets.append(f"{k} = %s")  # column names come from lifecycle.py, never from a client
            vals.append(Jsonb(v) if k in ("steps", "expected") else v)
        con.execute(f"UPDATE test_cases SET {', '.join(sets)}, updated_at = now() WHERE id = %s", (*vals, case_id))
    return plan.counts


def update_flaky(con: Connection, run_id: int) -> list[int]:
    """After a run: quarantine cases whose recent results (since their steps last changed) keep flipping."""
    rows = con.execute("""
        SELECT c.id, array_agg(x.status ORDER BY x.id) AS statuses
        FROM test_cases c JOIN results x ON x.test_case_id = c.id
        WHERE c.id IN (SELECT test_case_id FROM results WHERE run_id = %s)
          AND c.status NOT IN ('disabled', 'quarantined', 'obsolete') AND x.created_at >= c.changed_at
        GROUP BY c.id""", (run_id,)).fetchall()
    flaky = [r["id"] for r in rows if lifecycle.is_flaky(r["statuses"])]
    if flaky:
        con.execute("UPDATE test_cases SET status = 'quarantined', updated_at = now() WHERE id = ANY(%s)", (flaky,))
    return flaky


def latest_version(con: Connection, app_id: int) -> int | None:
    row = con.execute("SELECT max(version) AS v FROM app_models WHERE app_id = %s", (app_id,)).fetchone()
    return row["v"]


def runnable_cases(con: Connection, app_id: int, suite: str = "regression", level: int | None = None,
                   ids: list[int] | None = None, kinds: list[str] | None = None) -> list[dict[str, Any]]:
    """The cases a run should run. kinds narrows any choice to those kinds (the Quick Testing presets)."""
    rows = _runnable(con, app_id, suite, level, ids, kinds)
    return [r for r in rows if not kinds or r["kind"] in kinds or (r["key"].startswith("nav:") and "nav" in kinds)]


def _runnable(con: Connection, app_id: int, suite: str, level: int | None, ids: list[int] | None,
              kinds: list[str] | None) -> list[dict[str, Any]]:
    if kinds and ids is None and level is None and suite == "regression":  # a preset: every runnable case of those kinds
        return con.execute("SELECT * FROM test_cases WHERE app_id = %s AND status = ANY(%s) ORDER BY level, priority, kind, id",
                           (app_id, list(RUNNABLE))).fetchall()
    if ids is not None:  # the tests a person picked; switched-off and retired ones stay off
        return con.execute("SELECT * FROM test_cases WHERE app_id = %s AND status = ANY(%s) AND id = ANY(%s) "
                           "ORDER BY level, priority, kind, id", (app_id, list(RUNNABLE), ids)).fetchall()
    if level is not None:  # a level run: every runnable case of that level, whatever its suites
        return con.execute("SELECT * FROM test_cases WHERE app_id = %s AND status = ANY(%s) AND level = %s "
                           "ORDER BY priority, kind, id", (app_id, list(RUNNABLE), level)).fetchall()
    if suite == "failed":  # re-test only what failed or was inconclusive last time
        return con.execute("""
            SELECT c.* FROM test_cases c
            JOIN LATERAL (SELECT status FROM results WHERE test_case_id = c.id ORDER BY id DESC LIMIT 1) r ON true
            WHERE c.app_id = %s AND c.status = ANY(%s) AND r.status IN ('FAIL', 'INCONCLUSIVE')
            ORDER BY c.priority, c.kind, c.id""", (app_id, list(RUNNABLE))).fetchall()
    return con.execute("SELECT * FROM test_cases WHERE app_id = %s AND status = ANY(%s) AND %s = ANY(suites) "
                       "ORDER BY priority, kind, id", (app_id, list(RUNNABLE), suite)).fetchall()


def list_cases(con: Connection, project_id: int, app_id: int) -> list[dict[str, Any]]:
    return con.execute("""
        SELECT c.*, r.status AS last_status, r.run_id AS last_run_id
        FROM test_cases c JOIN apps a ON a.id = c.app_id
        LEFT JOIN LATERAL (SELECT status, run_id FROM results WHERE test_case_id = c.id ORDER BY id DESC LIMIT 1) r ON true
        WHERE c.app_id = %s AND a.project_id = %s ORDER BY c.priority, c.kind, c.id""", (app_id, project_id)).fetchall()


def latest_model(con: Connection, project_id: int, app_id: int) -> dict[str, Any] | None:
    m = con.execute("""SELECT m.* FROM app_models m JOIN apps a ON a.id = m.app_id
                       WHERE m.app_id = %s AND a.project_id = %s ORDER BY m.version DESC LIMIT 1""", (app_id, project_id)).fetchone()
    if m:
        m["screens"] = con.execute("SELECT id, fingerprint, url, template, title, samples, facts FROM screens "
                                   "WHERE model_id = %s ORDER BY id", (m["id"],)).fetchall()
    return m
