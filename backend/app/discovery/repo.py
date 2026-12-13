"""Learned steps (how to get into an app) and the app map (screens, features, links between screens)."""
from pathlib import Path
from typing import Any

from psycopg import Connection
from psycopg.types.json import Jsonb

from app.engine.onboard import Step


def learned(con: Connection, app_id: int, purpose: str) -> dict[str, Step]:
    rows = con.execute("SELECT * FROM learned_steps WHERE app_id = %s AND purpose = %s", (app_id, purpose)).fetchall()
    return {r["fingerprint"]: Step(r["fingerprint"], r["screen_title"], r["action"], r["element_name"], r["source"]) for r in rows}


def remember(con: Connection, app_id: int, purpose: str, steps: list[Step]) -> None:
    """Keep what worked. A step a person or the AI chose is never replaced by a rule's."""
    for s in steps:
        con.execute("""
            INSERT INTO learned_steps (app_id, purpose, fingerprint, screen_title, action, element_name, source)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (app_id, purpose, fingerprint) DO UPDATE SET uses = learned_steps.uses + 1, last_used_at = now(),
                action = CASE WHEN learned_steps.source = 'rule' THEN EXCLUDED.action ELSE learned_steps.action END,
                element_name = CASE WHEN learned_steps.source = 'rule' THEN EXCLUDED.element_name ELSE learned_steps.element_name END,
                source = CASE WHEN learned_steps.source = 'rule' THEN EXCLUDED.source ELSE learned_steps.source END""",
                    (app_id, purpose, s.fingerprint, s.title[:200], s.action, s.element_name[:200], s.source))


def list_steps(con: Connection, app_id: int) -> list[dict[str, Any]]:
    return con.execute("SELECT id, purpose, screen_title, action, element_name, source, uses, last_used_at FROM learned_steps "
                       "WHERE app_id = %s ORDER BY purpose, created_at", (app_id,)).fetchall()


def forget(con: Connection, app_id: int, step_id: int) -> bool:
    return con.execute("DELETE FROM learned_steps WHERE id = %s AND app_id = %s", (step_id, app_id)).rowcount == 1


def app_map(con: Connection, project_id: int, app_id: int) -> dict[str, Any] | None:
    m = con.execute("""SELECT m.id, m.version, m.created_at FROM app_models m JOIN apps a ON a.id = m.app_id
                       WHERE m.app_id = %s AND a.project_id = %s ORDER BY m.version DESC LIMIT 1""", (app_id, project_id)).fetchone()
    if not m:
        return None
    screens = con.execute("""SELECT s.id, s.fingerprint, s.template, s.title, s.feature, s.screenshot IS NOT NULL AS has_screenshot,
                                    (SELECT count(*) FROM elements e WHERE e.screen_id = s.id) AS elements
                             FROM screens s WHERE s.model_id = %s ORDER BY s.id""", (m["id"],)).fetchall()
    links = con.execute("SELECT from_fp, element, to_fp FROM transitions WHERE model_id = %s ORDER BY id", (m["id"],)).fetchall()
    reached = {ln["to_fp"] for ln in links}
    start = screens[0]["fingerprint"] if screens else None
    return {"version": m["version"], "created_at": m["created_at"], "screens": screens, "links": links,
            "unlinked": [s["fingerprint"] for s in screens if s["fingerprint"] not in reached and s["fingerprint"] != start],
            "steps": list_steps(con, app_id)}


def screenshot_path(con: Connection, project_id: int, app_id: int, screen_id: int) -> str | None:
    r = con.execute("""SELECT s.screenshot FROM screens s JOIN app_models m ON m.id = s.model_id JOIN apps a ON a.id = m.app_id
                       WHERE s.id = %s AND m.app_id = %s AND a.project_id = %s""", (screen_id, app_id, project_id)).fetchone()
    return r["screenshot"] if r else None


