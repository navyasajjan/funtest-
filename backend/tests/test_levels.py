"""Level-based testing: Run Level 1 / 2 / 3 / all levels each run only their own scope, keep their own record per level,
and never retire or overwrite another level's cases or an earlier run's results. Real Postgres, worker and Chromium."""
from collections import Counter

import pytest

from app.engine import levels as lv
from app.worker import run_one

from .conftest import load_demo

shop = load_demo("site_shop")


def test_rules():
    assert lv.classify("launch") == 1 and lv.classify("link", main=True) == 1
    assert lv.classify("button", "Settings", page_level=1) == 2 and lv.classify("tab", "Reviews") == 2
    assert lv.classify("card", "Blue Lamp") == 3 and lv.classify("button", "Next slide") == 3
    assert lv.classify("media") == 4
    assert lv.is_content_page("/products/{n}") and not lv.is_content_page("/products?page={n}")
    assert not lv.is_content_page("/genre/{slug}")  # a category, not an item
    groups = Counter({"/movies": 5})
    assert lv.link_level("Home", True, True, "/", groups) == 1          # the start page's menu
    assert lv.link_level("2", True, False, "/products?page={n}", groups) == 2  # a pager deeper in
    assert lv.link_level("Inception", False, False, "/movies/inception", groups) == 3  # one of a list
    assert lv.parse([3, 1, 1]) == [1, 3]
    for bad in ([], [4], ["1"], [True], None):
        with pytest.raises(ValueError):
            lv.parse(bad)


@pytest.fixture(scope="module")
def shop_url():
    shop.set_variant("v1")
    srv, url = shop.serve()
    yield url
    srv.shutdown()


@pytest.fixture
def env(client, project, shop_url):
    pid = project()["id"]
    app = client.post(f"/api/projects/{pid}/apps", json={"name": "Shop", "environment": {"base_url": shop_url}}).json()
    e = app["environments"][0]["id"]
    client.post(f"/api/projects/{pid}/apps/environments/{e}/approve", json={"note": "our own demo site"})
    return {"pid": pid, "app": app["id"], "env": e}


def _run(client, env, levels) -> dict:
    r = client.post(f"/api/projects/{env['pid']}/runs", json={"kind": "levels", "environment_id": env["env"], "params": {"levels": levels}})
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert run_one("w1") == rid
    run = client.get(f"/api/projects/{env['pid']}/runs/{rid}").json()
    assert run["state"] == "done", run["error"]
    base = f"/api/projects/{env['pid']}/runs/{rid}"
    return {"id": rid, "levels": client.get(f"{base}/levels").json(), "results": client.get(f"{base}/results").json()["results"]}


def test_bad_level_choices_are_refused(client, env):
    for bad in ({}, {"levels": []}, {"levels": [4]}, {"levels": "1"}):
        r = client.post(f"/api/projects/{env['pid']}/runs", json={"kind": "levels", "environment_id": env["env"], "params": bad})
        assert r.status_code == 422, (bad, r.text)


