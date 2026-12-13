"""Test cases from what Discover found: templates × elements (PLAN §4).

Each case gets a stable key built from the page template and the element, never from a run or a database id,
so its history follows it across Discovers. Steps and expectations are plain JSON the executor understands:
  steps:    {"do": "goto", "url"} | {"do": "click", "target"} | {"do": "fill", "target", "value"} | {"do": "press", "target", "key"}
  expected: {"status_ok"} {"url_template"} {"tab_selected"} {"dom_changes"} {"text_contains"}
Every case also gets the always-on health checks in the executor (no JS errors, no failed same-origin calls,
not blank). Every case gets a level (levels.py). A control is tested once per page type: when a second page of the
same type has other controls, only those are added, and the repeats are listed as duplicates.
"""
from dataclasses import dataclass, field
from typing import Any

from app.engine.levels import classify, is_content_page, link_level, list_groups
from app.engine.web.crawl import Screen, blocked_word
from app.engine.web.urls import same_origin, template

NAV_SHARE = 0.5          # a nav link on at least half the pages is tested once, not on every page
MAX_LINK_GROUPS = 15     # per page: list pages link to many items of one type; one case per target type


@dataclass
class CaseSpec:
    key: str
    title: str
    kind: str
    template: str
    steps: list[dict[str, Any]]
    expected: dict[str, Any] = field(default_factory=dict)
    priority: int = 2
    blocked_reason: str | None = None
    suites: list[str] = field(default_factory=lambda: ["regression"])
    level: int = 2

    def __post_init__(self) -> None:
        if self.priority == 1 and "smoke" not in self.suites:
            self.suites = ["smoke", *self.suites]


def detect_features(screens: list[Screen]) -> list[str]:
    f: set[str] = {"navigation"}
    for s in screens:
        x = s.facts
        if x["search"]:
            f.add("search")
        if x["tabs"]:
            f.add("tabs")
        if x["videos"]:
            f.add("video_player")
        if any(fm["password"] for fm in x["forms"]):
            f.add("login")
        if any(not fm["password"] for fm in x["forms"]):
            f.add("forms")
        if s.samples > 1 or any(t in s.template for t in ("{n}", "{id}", "{slug}")):
            f.add("catalogue")
    return sorted(f)


def _ok(s: Screen) -> bool:
    return 0 < s.status < 400


