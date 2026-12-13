"""End to end against the demo shop with planted bugs (PLAN §9, T-DEMO-1..8).

Real Postgres, real worker, real Chromium. Every planted bug must be found with the right status, every healthy
feature must pass, and Discover must stay small on a site with 2,000 product pages.
"""
import sys
from pathlib import Path

import pytest

from app.worker import run_one

from .conftest import load_demo

shop = load_demo("site_shop")


@pytest.fixture(scope="module")
def shop_url():
    srv, url = shop.serve()
    yield url
    srv.shutdown()


@pytest.fixture
def full_run(client, project, shop_url):
    pid = project()["id"]
    app = client.post(f"/api/projects/{pid}/apps", json={"name": "Demo shop", "environment": {"base_url": shop_url}}).json()
    env = app["environments"][0]["id"]
    client.post(f"/api/projects/{pid}/apps/environments/{env}/approve", json={"note": "our own demo site"})
    run = client.post(f"/api/projects/{pid}/runs", json={"kind": "full", "environment_id": env}).json()
    assert run_one("w1") == run["id"]
    got = client.get(f"/api/projects/{pid}/runs/{run['id']}").json()
    assert got["state"] == "done", got["error"]
    res = client.get(f"/api/projects/{pid}/runs/{run['id']}/results").json()
    return {"pid": pid, "app": app["id"], "run": run["id"], "summary": res["summary"],
            "by_key": {r["key"]: r for r in res["results"]}, "results": res["results"]}


def test_demo_shop_planted_bugs_and_no_false_failures(client, full_run):
    by = full_run["by_key"]
    status = {k: r["status"] for k, r in by.items()}

    # T-DEMO-1: nav link to a 404 page
    assert status["nav:Old offers->/old-offers"] == "FAIL" and by["nav:Old offers->/old-offers"]["severity"] == "major"
    assert "404" in by["nav:Old offers->/old-offers"]["actual"]
    # T-DEMO-2: add to cart → 500
    cart = by["button:/products/{n}:Add to cart"]
    assert cart["status"] == "FAIL" and cart["severity"] == "major" and "/api/cart/add" in cart["actual"] and "500" in cart["actual"]
    # T-DEMO-2b: the server drops the connection
    stock = by["button:/products/{n}:Check stock"]
    assert stock["status"] == "FAIL" and stock["severity"] == "major" and "/api/stock" in stock["actual"], stock
    # T-DEMO-3: Deals tab throws
    assert status["tab:/:Deals"] == "FAIL" and "JavaScript error" in by["tab:/:Deals"]["actual"]
    # T-DEMO-4: search can't find a title it lists
    search = next(r for k, r in by.items() if k.startswith("search:"))
    assert search["status"] == "FAIL"
    # T-DEMO-5: never pressed
    assert status["button:/account:Delete account"] == "BLOCKED"

    planted = {"nav:Old offers->/old-offers", "button:/products/{n}:Add to cart", "button:/products/{n}:Check stock", "tab:/:Deals", search["key"]}
    false_failures = {k: (r["actual"], r["reason"]) for k, r in by.items() if r["status"] in ("FAIL", "INCONCLUSIVE") and k not in planted}
    assert false_failures == {}, false_failures  # T-DEMO-8

    # healthy features really were tested, not skipped
    for k in ("page:/", "nav:Products->/products", "tab:/:Reviews", "button:/:Show offers", "button:/account:Edit preferences",
              "link:/products->/products/{n}"):
        assert status[k] == "PASS", (k, by[k]["actual"])


def test_discover_groups_page_types_and_stays_small(client, full_run):
    m = client.get(f"/api/projects/{full_run['pid']}/apps/{full_run['app']}/model").json()
    templates = sorted(s["template"] for s in m["screens"])
    assert templates == ["/", "/account", "/old-offers", "/products", "/products/{n}", "/products?page={n}", "/search"]
    assert m["stats"]["visited"] <= 15  # T-DEMO-7: 2,100 pages exist
    assert {"catalogue", "navigation", "search", "tabs"} <= set(m["features"])


def test_failures_carry_evidence_and_the_report_renders(client, full_run):
    pid = full_run["pid"]
    cart = full_run["by_key"]["button:/products/{n}:Add to cart"]
    types = {e["type"] for e in cart["evidence"]}
    assert {"screenshot", "video", "trace", "console"} <= types
    shot = next(e for e in cart["evidence"] if e["type"] == "screenshot")
    r = client.get(f"/api/projects/{pid}/evidence/{shot['id']}")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content[:2] == b"\xff\xd8"
    passed = next(r for r in full_run["results"] if r["status"] == "PASS")
    assert "video" in {e["type"] for e in passed["evidence"]}  # recording "everything" (the default) keeps every test's video

    html = client.get(f"/api/projects/{pid}/runs/{full_run['run']}/report").text
    assert "Add to cart" in html and "FAIL" in html
    assert html.index("FAIL</b>") < html.index("PASS</b>")  # failures first


def test_evidence_is_not_served_to_another_project(client, project, full_run):
    other = project("Other", "other")["id"]
    ev = full_run["by_key"]["button:/products/{n}:Add to cart"]["evidence"][0]["id"]
    assert client.get(f"/api/projects/{other}/evidence/{ev}").status_code == 404
