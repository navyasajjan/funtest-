"""The test generator, from hand-made screens (no browser)."""
from app.engine.generate import detect_features, generate
from app.engine.web.crawl import Screen, blocked_word
from app.projects.schemas import DEFAULT_NEVER_CLICK

O = "https://shop.test"


def link(name, path, nav=False):
    return {"name": name, "href": O + path, "inNav": nav, "locator": {"role": "link", "name": name, "css": f"a[href='{path}']"}}


def button(name, in_form=False):
    return {"name": name, "inForm": in_form, "submit": in_form, "locator": {"role": "button", "name": name, "css": "#b"}}


NAV = [link("Home", "/", True), link("Products", "/products", True), link("Log out", "/logout", True)]


def screen(path, h1="", links=(), buttons=(), tabs=(), search=(), status=200, samples=1):
    from app.engine.web.urls import template
    facts = {"h1": h1, "title": h1, "links": list(NAV) + list(links), "buttons": list(buttons), "tabs": list(tabs),
             "search": list(search), "forms": [], "videos": 0, "skeleton": "s"}
    return Screen(fingerprint=path, url=O + path, template=template(O + path), status=status, facts=facts, samples=samples)


def keys(cases):
    return [c.key for c in cases]


def test_nav_links_are_tested_once_not_on_every_page():
    cases = generate([screen("/"), screen("/products"), screen("/about")], DEFAULT_NEVER_CLICK)
    nav = [c for c in cases if c.kind == "link" and c.key.startswith("nav:")]
    assert sorted(c.key for c in nav) == ["nav:Home->/", "nav:Log out->/logout", "nav:Products->/products"]
    assert all(c.steps[0]["url"] == O + "/" for c in nav)  # run from the start page


def test_never_click_words_make_blocked_cases():
    cases = generate([screen("/account", buttons=[button("Delete account"), button("Edit preferences")]), screen("/x")],
                     DEFAULT_NEVER_CLICK)
    by = {c.key: c for c in cases}
    assert "delete" in by["button:/account:Delete account"].blocked_reason
    assert by["button:/account:Edit preferences"].blocked_reason is None
    assert "log out" in by["nav:Log out->/logout"].blocked_reason


def test_list_page_links_collapse_to_one_case_per_target_type():
    items = [link(f"Item {i}", f"/products/{i}") for i in range(1, 21)]
    pages = [link(str(p), f"/products?page={p}") for p in range(1, 101)]
    cases = generate([screen("/products", links=items + pages), screen("/")], DEFAULT_NEVER_CLICK)  # 2 pages: nav is shared
    own = [k for k in keys(cases) if k.startswith("link:")]
    assert own == ["link:/products->/products/{n}", "link:/products->/products?page={n}"]


def test_form_buttons_skipped_in_read_only_but_kept_in_full():
    s = [screen("/contact", buttons=[button("Send", in_form=True)])]
    assert "button:/contact:Send" not in keys(generate(s, []))
    assert "button:/contact:Send" in keys(generate(s, [], safety_mode="full"))


def test_search_uses_a_title_discover_actually_saw():
    box = {"name": "Search", "locator": {"role": "searchbox", "name": "Search", "css": "#q"}}
    cases = generate([screen("/search", search=[box]), screen("/products/7", h1="Blue Lamp")], [])
    s = next(c for c in cases if c.kind == "search")
    assert s.expected == {"text_contains": "Blue Lamp"}
    assert s.steps[1] == {"do": "fill", "target": box["locator"], "value": "Blue Lamp"}
    # nothing seen to search for → no made-up search case
    assert not [c for c in generate([screen("/search", search=[box])], []) if c.kind == "search"]


def test_broken_pages_get_no_page_case_and_keys_are_stable():
    a = generate([screen("/"), screen("/gone", status=404)], [])
    assert "page:/gone" not in keys(a)
    assert keys(a) == keys(generate([screen("/"), screen("/gone", status=404)], []))
    assert next(c for c in a if c.key == "page:/").priority == 1


def test_blocked_word_matches_whole_words_only():
    assert blocked_word("Pay now", ["pay"]) == "pay"
    assert blocked_word("Display settings", ["pay"]) is None
    assert blocked_word("LOG OUT", ["log out"]) == "log out"
    assert blocked_word("Anything", ["", "  "]) is None


def test_features():
    box = {"name": "q", "locator": {}}
    assert detect_features([screen("/", search=[box]), screen("/products/1", h1="x")]) == ["catalogue", "navigation", "search"]
