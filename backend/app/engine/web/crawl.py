"""Discover: a walk of a website, following same-origin links only (it never clicks buttons).

Pages are grouped by fingerprint (URL template + structure + the controls on the page), so 2,000 product pages count
as one screen type: at most `samples_per_template` of them are opened, and a page whose controls differ from the
others of its type is kept as a screen of its own. Each address gets a level (levels.py): level 1 pages (main
navigation) are opened first, then level 2, then content; nothing above `max_level` is opened. Budgets stop the walk.
Pages left out as duplicates are listed, so a report can say which were skipped and why.
"""
import heapq
import re
import time
from collections import Counter, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page

from app.engine.levels import link_level, list_groups
from app.engine.web.login import MASK
from app.engine.web.urls import clean, fingerprint, is_download, same_origin, template

FACTS_JS = (Path(__file__).parent / "facts.js").read_text(encoding="utf-8")


@dataclass
class Budget:
    max_pages: int = 200
    max_minutes: float = 30
    max_depth: int = 8
    samples_per_template: int = 2


@dataclass
class Screen:
    fingerprint: str
    url: str
    template: str
    status: int
    facts: dict[str, Any]
    samples: int = 1
    screenshot: str | None = None
    level: int = 1


@dataclass
class CrawlResult:
    screens: list[Screen] = field(default_factory=list)
    visited: int = 0
    skipped_same_template: int = 0
    stopped_by: str = "done"  # done | pages | time | aborted
    duplicates: list[dict[str, Any]] = field(default_factory=list)  # pages left out: {kind, what, same_as, why, level}


MAX_LISTED = 500  # duplicates listed by name; the count is always complete


def functions(facts: dict[str, Any]) -> str:
    """What a person can do on a page (its buttons, tabs, search, forms, video), not what it shows."""
    f = {f"b:{b['name']}" for b in facts["buttons"]} | {f"t:{t['name']}" for t in facts["tabs"]}
    f |= {"search"} if facts["search"] else set()
    f |= {f"form:{fm['password']}:{fm['fields']}" for fm in facts["forms"]}
    f |= {"video"} if facts["videos"] else set()
    return "|".join(sorted(f))


def blocked_word(name: str, never_click: list[str]) -> str | None:
    """The never-click word in this control's name, matched as whole words ("pay" blocks "Pay now", not "Display")."""
    low = name.lower()
    return next((w for w in never_click if w.strip() and re.search(rf"\b{re.escape(w.strip().lower())}\b", low)), None)


def crawl(page: Page, start_url: str, budget: Budget, never_click: list[str], shots_dir: Path,
          log: Callable[[str], None] = print, on_screen: Callable[[Screen], None] = lambda s: None,
          should_stop: Callable[[], bool] = lambda: False, max_level: int = 3) -> CrawlResult:
    res = CrawlResult()
    by_fp: dict[str, Screen] = {}
    start = clean(start_url)
    level: dict[str, int] = {start: 1}  # best level known for each address queued
    opened: set[str] = set()
    skipped: set[str] = set()  # distinct addresses not opened because their page type had enough samples
    per_template: Counter[str] = Counter({template(start_url): 1})
    todo: list[tuple[int, int, int, str]] = [(1, 0, 0, start)]  # (level, depth, order, url): main navigation first
    order = 0
    deadline = time.monotonic() + budget.max_minutes * 60
    shots_dir.mkdir(parents=True, exist_ok=True)

    def note(dup: dict[str, Any]) -> None:
        if len(res.duplicates) < MAX_LISTED:
            res.duplicates.append(dup)

    while todo:
        if should_stop():
            res.stopped_by = "aborted"
            break
        if res.visited >= budget.max_pages:
            res.stopped_by = "pages"
            break
        if time.monotonic() > deadline:
            res.stopped_by = "time"
            break
        lvl, depth, _, url = heapq.heappop(todo)
        if url in opened or lvl > level[url]:
            continue  # already opened, or queued again later at a better level
        opened.add(url)
        try:
            resp = page.goto(url, wait_until="domcontentloaded", timeout=20_000)
            try:
                page.wait_for_load_state("networkidle", timeout=4_000)
            except PlaywrightError:
                pass  # busy pages (live tickers, video) never go idle
            facts = page.evaluate(FACTS_JS)
        except PlaywrightError as e:
            log(f"could not open {url}: {str(e).splitlines()[0]}")
            continue
        res.visited += 1
        status = resp.status if resp else 0
        tmpl = template(page.url)
        fp = fingerprint(tmpl, facts["skeleton"] + "|" + functions(facts))
        if fp in by_fp:
            by_fp[fp].samples += 1
            note({"kind": "page", "what": page.url, "same_as": by_fp[fp].url, "level": by_fp[fp].level,
                  "why": "same page type with the same controls: tested once"})
        else:
            shot = shots_dir / f"{fp}.jpg"
            page.screenshot(path=str(shot), type="jpeg", quality=60, full_page=False, mask=[page.locator(MASK)])
            s = Screen(fp, page.url, tmpl, status, facts, screenshot=str(shot), level=lvl)
            by_fp[fp] = s
            res.screens.append(s)
            on_screen(s)
            log(f"new screen {tmpl} ({status}, level {lvl}) {facts['h1'] or facts['title']}")
        if depth >= budget.max_depth or status >= 400:
            continue
        groups = list_groups(facts["links"])
        for link in facts["links"]:
            href = clean(link["href"])
            if not same_origin(href, start_url) or is_download(href) or blocked_word(link["name"], never_click):
                continue
            t = template(href)
            ll = link_level(link["name"], link["inNav"], depth == 0, t, groups)
            if ll > max_level:
                continue
            if href in level:
                if ll < level[href] and href not in opened:
                    level[href] = ll
                    order += 1
                    heapq.heappush(todo, (ll, depth + 1, order, href))
                continue
            if per_template[t] >= budget.samples_per_template:
                if href not in skipped:
                    skipped.add(href)
                    note({"kind": "page", "what": href, "same_as": t, "level": ll,
                          "why": f"not opened: {budget.samples_per_template} pages of this type were already opened"})
                continue
            per_template[t] += 1
            level[href] = ll
            order += 1
            heapq.heappush(todo, (ll, depth + 1, order, href))
    res.skipped_same_template = len(skipped)
    return res
