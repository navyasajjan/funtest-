"""Web driver (Playwright). Acts and captures only."""
import time
from urllib.parse import urlparse

from playwright.sync_api import Error as PwError
from playwright.sync_api import sync_playwright

from core import ActionResult, Element, Observation, fill, same_host

MAX_ELEMENTS = 150
# Runs in the page: visible interactive elements (+ headings, data-testid) with what each locator needs. Pierces open shadow roots.
FACTS_JS = r"""() => {
  const SEL = 'a[href],button,input:not([type=hidden]),select,textarea,[role=button],[role=link],[role=tab],[role=menuitem],' +
    '[role=checkbox],[role=radio],[role=switch],[role=option],[role=textbox],[onclick],[data-testid],h1,h2,h3,[contenteditable=true],' +
    'p,li,td,[role=alert],[role=status],[aria-live]';
  const all = (root) => { const out = [...root.querySelectorAll(SEL)];
    for (const el of root.querySelectorAll('*')) if (el.shadowRoot) out.push(...all(el.shadowRoot)); return out; };
  const clean = (t) => (t || '').replace(/\s+/g, ' ').trim().slice(0, 80);
  const visible = (el) => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && !el.closest('[hidden]'); };
  const roleOf = (el) => { const r = el.getAttribute('role'); if (r) return r; const t = el.tagName.toLowerCase(), ty = (el.type || '').toLowerCase();
    if (t === 'a') return 'link'; if (t === 'button') return 'button'; if (t === 'select') return el.multiple ? 'listbox' : 'combobox';
    if (t === 'textarea') return 'textbox'; if (/^h[1-6]$/.test(t)) return 'heading';
    if (t === 'input') { if (['submit', 'button', 'reset', 'image'].includes(ty)) return 'button';
      if (ty === 'checkbox') return 'checkbox'; if (ty === 'radio') return 'radio'; if (ty === 'search') return 'searchbox';
      return 'textbox'; } return ''; };
  const labelOf = (el) => { if (el.labels && el.labels.length) return clean(el.labels[0].innerText);
    const ids = el.getAttribute('aria-labelledby');
    return ids ? clean(ids.split(/\s+/).map(i => (document.getElementById(i) || {}).innerText || '').join(' ')) : ''; };
  const out = [];
  for (const el of all(document)) {
    if (!visible(el)) continue;
    const t = el.tagName.toLowerCase(), isField = ['input', 'select', 'textarea'].includes(t);
    const text = isField ? '' : clean(el.innerText);
    const label = labelOf(el), ph = clean(el.getAttribute('placeholder'));
    const name = clean(el.getAttribute('aria-label')) || label || text || ph || clean(el.title) || clean(el.alt) ||
      (t === 'input' && ['submit', 'button'].includes(el.type) ? clean(el.value) : '');
    if (!roleOf(el) && (!name || [...el.querySelectorAll('a,button')].some(c => clean(c.innerText) === text))) continue;  // skip empty text, and text that is just a link inside it  // plain text blocks only matter when they say something
    const r = el.getBoundingClientRect();
    out.push({role: roleOf(el), name, text, label, placeholder: ph, testid: el.getAttribute('data-testid') || '',
      type: (el.type || '').toLowerCase(), value: isField && el.type !== 'password' && t !== 'select' ? clean(el.value) : '',
      filled: el.type === 'password' && !!el.value, checked: !!el.checked, disabled: !!el.disabled,
      options: t === 'select' ? [...el.options].slice(0, 12).map(o => clean(o.text)) : [],
      focused: document.activeElement === el, x: Math.round(r.x + r.width / 2), y: Math.round(r.y + r.height / 2)});
  }
  return out;
}"""


