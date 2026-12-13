"""Run one generated case in a fresh browser context and decide PASS / FAIL / INCONCLUSIVE.

Order of the verdict (first match wins):
  1. a step could not be done (element gone, timeout)      → INCONCLUSIVE (the app may have changed; re-discover)
  2. JavaScript error on the page                         → FAIL major
  3. same-origin call failed (5xx, 4xx, network error)     → FAIL major (the page itself) / minor (a 4xx sub-resource)
  4. an expectation not met                               → FAIL
  5. blank page                                           → FAIL major
  otherwise PASS. A failing high-priority page case (the start page) is critical.
Evidence: a screenshot after every step, and before every press with the element's box recorded; each step is
also reported to on_action as it happens (the actions table). Video and trace are kept for every test when keep_all,
else only for a FAIL; console and network logs for a FAIL.
"""
import hashlib
import json
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, Locator, Page
from playwright.sync_api import Error as PlaywrightError

from app.engine.web.login import MASK
from app.engine.web.media import CHECK_NAMES, check_media
from app.engine.web.urls import same_origin, template

ACTION_TIMEOUT_MS = 6_000
IGNORED_PATHS = ("/favicon.ico",)
SIGNATURE_JS = "() => location.href + '|' + document.querySelectorAll('*').length + '|' + document.body.innerText"


@dataclass
class Outcome:
    status: str
    severity: str | None = None
    actual: str = ""
    reason: str = ""
    duration_ms: int = 0
    steps: list[dict[str, Any]] = field(default_factory=list)
    evidence: list[tuple[str, str, int | None]] = field(default_factory=list)  # (type, absolute path, step n)


class Watch:
    """Everything the page says while a case runs."""

    def __init__(self, page: Page, origin: str):
        self.page_errors: list[str] = []
        self.console_errors: list[str] = []
        self.bad_calls: list[dict[str, Any]] = []
        self.nav_status: int | None = None
        page.on("pageerror", lambda e: self.page_errors.append(str(e).splitlines()[0][:300]))
        page.on("console", lambda m: m.type == "error" and not m.text.startswith("Failed to load resource")
                and self.console_errors.append(m.text[:300]))

        def on_response(r) -> None:
            if r.request.is_navigation_request() and r.frame == page.main_frame:
                self.nav_status = r.status
            if r.status >= 400 and same_origin(r.url, origin) and not r.url.split("?")[0].endswith(IGNORED_PATHS):
                self.bad_calls.append({"url": r.url, "status": r.status, "method": r.request.method,
                                       "document": r.request.resource_type == "document"})

        def on_failed(req) -> None:
            fail = req.failure or ""
            if same_origin(req.url, origin) and "ERR_ABORTED" not in fail:
                self.bad_calls.append({"url": req.url, "status": 0, "method": req.method, "error": fail,
                                       "document": req.resource_type == "document"})
        page.on("response", on_response)
        page.on("requestfailed", on_failed)


def resolve(page: Page, loc: dict[str, Any]) -> Locator | None:
    """The locator ladder: test id → role + name → css. First one that finds a visible element wins."""
    tries: list[Locator] = []
    if loc.get("testid"):
        tries.append(page.get_by_test_id(loc["testid"]))
    if loc.get("role") in ("link", "button", "tab", "searchbox") and loc.get("name"):
        tries.append(page.get_by_role(loc["role"], name=loc["name"], exact=True))
    if loc.get("css"):
        tries.append(page.locator(loc["css"]))
    for t in tries:
        try:
            for i in range(min(t.count(), 5)):
                if t.nth(i).is_visible():
                    return t.nth(i)
        except PlaywrightError:
            continue
    return None


def _settle(page: Page) -> None:
    try:
        page.wait_for_load_state("networkidle", timeout=3_000)
    except PlaywrightError:
        pass


def _sig(page: Page) -> str:
    try:
        return hashlib.sha1(page.evaluate(SIGNATURE_JS).encode()).hexdigest()
    except PlaywrightError:
        return ""


def _describe(loc: dict[str, Any]) -> str:
    return f"{loc.get('role', 'element')} “{loc.get('name') or loc.get('css')}”"


PROPS_JS = """e => ({tag: e.tagName.toLowerCase(), id: e.id || null,
  testid: e.getAttribute('data-testid') || e.getAttribute('data-test') || null, aria_label: e.getAttribute('aria-label'),
  enabled: !e.disabled && e.getAttribute('aria-disabled') !== 'true', in_nav: !!e.closest('nav,header,[role=navigation]'),
  in_dialog: !!e.closest('[role=dialog],dialog,[aria-modal=true]'), text: (e.innerText || e.value || '').trim().slice(0, 80)})"""