def test_each_level_button_runs_only_its_level_and_all_levels_runs_them_in_order(client, env):
    # Run Level 1: the start page and its main menu only
    one = _run(client, env, [1])
    assert [lvl["level"] for lvl in one["levels"]] == [1] and one["levels"][0]["state"] == "done"
    assert one["results"] and {r["level"] for r in one["results"]} == {1}
    keys1 = {r["key"] for r in one["results"]}
    assert "nav:Products->/products" in keys1 and "page:/" in keys1
    assert not any(k.startswith(("tab:", "button:/products/{n}")) for k in keys1)  # deeper levels never ran
    assert next(r for r in one["results"] if r["key"] == "nav:Old offers->/old-offers")["status"] == "FAIL"
    assert one["levels"][0]["stats"]["screens_found"] >= 2
    assert all(s["level"] == 1 for s in one["levels"][0]["stats"]["screens"])

    # Run Level 2: menus, tabs, search; level 1 cases are left alone
    two = _run(client, env, [2])
    assert [lvl["level"] for lvl in two["levels"]] == [2]
    assert two["results"] and {r["level"] for r in two["results"]} == {2}
    by2 = {r["key"]: r for r in two["results"]}
    assert by2["tab:/:Deals"]["status"] == "FAIL"
    assert not any(k.startswith(("nav:", "button:/products/{n}")) for k in by2)
    cases = {c["key"]: c for c in client.get(f"/api/projects/{env['pid']}/apps/{env['app']}/cases").json()}
    assert all(cases[k]["status"] in ("new", "active") and cases[k]["level"] == 1 for k in keys1)  # not retired, not moved

    # Run Level 3: content, one product page for 2,000 products; the rest listed as duplicates
    three = _run(client, env, [3])
    assert [lvl["level"] for lvl in three["levels"]] == [3]
    assert three["results"] and {r["level"] for r in three["results"]} == {3}
    by3 = {r["key"]: r for r in three["results"]}
    assert by3["button:/products/{n}:Add to cart"]["status"] == "FAIL"
    assert sum(1 for k in by3 if k.startswith("button:/products/{n}:Add to cart")) == 1  # tested once, not per product
    st3 = three["levels"][0]["stats"]
    assert st3["skipped_duplicates"] > 0 and all(d["why"] for d in st3["duplicates"])

    # Run all levels: 1, 2, 3 in that order, each with its own record and its own results
    every = _run(client, env, [1, 2, 3])
    recs = every["levels"]
    assert [lvl["level"] for lvl in recs] == [1, 2, 3] and all(lvl["state"] == "done" for lvl in recs)
    assert recs[0]["ended_at"] <= recs[1]["started_at"] and recs[1]["ended_at"] <= recs[2]["started_at"]
    for rec in recs:
        mine = [r for r in every["results"] if r["level"] == rec["level"]]
        assert mine and sum(rec["results"]["all"].values()) == len(mine)
        assert rec["results"]["all"] == dict(Counter(r["status"] for r in mine))
    assert {r["key"] for r in every["results"] if r["level"] == 1} >= keys1

    # history: the earlier runs keep their own records and results
    runs = client.get(f"/api/projects/{env['pid']}/runs").json()
    assert {r["id"] for r in runs} >= {one["id"], two["id"], three["id"], every["id"]}
    again = client.get(f"/api/projects/{env['pid']}/runs/{one['id']}/results").json()["results"]
    assert {r["key"] for r in again} == keys1


def test_explore_then_test_only_the_picked_cases(client, env, project):
    # step 1: explore writes the tests and runs none of them
    r = client.post(f"/api/projects/{env['pid']}/runs", json={"kind": "discover", "environment_id": env["env"]}).json()
    assert run_one("w1") == r["id"]
    assert client.get(f"/api/projects/{env['pid']}/runs/{r['id']}/results").json()["results"] == []
    cases = client.get(f"/api/projects/{env['pid']}/apps/{env['app']}/cases").json()
    pick = [c["id"] for c in cases if c["key"] in ("tab:/:Deals", "nav:Products->/products")]
    assert len(pick) == 2

    # step 2: only the picked tests run
    run = client.post(f"/api/projects/{env['pid']}/runs",
                      json={"kind": "execute", "environment_id": env["env"], "params": {"case_ids": pick}}).json()
    assert run_one("w1") == run["id"]
    res = client.get(f"/api/projects/{env['pid']}/runs/{run['id']}/results").json()["results"]
    assert sorted(x["key"] for x in res) == ["nav:Products->/products", "tab:/:Deals"]

    # another app's test, or nonsense, is refused before anything runs
    other = project("Other", "other")["id"]
    oapp = client.post(f"/api/projects/{other}/apps", json={"name": "O", "environment": {"base_url": "http://127.0.0.1:1"}}).json()
    with __import__("psycopg").connect(__import__("app.core.config", fromlist=["x"]).get_settings().database_url) as con:
        foreign = con.execute("INSERT INTO test_cases (app_id, key, title, kind, template, steps, first_model, last_model) "
                              "VALUES (%s, 'x', 'x', 'page', 'page_loads', '[]', 1, 1) RETURNING id", (oapp["id"],)).fetchone()[0]
    for bad in ([*pick, foreign], [], ["1"]):
        r = client.post(f"/api/projects/{env['pid']}/runs", json={"kind": "execute", "environment_id": env["env"], "params": {"case_ids": bad}})
        assert r.status_code == 422, (bad, r.text)