ACTION_FIELDS = ("phase", "connector", "kind", "case_id", "from_screen", "to_screen", "url", "level", "chosen_by", "reason",
                 "status", "duration_ms")


def _rel(path: str | None, root: Path) -> str | None:
    """Pictures are stored relative to RUNS_DIR; one outside it is never stored."""
    if not path:
        return None
    p, r = Path(path).resolve(), root.resolve()
    return p.relative_to(r).as_posix() if r in p.parents else None


def add_action(con: Connection, run_id: int, app_id: int, seq: int, a: dict[str, Any], runs_dir: Path) -> int:
    vals = [a.get(f) for f in ACTION_FIELDS]
    vals[ACTION_FIELDS.index("chosen_by")] = a.get("chosen_by") or "test"
    vals[ACTION_FIELDS.index("reason")] = (a.get("reason") or "")[:500]
    vals[ACTION_FIELDS.index("status")] = a.get("status") or "interacted"
    vals[ACTION_FIELDS.index("duration_ms")] = int(a.get("duration_ms") or 0)
    return con.execute(f"""INSERT INTO actions (run_id, app_id, seq, {", ".join(ACTION_FIELDS)}, element, verdict, understanding,
                                                before_shot, after_shot)
                           VALUES (%s, %s, %s, {", ".join(["%s"] * len(ACTION_FIELDS))}, %s, %s, %s, %s, %s) RETURNING id""",
                       (run_id, app_id, seq, *vals, Jsonb(a.get("element") or {}), Jsonb(a.get("verdict") or {}),
                        Jsonb(a["understanding"]) if a.get("understanding") else None,
                        _rel(a.get("before_shot"), runs_dir), _rel(a.get("after_shot"), runs_dir))).fetchone()["id"]


def link_result(con: Connection, run_id: int, case_id: int, result_id: int, status: str | None) -> None:
    """A test's actions belong to its result; the last one carries what the test proved (see engine.web.execute)."""
    con.execute("UPDATE actions SET result_id = %s WHERE run_id = %s AND case_id = %s AND result_id IS NULL",
                (result_id, run_id, case_id))
    if status:
        con.execute("""UPDATE actions SET status = %s WHERE id = (SELECT max(id) FROM actions WHERE result_id = %s)""",
                    (status, result_id))


def action_shot(con: Connection, project_id: int, app_id: int, action_id: int, which: str) -> str | None:
    col = "before_shot" if which == "before" else "after_shot"
    r = con.execute(f"""SELECT x.{col} AS p FROM actions x JOIN apps a ON a.id = x.app_id
                        WHERE x.id = %s AND x.app_id = %s AND a.project_id = %s""", (action_id, app_id, project_id)).fetchone()
    return r["p"] if r else None


NAVIGATION_EXPECTED = ("url_template", "leaves_app")
FEATURE_EXPECTED = ("tab_selected", "text_contains", "media", "app_opens")


def proved(expected: dict[str, Any], kind: str, status: str) -> str | None:
    """What a test's last action proved. A click that merely changed the screen is only 'interacted'."""
    if status == "FAIL":
        return "failed"
    if status == "BLOCKED":
        return "blocked"
    if status != "PASS":
        return None
    if any(k in expected for k in FEATURE_EXPECTED):
        return "functionally_verified"
    if any(k in expected for k in NAVIGATION_EXPECTED) or kind == "page":
        return "navigation_verified"
    return "interacted"


# ---- the app workspace: read-only views over what runs stored -------------------------------------------------

def latest_model(con: Connection, project_id: int, app_id: int) -> dict[str, Any] | None:
    return con.execute("""SELECT m.* FROM app_models m JOIN apps a ON a.id = m.app_id
                          WHERE m.app_id = %s AND a.project_id = %s ORDER BY m.version DESC LIMIT 1""",
                       (app_id, project_id)).fetchone()