class WebDriver:
    platform = "web"

    def __init__(self, url: str, headed: bool = False):
        self.url, self.host = url, urlparse(url).hostname or ""
        self.errors, self.fatal, self.left, self.facts = [], [], "", {}
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(headless=not headed)
        self.ctx = self.browser.new_context(viewport={"width": 1280, "height": 800})
        self.ctx.route("**/*", self._route)
        self.page = self.ctx.new_page()
        self.ctx.on("page", self._popup)
        self.page.on("console", lambda m: m.type == "error" and self._err(f"console: {m.text}", True))
        self.page.on("pageerror", lambda ex: self._err(f"uncaught: {ex}", True))
        self.page.on("response", lambda r: r.status >= 400 and self._err(f"http {r.status} {r.url}", r.status >= 500))
        self.page.goto(url, wait_until="load")

    # --- guardrails / capture ---
    def _route(self, route):
        req = route.request
        if req.is_navigation_request() and req.frame.parent_frame is None and not same_host(req.url, self.host):
            self.left = req.url
            return route.abort()
        route.continue_()

    def _popup(self, page):
        if page is not self.page:
            page.close()  # shortcut: popups/new tabs are closed; follow them if a target site needs it
            self._err("popup window was closed (tests stay in one tab)", False)

    def _err(self, msg: str, fatal: bool):
        if "net::ERR_ABORTED" in msg or "ERR_BLOCKED" in msg:
            return  # our own aborted off-host navigation
        self.errors.append(msg[:300])
        if fatal:
            self.fatal.append(msg[:300])

    def _settle(self):
        try:
            self.page.wait_for_load_state("load", timeout=8000)
            self.page.wait_for_load_state("networkidle", timeout=2000)
        except PwError:
            pass

    # --- interface ---
    def observe(self, shot: str | None) -> Observation:
        self._settle()
        facts = self.page.evaluate(FACTS_JS)[:MAX_ELEMENTS]
        self.facts = {i: f for i, f in enumerate(facts, 1)}
        els = []
        for i, f in self.facts.items():
            extra = []
            if f["value"]:
                extra.append(f'value="{f["value"]}"')
            if f["filled"]:
                extra.append("(filled)")
            if f["role"] in ("checkbox", "radio", "switch"):
                extra.append("checked" if f["checked"] else "unchecked")
            if f["options"]:
                extra.append("options: " + " | ".join(f["options"]))
            if f["disabled"]:
                extra.append("disabled")
            els.append(Element(i, f["role"] or "text", f["name"], f["focused"], " ".join(extra)))
        path = ""
        if shot:
            try:
                self.page.screenshot(path=shot)
                path = shot
            except PwError:
                pass
        obs = Observation("web", self.page.title()[:80], self.page.url, els, self.errors, self.fatal, screenshot=path)
        if self.left:
            obs.stop = f"navigation to {self.left} blocked: outside {self.host}"
        self.errors, self.fatal = [], []
        return obs

    def _candidates(self, f: dict) -> list[dict]:
        c = []
        if f["testid"]:
            c.append({"by": "testid", "value": f["testid"]})
        if f["role"] and f["name"]:
            c.append({"by": "role", "role": f["role"], "value": f["name"]})
        if f["label"]:
            c.append({"by": "label", "value": f["label"]})
        if f["placeholder"]:
            c.append({"by": "placeholder", "value": f["placeholder"]})
        if f["text"]:
            c.append({"by": "text", "value": f["text"]})
        return c

    def _loc(self, loc: dict):
        p, v = self.page, loc.get("value")
        return {"testid": lambda: p.get_by_test_id(v),
                "role": lambda: p.get_by_role(loc["role"], name=v, exact=True),
                "label": lambda: p.get_by_label(v, exact=True),
                "placeholder": lambda: p.get_by_placeholder(v, exact=True),
                "text": lambda: p.get_by_text(v, exact=True)}[loc["by"]]()

    def resolve(self, ref: int) -> dict:
        """Best locator that matches exactly one element; coordinates only as a flagged last resort."""
        f = self.facts[ref]
        for c in self._candidates(f):
            try:
                if self._loc(c).count() == 1:
                    return c
            except PwError:
                continue  # e.g. a role Playwright doesn't know
        return {"by": "xy", "x": f["x"], "y": f["y"]}

    def act(self, action: dict) -> ActionResult:
        args = action["args"]
        loc = self.resolve(args["ref"]) if "ref" in args else None
        return self.replay_step({"tool": action["tool"], "args": args, "locator": loc})

    def check(self, action: dict) -> ActionResult:
        args = action.get("args", {})
        loc = action.get("locator") or (self.resolve(args["ref"]) if "ref" in args else None)
        return self.replay_step({"tool": action["tool"], "args": args, "locator": loc})

    def replay_step(self, step: dict) -> ActionResult:
        tool, args, loc = step["tool"], {k: v for k, v in (step.get("args") or {}).items() if k != "ref"}, step.get("locator")
        p = self.page
        warn = [f"used screen coordinates {loc['x']},{loc['y']}: no unique locator"] if loc and loc["by"] == "xy" else []
        try:
            if tool == "assert_text":
                want = " ".join(args["text"].split()).lower()
                for _ in range(6):
                    if want in " ".join(p.locator("body").inner_text().split()).lower():
                        return ActionResult(True, f'text "{args["text"]}" is on the page')
                    time.sleep(0.5)
                return ActionResult(False, f'text "{args["text"]}" not found on page "{p.title()}"')
            if tool == "assert_visible":
                if loc["by"] == "xy":
                    return ActionResult(False, "element has no unique locator to check", loc, warnings=warn)
                el = self._loc(loc)
                for _ in range(6):
                    if el.count() and el.first.is_visible():
                        return ActionResult(True, "visible", loc)
                    time.sleep(0.5)
                return ActionResult(False, f"not visible: {loc}", loc)
            if tool == "wait":
                time.sleep(args["seconds"])
                return ActionResult(True, f"waited {args['seconds']}s")
            if tool == "back":
                p.go_back()
            elif tool == "scroll":
                p.mouse.wheel(0, 700 if args["direction"] == "down" else -700)
            elif loc and loc["by"] == "xy":
                p.mouse.click(loc["x"], loc["y"])
                if tool == "type":
                    p.keyboard.press("Control+A")
                    p.keyboard.type(fill(args["text"]))
                elif tool == "select":
                    return ActionResult(False, "cannot select by coordinates", loc, warnings=warn)
            else:
                el = self._loc(loc)
                if el.count() == 0:
                    return ActionResult(False, f"element not found: {loc}", loc)
                el = el.first
                if tool == "tap":
                    el.click(timeout=5000)
                elif tool == "type":
                    el.fill(fill(args["text"]), timeout=5000)
                elif tool == "select":
                    try:
                        el.select_option(label=args["option"], timeout=5000)
                    except PwError:
                        el.select_option(value=args["option"], timeout=5000)
            self._settle()
        except (PwError, ValueError) as ex:
            return ActionResult(False, str(ex).splitlines()[0][:200], loc, warnings=warn)
        if self.left:
            return ActionResult(False, "tried to leave the site", loc, stop=f"navigation to {self.left} blocked: outside {self.host}")
        return ActionResult(True, "done", loc, warnings=warn)

    def close(self):
        for f in (self.browser.close, self.pw.stop):
            try:
                f()
            except Exception:
                pass
