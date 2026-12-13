"""Levels: test the important navigation first, then go deeper. Each level runs on its own and keeps its own record.

  1 Main navigation       the start screen and its main menu (header/nav links, bottom tabs) and the pages they open
  2 Menus and settings    menus, settings, categories, filters, search, tabs, and the pages they open
  3 Content               cards, banners, carousels and item pages: one of each kind, not every item
  4 Deep features         video playback, audio, subtitles (no level button yet: "Explore and test" runs them)

The rules read only generic signals (where a control sits, its role, words such as "settings" or "filter", whether a
link is one item of a list), never names from one particular app. Word lists are module constants: change them here.
"""
import re
from collections import Counter
from typing import Any

from app.engine.web.urls import template

LEVELS = {1: "Main navigation", 2: "Menus, settings and categories", 3: "Content", 4: "Deep features"}
SELECTABLE = (1, 2, 3)  # the levels a person can run on their own

SECONDARY_WORDS = ("menu", "settings", "setting", "preferences", "options", "filter", "filters", "sort", "category",
                   "categories", "genre", "genres", "language", "languages", "profile", "account", "search", "more")
CONTENT_WORDS = ("next", "previous", "prev", "slide", "play", "watch", "trailer", "add to")
ITEM_PLACEHOLDERS = ("{n}", "{id}", "{slug}")
ITEMS_IN_A_LIST = 4  # this many links to pages under one parent path on one page = a list of items (cards)


def _has(words: tuple[str, ...], text: str) -> bool:
    low = re.sub(r"[-_/]", " ", text.lower())
    return any(re.search(rf"\b{re.escape(w)}\b", low) for w in words)


def secondary(text: str) -> bool:
    """Names a menu, setting, category or filter ("Settings", "Sort by", "/genre/{slug}")."""
    return _has(SECONDARY_WORDS, text)


def is_content_page(tmpl: str) -> bool:
    """One item of many (a movie, a product), not a menu, settings or category page. Only the path counts:
    /products?page={n} is a list of items, not an item."""
    path = tmpl.split("?")[0]
    return any(p in path for p in ITEM_PLACEHOLDERS) and not secondary(path)


def _parent(tmpl: str) -> str:
    return tmpl.split("?")[0].rsplit("/", 1)[0]


def list_groups(links: list[dict[str, Any]]) -> Counter[str]:
    """How many of a page's own (non-menu) links point under each parent path. Top-level pages are never list items."""
    return Counter(p for ln in links if not ln.get("inNav") and (p := _parent(template(ln["href"]))))


def link_level(name: str, in_nav: bool, from_start: bool, target_tmpl: str, groups: Counter[str]) -> int:
    """Main navigation is the start page's menu; a menu deeper in (a pager, a side menu) is level 2."""
    if in_nav and from_start:
        return 1
    if in_nav or secondary(name) or secondary(target_tmpl):
        return 2
    if is_content_page(target_tmpl) or groups.get(_parent(target_tmpl), 0) >= ITEMS_IN_A_LIST:
        return 3
    return 2


def classify(kind: str, name: str = "", *, main: bool = False, page_level: int = 1) -> int:
    """The level of a control (or check) of this kind and name, on a page of page_level.
    main: it sits in the app's main navigation (a header/nav control on a main page, a tab on the start screen)."""
    if kind == "media":
        return 4
    if kind == "launch" or main:
        return 1
    if kind in ("tab", "search") or secondary(name):
        return 2
    if kind == "card" or _has(CONTENT_WORDS, name):
        return 3
    return max(page_level, 2)  # any other control belongs with the page it is on


def parse(raw: Any) -> list[int]:
    """The levels a run asked for, sorted. Raises ValueError for anything else."""
    if not isinstance(raw, list) or not raw or not all(isinstance(n, int) and not isinstance(n, bool) for n in raw):
        raise ValueError(f"levels must be a non-empty list of numbers from {list(SELECTABLE)}")
    bad = sorted(set(raw) - set(SELECTABLE))
    if bad:
        raise ValueError(f"unknown level(s) {bad}; known: {list(SELECTABLE)}")
    return sorted(set(raw))