def generate(screens: list[Screen], never_click: list[str], safety_mode: str = "read_only",
             duplicates: list[dict[str, Any]] | None = None) -> list[CaseSpec]:
    """duplicates, when given, receives the controls not tested again because a page of the same type already has them."""
    ok = [s for s in screens if _ok(s)]
    if not ok:
        return []
    start = ok[0]
    cases: list[CaseSpec] = []
    goto = lambda s: {"do": "goto", "url": s.url}  # noqa: E731
    covered: dict[tuple[str, ...], str] = {}  # (what, page type, name) → the page it is tested on

    def first(key: tuple[str, ...], s: Screen, kind: str, name: str, level: int) -> bool:
        """True the first time; afterwards the repeat is listed as a duplicate and skipped."""
        if key not in covered:
            covered[key] = s.url
            return True
        if duplicates is not None and covered[key] != s.url:
            duplicates.append({"kind": kind, "what": f"{name} on {s.url}", "same_as": covered[key], "level": level,
                               "why": "the same control on another page of this type: tested once"})
        return False

    # pages
    for s in ok:
        name = s.facts["h1"] or s.template
        if first(("page", s.template), s, "page", name, s.level):
            cases.append(CaseSpec(f"page:{s.template}", f"Open {name}" + (f" ({s.template})" if name != s.template else ""), "page", "page_loads",
                                  [goto(s)], {"status_ok": True}, priority=1 if s is start else 2, level=1 if s is start else s.level))

    # links: shared nav links once (from the start page), then each page's own links grouped by target type
    seen_on: dict[tuple[str, str], int] = {}
    for s in ok:
        for ln in {(ln["name"], template(ln["href"])) for ln in s.facts["links"] if ln["inNav"]}:
            seen_on[ln] = seen_on.get(ln, 0) + 1
    global_nav = {k for k, n in seen_on.items() if len(ok) >= 2 and n >= max(2, NAV_SHARE * len(ok))}

    done_nav: set[tuple[str, str]] = set()
    for s in ok:
        groups: set[str] = set()
        lists = list_groups(s.facts["links"])
        for ln in s.facts["links"]:
            href = ln["href"]
            if not same_origin(href, start.url) or not ln["name"]:
                continue
            target = template(href)
            nav_key = (ln["name"], target)
            word = blocked_word(ln["name"], never_click)
            if nav_key in global_nav:
                if nav_key in done_nav:
                    continue
                done_nav.add(nav_key)
                page = start if any((l2["name"], template(l2["href"])) == nav_key for l2 in start.facts["links"]) else s
                key, title, level = f"nav:{ln['name']}->{target}", f"Menu link “{ln['name']}” opens {target}", 1
            else:
                if target in groups or len(groups) >= MAX_LINK_GROUPS or target == s.template:
                    continue
                groups.add(target)
                level = link_level(ln["name"], ln["inNav"], s is start, target, lists)
                if not first(("link", s.template, target), s, "link", ln["name"], level):
                    continue
                page = s
                key, title = f"link:{s.template}->{target}", f"On {s.template}, link “{ln['name']}” opens {target}"
            cases.append(CaseSpec(key, title, "link", "link_opens", [goto(page), {"do": "click", "target": ln["locator"]}],
                                  {"url_template": target, "status_ok": True}, priority=1 if key.startswith("nav:") else 2,
                                  blocked_reason=f"never-click word “{word}”" if word else None, level=level))

    # tabs
    for s in ok:
        for t in s.facts["tabs"]:
            if not t["name"] or not first(("tab", s.template, t["name"]), s, "tab", t["name"], 2):
                continue
            word = blocked_word(t["name"], never_click)
            cases.append(CaseSpec(f"tab:{s.template}:{t['name']}", f"Tab “{t['name']}” on {s.template} shows its content",
                                  "tab", "tab_switches", [goto(s), {"do": "click", "target": t["locator"]}],
                                  {"tab_selected": t["locator"]}, blocked_reason=f"never-click word “{word}”" if word else None,
                                  level=classify("tab", t["name"], page_level=s.level)))

    # buttons (form buttons only when the environment allows changes)
    for s in ok:
        names: set[str] = set()
        for b in s.facts["buttons"]:
            if not b["name"] or b["name"] in names or (b["inForm"] and safety_mode == "read_only"):
                continue
            names.add(b["name"])
            level = classify("button", b["name"], main=bool(b.get("inNav")) and s.level == 1, page_level=s.level)
            if not first(("button", s.template, b["name"]), s, "button", b["name"], level):
                continue
            word = blocked_word(b["name"], never_click)
            cases.append(CaseSpec(f"button:{s.template}:{b['name']}", f"Button “{b['name']}” on {s.template} does something visible",
                                  "button", "button_responds", [goto(s), {"do": "click", "target": b["locator"]}],
                                  {"dom_changes": True}, blocked_reason=f"never-click word “{word}”" if word else None, level=level))

    # video players: does the video really play (start, picture, sound, buffering, subtitles, pause, seek)
    for s in ok:
        if s.facts["videos"] and first(("media", s.template), s, "media", "video", 4):
            cases.append(CaseSpec(f"media:{s.template}", f"Video on {s.template} plays properly", "media", "media_plays",
                                  [goto(s)], {"media": {"watch_s": 8}}, priority=1, level=4))

    # search: look for an item Discover saw, by the name the site itself shows
    items = [s for s in ok if is_content_page(s.template) and s.facts["h1"]]  # an item's own title, never a list page's
    for s in ok:
        for box in s.facts["search"][:1]:
            if not items or not first(("search", s.template), s, "search", "search", 2):
                continue
            term = items[0].facts["h1"]
            cases.append(CaseSpec(f"search:{s.template}", f"Search on {s.template} finds “{term}”", "search", "search_finds",
                                  [goto(s), {"do": "fill", "target": box["locator"], "value": term},
                                   {"do": "press", "target": box["locator"], "key": "Enter"}],
                                  {"text_contains": term}, priority=1, level=2))
    return cases