# an element's status is what its latest action proved; with no action yet it is only found
ELEMENT_ROWS = """
    SELECT e.id, e.kind, e.name, e.locator, e.data, s.id AS screen_id, s.title AS screen_title, s.template, s.fingerprint,
           (s.facts->>'level')::int AS screen_level,
           coalesce(last.status, 'identified') AS status, last.id AS last_action_id, last.at AS last_action_at,
           (SELECT count(*) FROM actions y WHERE y.app_id = %(app)s AND y.element->>'name' = e.name
                                        AND y.from_screen IN (s.fingerprint, s.template)) AS actions
    FROM elements e JOIN screens s ON s.id = e.screen_id
    LEFT JOIN LATERAL (SELECT x.id, x.status, x.at FROM actions x
                       WHERE x.app_id = %(app)s AND x.element->>'name' = e.name AND x.from_screen IN (s.fingerprint, s.template)
                       ORDER BY x.id DESC LIMIT 1) last ON true
    WHERE s.model_id = %(model)s"""


def elements(con: Connection, app_id: int, model_id: int, screen_id: int | None = None, status: str | None = None,
             kind: str | None = None, q: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
    sql = f"SELECT * FROM ({ELEMENT_ROWS}) t WHERE true"
    args: dict[str, Any] = {"app": app_id, "model": model_id, "limit": limit}
    for col, val in (("screen_id", screen_id), ("status", status), ("kind", kind)):
        if val is not None:
            sql += f" AND {col} = %({col})s"
            args[col] = val
    if q:
        sql += " AND name ILIKE %(q)s"
        args["q"] = f"%{q}%"
    return con.execute(sql + " ORDER BY screen_id, id LIMIT %(limit)s", args).fetchall()


def overview(con: Connection, project_id: int, app_id: int) -> dict[str, Any]:
    m = latest_model(con, project_id, app_id)
    out: dict[str, Any] = {"model": None, "screens": 0, "elements": 0, "features": [], "journeys": 0,
                           "elements_by_status": {}, "cases": {}, "results": {}, "by_level": [], "actions": 0,
                           "recent_ai": [], "last_run": None}
    if m:
        out["model"] = {"version": m["version"], "created_at": m["created_at"], "stats": m["stats"]}
        out["features"] = m["features"]
        out["screens"] = con.execute("SELECT count(*) AS n FROM screens WHERE model_id = %s", (m["id"],)).fetchone()["n"]
        out["journeys"] = con.execute("SELECT count(*) AS n FROM transitions WHERE model_id = %s", (m["id"],)).fetchone()["n"]
        rows = con.execute(f"SELECT status, count(*) AS n FROM ({ELEMENT_ROWS}) t GROUP BY status", {"app": app_id, "model": m["id"]}).fetchall()
        out["elements_by_status"] = {r["status"]: r["n"] for r in rows}
        out["elements"] = sum(out["elements_by_status"].values())
    out["cases"] = {r["status"]: r["n"] for r in con.execute(
        "SELECT status, count(*) AS n FROM test_cases WHERE app_id = %s GROUP BY status", (app_id,)).fetchall()}
    # each case's latest result: what the app looks like now, not a sum over history
    out["results"] = {r["status"]: r["n"] for r in con.execute("""
        SELECT x.status, count(*) AS n FROM test_cases c
        JOIN LATERAL (SELECT status FROM results WHERE test_case_id = c.id ORDER BY id DESC LIMIT 1) x ON true
        WHERE c.app_id = %s AND c.status <> 'obsolete' GROUP BY x.status""", (app_id,)).fetchall()}
    out["by_level"] = con.execute("""
        SELECT c.level, count(*) AS cases, count(x.status) AS tested,
               count(*) FILTER (WHERE x.status = 'PASS') AS passed, count(*) FILTER (WHERE x.status = 'FAIL') AS failed
        FROM test_cases c LEFT JOIN LATERAL (SELECT status FROM results WHERE test_case_id = c.id ORDER BY id DESC LIMIT 1) x ON true
        WHERE c.app_id = %s AND c.status <> 'obsolete' GROUP BY c.level ORDER BY c.level""", (app_id,)).fetchall()
    out["actions"] = con.execute("SELECT count(*) AS n FROM actions WHERE app_id = %s", (app_id,)).fetchone()["n"]
    out["recent_ai"] = con.execute("""SELECT id, at, kind, element->>'name' AS element, reason, status FROM actions
                                      WHERE app_id = %s AND chosen_by IN ('ai', 'person') ORDER BY id DESC LIMIT 10""",
                                   (app_id,)).fetchall()
    out["last_run"] = con.execute("""SELECT r.id, r.kind, r.state, r.created_at, r.ended_at FROM runs r
                                     JOIN environments e ON e.id = r.environment_id
                                     WHERE e.app_id = %s AND r.project_id = %s ORDER BY r.id DESC LIMIT 1""",
                                  (app_id, project_id)).fetchone()
    return out


# The AI's reading is stored on each action it takes; a screen shows the latest one taken on it (actions name a screen
# by page template on the web and by fingerprint on Android, see engine.observe).
UNDERSTANDING = """COALESCE(s.understanding, (SELECT a.understanding FROM actions a JOIN app_models m ON m.app_id = a.app_id
                   WHERE m.id = s.model_id AND a.understanding IS NOT NULL AND a.from_screen IN (s.fingerprint, s.template)
                   ORDER BY a.id DESC LIMIT 1)) AS understanding"""


def screens(con: Connection, model_id: int) -> list[dict[str, Any]]:
    return con.execute(f"""SELECT s.id, s.fingerprint, s.url, s.template, s.title, s.feature, s.samples,
                                 (s.facts->>'level')::int AS level, {UNDERSTANDING}, s.screenshot IS NOT NULL AS has_screenshot,
                                 (SELECT count(*) FROM elements e WHERE e.screen_id = s.id) AS elements
                          FROM screens s WHERE s.model_id = %s ORDER BY s.id""", (model_id,)).fetchall()


def screen(con: Connection, app_id: int, model_id: int, screen_id: int) -> dict[str, Any] | None:
    s = con.execute(f"""SELECT s.id, s.fingerprint, s.url, s.template, s.title, s.feature, s.samples, s.facts, {UNDERSTANDING},
                              s.screenshot IS NOT NULL AS has_screenshot FROM screens s WHERE s.id = %s AND s.model_id = %s""",
                    (screen_id, model_id)).fetchone()
    if not s:
        return None
    s["elements"] = elements(con, app_id, model_id, screen_id=screen_id)
    s["actions"] = con.execute(f"""SELECT {ACTION_LIST} FROM actions x WHERE x.app_id = %s
                                    AND (x.from_screen IN (%s, %s) OR x.to_screen IN (%s, %s)) ORDER BY x.id DESC LIMIT 200""",
                               (app_id, s["fingerprint"], s["template"], s["fingerprint"], s["template"])).fetchall()
    s["links_out"] = con.execute("SELECT element, to_fp FROM transitions WHERE model_id = %s AND from_fp = %s",
                                 (model_id, s["fingerprint"])).fetchall()
    return s


ACTION_LIST = """x.id, x.run_id, x.seq, x.at, x.phase, x.connector, x.kind, x.case_id, x.result_id, x.from_screen, x.to_screen,
    x.url, x.element, x.level, x.chosen_by, x.reason, x.status, x.verdict, x.understanding, x.duration_ms,
    x.before_shot IS NOT NULL AS has_before, x.after_shot IS NOT NULL AS has_after"""


def actions(con: Connection, app_id: int, run_id: int | None = None, case_id: int | None = None,
            status: str | None = None, phase: str | None = None, screen: str | None = None, q: str | None = None,
            before_id: int | None = None, limit: int = 100) -> list[dict[str, Any]]:
    sql = f"SELECT {ACTION_LIST}, c.title AS case_title FROM actions x LEFT JOIN test_cases c ON c.id = x.case_id WHERE x.app_id = %(app)s"
    args: dict[str, Any] = {"app": app_id, "limit": limit}
    for col, val in (("run_id", run_id), ("case_id", case_id), ("status", status), ("phase", phase)):
        if val is not None:
            sql += f" AND x.{col} = %({col})s"
            args[col] = val
    if screen:
        sql += " AND (x.from_screen = %(screen)s OR x.to_screen = %(screen)s)"
        args["screen"] = screen
    if q:
        sql += " AND (x.element->>'name' ILIKE %(q)s OR x.reason ILIKE %(q)s)"
        args["q"] = f"%{q}%"
    if before_id:
        sql += " AND x.id < %(before)s"
        args["before"] = before_id
    return con.execute(sql + " ORDER BY x.id DESC LIMIT %(limit)s", args).fetchall()


def journeys(con: Connection, model_id: int, app_id: int) -> dict[str, Any]:
    """The navigation graph: screens as nodes (with their level), each link with how often it was really pressed."""
    nodes = con.execute("""SELECT id, fingerprint, template, title, feature, (facts->>'level')::int AS level,
                                  screenshot IS NOT NULL AS has_screenshot FROM screens WHERE model_id = %s ORDER BY id""",
                        (model_id,)).fetchall()
    edges = con.execute("""SELECT t.from_fp, t.element, t.to_fp,
                                  (SELECT max(x.id) FROM actions x WHERE x.app_id = %s AND x.element->>'name' = t.element
                                          AND x.from_screen IN (fs.fingerprint, fs.template)) AS last_action_id
                           FROM transitions t LEFT JOIN screens fs ON fs.model_id = t.model_id AND fs.fingerprint = t.from_fp
                           WHERE t.model_id = %s ORDER BY t.id""", (app_id, model_id)).fetchall()
    return {"nodes": nodes, "edges": edges, "start": nodes[0]["fingerprint"] if nodes else None}


def evidence(con: Connection, app_id: int, run_id: int | None = None, kind: str | None = None, limit: int = 300) -> list[dict[str, Any]]:
    """Every saved file of this app's test results: pictures, videos, traces, logs."""
    sql = """SELECT e.id, e.type, e.step_n, x.id AS result_id, x.run_id, x.status, c.id AS case_id, c.title, c.kind AS case_kind,
                    x.created_at FROM evidence e JOIN results x ON x.id = e.result_id JOIN test_cases c ON c.id = x.test_case_id
             WHERE c.app_id = %(app)s"""
    args: dict[str, Any] = {"app": app_id, "limit": limit}
    if run_id is not None:
        sql += " AND x.run_id = %(run)s"
        args["run"] = run_id
    if kind:
        sql += " AND e.type = %(kind)s"
        args["kind"] = kind
    return con.execute(sql + " ORDER BY e.id DESC LIMIT %(limit)s", args).fetchall()


def add_links(con: Connection, model_id: int, links: list[tuple[str, str, str]]) -> int:
    """Presses seen to open another screen become links on the map (screens named by fingerprint or page template)."""
    rows = con.execute("SELECT fingerprint, template FROM screens WHERE model_id = %s", (model_id,)).fetchall()
    fp = {r["fingerprint"]: r["fingerprint"] for r in rows} | {r["template"]: r["fingerprint"] for r in rows}
    n = 0
    for a, name, b in links:
        if a in fp and b in fp and fp[a] != fp[b]:
            n += con.execute("INSERT INTO transitions (model_id, from_fp, element, to_fp) VALUES (%s, %s, %s, %s) "
                             "ON CONFLICT DO NOTHING", (model_id, fp[a], name[:200], fp[b])).rowcount
    return n
