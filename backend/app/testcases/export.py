"""A web test case as a stand-alone pytest + Playwright file: same steps, same checks, runnable without this platform.

Run it:  pip install pytest playwright && playwright install chromium && pytest exported_test.py
A test that needs a login reads a saved Playwright session from FT_STORAGE_STATE (never a password in the file).
"""
import re
from typing import Any

HEADER = '''"""{title}

Exported from FunTest ({key}). Run: pytest {filename}
Needs: pip install pytest playwright && playwright install chromium   (no plugin needed)
Signed-in pages: set FT_STORAGE_STATE to a saved Playwright storage-state file.
"""
import os
import re

from playwright.sync_api import Page, expect, sync_playwright


def locate(page: Page, loc: dict):
    if loc.get("testid"):
        return page.get_by_test_id(loc["testid"]).first
    if loc.get("role") and loc.get("name"):
        return page.get_by_role(loc["role"], name=loc["name"], exact=True).first
    return page.locator(loc["css"]).first


def template(url: str) -> str:
    from urllib.parse import urlsplit, parse_qsl
    u = urlsplit(url.split("#")[0])
    seg = lambda s: "{{n}}" if s.isdigit() else s  # noqa: E731
    path = "/" + "/".join(seg(s) for s in u.path.split("/") if s)
    if u.query:
        q = sorted({{(k, "{{n}}" if v.isdigit() else "{{v}}") for k, v in parse_qsl(u.query, keep_blank_values=True)}})
        path += "?" + "&".join(f"{{k}}={{v}}" for k, v in q)
    return path


def test_{name}():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(storage_state=os.environ.get("FT_STORAGE_STATE") or None)
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        loads = []  # status of every page the test opened
        page.on("response", lambda r: r.request.is_navigation_request() and r.frame == page.main_frame and loads.append(r.status))
'''


def to_pytest(case: dict[str, Any]) -> tuple[str, str]:
    """(file name, python source) for one web case."""
    name = re.sub(r"[^a-z0-9]+", "_", case["title"].lower()).strip("_")[:60] or "case"
    filename = f"test_{name}.py"
    lines = [HEADER.format(title=case["title"].replace('"""', "'''"), key=case["key"], filename=filename, name=name)]
    for st in case["steps"]:
        if st["do"] == "goto":
            lines.append(f"        page.goto({st['url']!r})")
        elif st["do"] == "click":
            lines.append(f"        locate(page, {repr(st['target'])}).click()")
        elif st["do"] == "fill":
            lines.append(f"        locate(page, {repr(st['target'])}).fill({st['value']!r})")
        elif st["do"] == "press":
            lines.append(f"        locate(page, {repr(st['target'])}).press({st['key']!r})")
        lines.append('        page.wait_for_load_state("networkidle")')
    exp = case.get("expected") or {}
    # same order as the engine's verdict: a JavaScript error first, then each expectation
    lines.append('        assert not errors, f"JavaScript errors: {errors}"')
    if exp.get("status_ok"):
        lines.append('        assert loads and loads[-1] < 400, f"the page answered {loads[-1] if loads else None}"')
    if "url_template" in exp:
        lines.append(f"        assert template(page.url) == {exp['url_template']!r}")
    if "tab_selected" in exp:
        lines.append(f"        expect(locate(page, {repr(exp['tab_selected'])})).to_have_attribute('aria-selected', 'true')")
    if "text_contains" in exp:
        lines.append(f"        expect(page.locator('body')).to_contain_text(re.compile({re.escape(exp['text_contains'])!r}, re.I))")
    if "media" in exp:
        lines.append("        # video checks (picture, sound, buffering, subtitles) run in FunTest itself; here: the player is there")
        lines.append("        expect(page.locator('video').first).to_be_visible()")
    lines.append("        browser.close()")
    return filename, "\n".join(lines) + "\n"
