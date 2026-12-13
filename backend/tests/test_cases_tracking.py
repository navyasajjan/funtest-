"""Test cases follow the site across a release (T-GEN-2/3/7), end to end with Chromium and the demo shop."""
import sys
from pathlib import Path

import pytest

from app.worker import run_one

from .conftest import load_demo

shop = load_demo("site_shop")


@pytest.fixture
def site():
    srv, url = shop.serve()
    shop.set_variant("v1")
    yield url
    shop.set_variant("v1")
    srv.shutdown()


def test_cases_track_a_release(client, project, site):
    pid = project()["id"]
    app = client.post(f"/api/projects/{pid}/apps", json={"name": "Shop", "environment": {"base_url": site}}).json()
    env, aid = app["environments"][0]["id"], app["id"]
    client.post(f"/api/projects/{pid}/apps/environments/{env}/approve", json={"note": "our own demo site"})

    def discover() -> dict[str, dict]:
        rid = client.post(f"/api/projects/{pid}/runs", json={"kind": "discover", "environment_id": env}).json()["id"]
        assert run_one("w1") == rid
        assert client.get(f"/api/projects/{pid}/runs/{rid}").json()["state"] == "done"
        return {c["key"]: c for c in client.get(f"/api/projects/{pid}/apps/{aid}/cases").json()}

    v1 = discover()
    assert {c["status"] for c in v1.values()} == {"new"}
    keep = v1["button:/:Show offers"]["id"]
    client.patch(f"/api/projects/{pid}/apps/{aid}/cases/{v1['tab:/:Reviews']['id']}", json={"status": "disabled"})

    again = discover()  # same site
    assert {k: c["status"] for k, c in again.items() if c["status"] != "active"} == {"tab:/:Reviews": "disabled"}
    assert again["button:/:Show offers"]["id"] == keep  # same case, history kept

    shop.set_variant("v2")
    rel = discover()
    assert rel["button:/:Show deals"]["status"] == "new"
    assert rel["nav:Help->/help"]["status"] == "new"
    assert rel["page:/help"]["status"] == "new"
    cart = rel["button:/products/{n}:Add to cart"]
    assert cart["status"] == "changed" and cart["steps"][1]["target"]["css"] == "#add-btn"
    for gone in ("button:/:Show offers", "nav:Account->/account", "page:/account"):
        assert rel[gone]["status"] == "active", gone  # missing once: not retired yet
    assert rel["tab:/:Reviews"]["status"] == "disabled"

    m = client.get(f"/api/projects/{pid}/apps/{aid}/model").json()
    assert m["version"] == 3 and m["diff"]["screens_added"] == ["/help"] and m["diff"]["screens_gone"] == ["/account"]
    assert m["diff"]["cases"]["new"] >= 3 and m["diff"]["cases"]["changed"] >= 1

    rel2 = discover()
    for gone in ("button:/:Show offers", "nav:Account->/account", "page:/account"):
        assert rel2[gone]["status"] == "obsolete", gone
    assert rel2["button:/products/{n}:Add to cart"]["status"] == "active"  # stable again
    assert rel2["button:/:Show deals"]["status"] == "active"