KINDS = {"goto": "open", "click": "tap", "fill": "type", "press": "key"}


def run_case(browser: Browser, case: dict[str, Any], origin: str, out_dir: Path,
             session: dict[str, Any] | None = None, on_action: Callable[[dict[str, Any]], None] | None = None,
             keep_all: bool = False, checks: list[str] | None = None) -> Outcome:
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, record_video_dir=str(out_dir / "video"),
                              storage_state=session)
    ctx.tracing.start(screenshots=True, snapshots=True)
    page = ctx.new_page()
    page.set_default_timeout(ACTION_TIMEOUT_MS)
    watch = Watch(page, origin)
    out = Outcome(status="PASS")
    before_click = after_click = ""
    try:
        for n, step in enumerate(case["steps"], start=1):
            note, do = "", step["do"]
            t_step, url_before = time.monotonic(), page.url
            act: dict[str, Any] = {"connector": "playwright", "kind": KINDS.get(do, do), "from_screen": template(page.url) if n > 1 else None}
            try:
                if do == "goto":
                    page.goto(step["url"], wait_until="domcontentloaded")
                    note = step["url"]
                else:
                    el = resolve(page, step["target"])
                    act["element"] = {"name": step["target"].get("name", ""), "role": step["target"].get("role", ""),
                                      "locator": step["target"]}
                    if el is None:
                        out.status, out.reason = "INCONCLUSIVE", f"Could not find {_describe(step['target'])} (the page may have changed since Discover)."
                        out.steps.append({"n": n, "do": do, "ok": False, "note": out.reason})
                        _report(on_action, {**act, "status": "not_found", "url": url_before, "reason": out.reason,
                                            "verdict": {"found": False}})
                        break
                    note = _describe(step["target"])
                    act["before_shot"] = _before(page, el, act, out_dir / f"step-{n}-before.jpg")
                    if do == "click":
                        before_click = _sig(page)
                        el.click()
                    elif do == "fill":
                        el.fill(step["value"])
                    elif do == "press":
                        el.press(step["key"])
                _settle(page)
                if do == "click":
                    after_click = _sig(page)
            except PlaywrightError as e:
                out.status, out.reason = "INCONCLUSIVE", f"Step {n} ({do} {note}) did not finish: {str(e).splitlines()[0][:200]}"
                out.steps.append({"n": n, "do": do, "ok": False, "note": out.reason})
                _report(on_action, {**act, "status": "not_found", "url": url_before, "reason": out.reason, "verdict": {"error": out.reason}})
                break
            shot = out_dir / f"step-{n}.jpg"
            page.screenshot(path=str(shot), type="jpeg", quality=60, mask=[page.locator(MASK)])
            out.evidence.append(("screenshot", str(shot), n))
            out.steps.append({"n": n, "do": do, "ok": True, "note": note})
            _report(on_action, {**act, "url": page.url, "to_screen": template(page.url), "after_shot": str(shot),
                                "duration_ms": int((time.monotonic() - t_step) * 1000),
                                "verdict": {"url_changed": page.url != url_before,
                                            "page_changed": do == "click" and before_click != after_click}})

        if out.status == "PASS":
            _judge(page, case, watch, out, before_click, after_click, out_dir, checks)
    finally:
        failed = out.status == "FAIL"
        keep = failed or keep_all
        trace = out_dir / "trace.zip"
        ctx.tracing.stop(path=str(trace) if keep else None)
        video = page.video
        ctx.close()
        if keep:
            out.evidence.append(("trace", str(trace), None))
            if video:
                out.evidence.append(("video", video.path(), None))
        if failed:
            log = out_dir / "page-log.json"
            log.write_text(json.dumps({"page_errors": watch.page_errors, "console_errors": watch.console_errors,
                                       "failed_calls": watch.bad_calls}, indent=2), encoding="utf-8")
            out.evidence.append(("console", str(log), None))
        if out.status in ("FAIL", "INCONCLUSIVE") and (out_dir / "media-report.json").exists():
            out.evidence.append(("console", str(out_dir / "media-report.json"), None))
            frames = sorted((out_dir / "frames").glob("f*.png"))
            for i in sorted({0, len(frames) // 2, len(frames) - 1}) if frames else []:
                out.evidence.append(("screenshot", str(frames[i]), None))
        if not keep:
            shutil.rmtree(out_dir / "video", ignore_errors=True)
        if out.status == "PASS":
            shutil.rmtree(out_dir / "frames", ignore_errors=True)
        out.duration_ms = int((time.monotonic() - t0) * 1000)
    return out


def _report(on_action: Callable[[dict[str, Any]], None] | None, action: dict[str, Any]) -> None:
    if on_action:
        on_action(action)


def _before(page: Page, el: Locator, act: dict[str, Any], shot: Path) -> str | None:
    """Bring the element into view, note where it is and what it is, and picture the screen before pressing it."""
    try:
        el.scroll_into_view_if_needed(timeout=ACTION_TIMEOUT_MS)
        box = el.bounding_box()
        act["element"]["bounds"] = [round(box["x"]), round(box["y"]), round(box["width"]), round(box["height"])] if box else None
        act["element"]["properties"] = el.evaluate(PROPS_JS)
        page.screenshot(path=str(shot), type="jpeg", quality=60, mask=[page.locator(MASK)])
        return str(shot)
    except PlaywrightError:
        return None  # the press itself still runs and reports its own error


def _fail(out: Outcome, severity: str, actual: str, reason: str) -> None:
    out.status, out.severity, out.actual, out.reason = "FAIL", severity, actual, reason


def _judge(page: Page, case: dict[str, Any], w: Watch, out: Outcome, before: str, after: str, out_dir: Path,
           checks: list[str] | None = None) -> None:
    exp = case.get("expected") or {}
    media = check_media(page, out_dir, int(exp["media"].get("watch_s", 8)), checks) if "media" in exp else None
    if media is not None:  # each video check as its own line, so audio or subtitles can be read (and rerun) alone
        for c, verdict in media.checks.items():
            if verdict != "not_checked":
                out.steps.append({"n": len(out.steps) + 1, "do": "check", "check": c, "ok": verdict == "pass",
                                  "note": f"{CHECK_NAMES[c]}: {verdict.replace('_', ' ')}"})
    critical = case.get("kind") == "page" and case.get("priority") == 1  # the start page; priority alone means "in smoke"
    if w.page_errors or w.console_errors:
        err = (w.page_errors or w.console_errors)[0]
        return _fail(out, "critical" if critical else "major", f"JavaScript error: {err}", "The page threw an error while doing this.")
    if w.bad_calls:
        c = next((c for c in w.bad_calls if c["document"]), None) or next((c for c in w.bad_calls if c["status"] >= 500 or c["status"] == 0), None) or w.bad_calls[0]
        what = f"{c['method']} {c['url']} → {c['status'] or c.get('error')}"
        if c["document"]:
            return _fail(out, "critical" if critical else "major", what, f"The page answered {c['status']}" + (" (not found)." if c["status"] == 404 else "."))
        sev = "major" if (c["status"] >= 500 or c["status"] == 0) else "minor"
        return _fail(out, "critical" if critical else sev, what, "A call the page made to its own server failed.")
    if exp.get("status_ok") and w.nav_status and w.nav_status >= 400:
        return _fail(out, "critical" if critical else "major", f"HTTP {w.nav_status}", "The page did not load.")
    if "url_template" in exp and template(page.url) != exp["url_template"]:
        return _fail(out, "major", f"Ended on {template(page.url)}", f"Expected to open {exp['url_template']}.")
    if "tab_selected" in exp:
        el = resolve(page, exp["tab_selected"])
        if not el or el.get_attribute("aria-selected") != "true":
            return _fail(out, "minor", "The tab did not become selected.", "Clicking the tab should show its content.")
    if exp.get("dom_changes") and before == after:
        return _fail(out, "minor", "Nothing on the page changed.", "Clicking it should do something visible.")
    if "text_contains" in exp:
        text = page.evaluate("() => document.body.innerText")
        if exp["text_contains"].lower() not in text.lower():
            return _fail(out, "major", "“" + exp["text_contains"] + "” is not on the page.", "The search should find an item the site lists.")
    if media is not None:
        if media.findings:
            first, rest = media.findings[0], media.findings[1:]
            return _fail(out, first.severity, first.actual, " ".join([first.reason, *(f.actual for f in rest)]))
        if media.unsure:  # honest: what we could not check is never reported as passed
            out.status, out.actual = "INCONCLUSIVE", "The video plays."
            out.reason = " ".join(media.unsure)
            return
        passed = [CHECK_NAMES[c].lower() for c, v in media.checks.items() if v == "pass"]
        out.actual = "The video plays. Passed: " + ", ".join(passed) + "."
        return
    blank = page.evaluate("() => !document.body.innerText.trim() && !document.querySelector('img,video,canvas,svg')")
    if blank:
        return _fail(out, "critical" if critical else "major", "The page is blank.", "Nothing was shown.")
    out.actual = "As expected."
