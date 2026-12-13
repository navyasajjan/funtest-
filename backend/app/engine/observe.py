"""One way to look at a screen and act on it, for every kind of app (PLAN-AI step 1).

An Observation is what a person sees: a title, some text, and the elements they could press right now (on a website,
elements covered by a pop-up are left out). A connector turns a web page or an Android screen into one, and presses
an element by its id. The onboarding agent, the AI and the "ask a person" prompt all work on this one shape.
"""
import hashlib
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page

from app.engine.web.urls import template


@dataclass
class Element:
    id: str
    role: str           # button | link | choice | tab | input
    name: str
    enabled: bool = True
    in_overlay: bool = True   # inside a pop-up, banner or dialog (always true on Android: no way to tell)
    checked: bool = False
    bounds: list[int] | None = None  # [x, y, w, h] in screenshot pixels
    in_nav: bool = False             # in a header, navigation bar or tab bar
    locator: dict[str, Any] = field(default_factory=dict)  # how a test would find it again


@dataclass
class Observation:
    platform: str
    fingerprint: str    # the kind of screen: stable across runs
    signature: str      # exact content: changes when anything visible changes
    title: str
    elements: list[Element]
    texts: list[str] = field(default_factory=list)
    screenshot: bytes | None = None
    key: str = ""       # the screen as the app model names it: page template (web) or screen fingerprint (Android)
    url: str = ""

    def by_id(self, el_id: str) -> Element | None:
        return next((e for e in self.elements if e.id == el_id), None)

    def by_name(self, name: str) -> Element | None:
        low = name.strip().lower()
        return next((e for e in self.elements if e.enabled and e.name.strip().lower() == low), None)

    def describe(self) -> str:
        """For the AI and for people: one line per element."""
        lines = [f"Screen: {self.title or '(no title)'}"]
        lines += [f"Text: {t}" for t in self.texts[:15]]
        lines += [f"{e.id} [{e.role}] {e.name}" + ("" if e.enabled else " (greyed out)") + (" (in a pop-up)" if e.in_overlay and self.platform == "web" else "")
                  + (" (ticked)" if e.checked else "") for e in self.elements[:60]]
        return "\n".join(lines)


class Connector(Protocol):
    platform: str

    def observe(self, screenshot: bool = False) -> Observation: ...
    def act(self, element_id: str) -> None: ...
    def back(self) -> None: ...
    def restart(self) -> None: ...


def _sha(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:12]


OBSERVE_JS = r"""
() => {
  const vis = (e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
    return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0.05; };
  const onTop = (e) => { const r = e.getBoundingClientRect();
    const x = Math.min(Math.max(r.left + r.width / 2, 0), innerWidth - 1), y = Math.min(Math.max(r.top + r.height / 2, 0), innerHeight - 1);
    if (r.bottom < 0 || r.top > innerHeight) return true;   // off screen: not covered, just scrolled away
    const hit = document.elementFromPoint(x, y); return !!hit && (hit === e || e.contains(hit) || hit.contains(e)); };
  const overlay = (e) => { for (let p = e; p && p !== document.body; p = p.parentElement) {
      if (p.matches('[role=dialog],[aria-modal=true],dialog')) return true;
      const pos = getComputedStyle(p).position;
      if ((pos === 'fixed' || pos === 'sticky') && !p.matches('header,nav,[role=banner],[role=navigation]')) return true; }
    return false; };
  const role = (e) => { const r = e.getAttribute('role'); const t = (e.type || '').toLowerCase();
    if (r === 'checkbox' || r === 'radio' || r === 'option' || t === 'checkbox' || t === 'radio') return 'choice';
    if (r === 'tab') return 'tab';
    if (e.tagName === 'A') return 'link';
    if (e.tagName === 'INPUT' && !['button', 'submit'].includes(t) || e.tagName === 'TEXTAREA') return 'input';
    return 'button'; };
  // a checkbox's value is a form value ("on"), not words a person sees
  // icon-only controls: the words are in an svg <title>, a labelledby element, or the class name ("menu-toggle")
  const iconName = (e) => e.querySelector('svg title')?.textContent || (e.getAttribute('aria-labelledby') &&
      document.getElementById(e.getAttribute('aria-labelledby'))?.innerText) || '';
  const classWords = (e) => (typeof e.className === 'string' ? e.className : '').split(/\s+/)
      .filter(c => c.length > 2 && !/\d{2,}|^(css|sc|jsx|_)/i.test(c)).slice(0, 2).join(' ').replace(/[-_]+/g, ' ');
  const name = (e) => (e.getAttribute('aria-label') || e.innerText || e.querySelector('img[alt]')?.alt || e.title
                       || (role(e) === 'choice' ? '' : e.value) || e.placeholder || iconName(e) || '').replace(/\s+/g, ' ').trim().slice(0, 80);
  const sel = 'button,a[href],[role=button],[role=tab],[role=checkbox],[role=radio],[role=option],[role=menuitem],[role=link],' +
              '[onclick],[tabindex]:not([tabindex="-1"]),input,textarea,select';
  const found = new Set(document.querySelectorAll(sel));
  // clickable divs and spans: the pointer cursor is the only sign (their click handler is not visible from here)
  let scanned = 0;
  for (const e of document.querySelectorAll('div,span,li,img,svg')) {
    if (++scanned > 4000) break;
    if (getComputedStyle(e).cursor === 'pointer' && !(e.parentElement && getComputedStyle(e.parentElement).cursor === 'pointer')
        && !e.closest(sel)) found.add(e);
  }
  const out = []; let n = 0;
  for (const e of found) {
    if (out.length >= 200) break;
    if ((e.type || '') === 'hidden' || !vis(e) || !onTop(e)) continue;
    const r = role(e);
    let nm = name(e);
    if (!nm && r !== 'input') nm = classWords(e);
    if (!nm && r === 'choice') {  // a bare checkbox: its words sit beside it, in its label or its row
      const near = e.labels?.[0] || e.closest('label') || e.parentElement;
      nm = (near?.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 80);
    }
    if (!nm && r !== 'input') continue;
    const id = 'e' + (++n); e.setAttribute('data-ft-el', id);
    const b = e.getBoundingClientRect();
    out.push({id, role: r, name: nm, enabled: !e.disabled && e.getAttribute('aria-disabled') !== 'true',
              in_overlay: overlay(e), checked: e.checked === true || e.getAttribute('aria-checked') === 'true',
              bounds: [Math.round(b.left), Math.round(b.top), Math.round(b.width), Math.round(b.height)],
              in_nav: !!e.closest('nav,header,[role=navigation],[role=tablist],[role=menubar]'),
              locator: {testid: e.getAttribute('data-testid') || e.getAttribute('data-test') || null,
                        role: ['link', 'tab'].includes(r) ? r : (r === 'input' ? 'searchbox' : 'button'), name: nm,
                        css: e.id ? '#' + CSS.escape(e.id) : null}});
  }
  const texts = (document.body.innerText || '').split('\n').map(t => t.trim()).filter(t => t.length > 1).slice(0, 40);
  const title = document.querySelector('h1,h2')?.innerText?.trim() || document.title || '';
  return {elements: out, texts, title: title.slice(0, 120)};
}
"""


class WebConnector:
    platform = "web"

    def __init__(self, page: Page, start_url: str | None = None):
        self.page = page
        self.start_url = start_url

    def observe(self, screenshot: bool = False) -> Observation:
        page = self.page
        page.evaluate("() => document.querySelectorAll('[data-ft-el]').forEach(e => e.removeAttribute('data-ft-el'))")
        raw: dict[str, Any] = page.evaluate(OBSERVE_JS)
        els = [Element(**e) for e in raw["elements"]]
        pop = sorted(f"{e.role}:{e.name}" for e in els if e.in_overlay)
        # a page's kind is its address pattern plus what any pop-up offers: page content may change every visit
        fp = _sha("web", template(page.url), *pop)
        sig = _sha(page.url, raw["title"], *raw["texts"], *(f"{e.name}{e.enabled}{e.checked}" for e in els))
        shot = None
        if screenshot:
            try:
                shot = page.screenshot(type="jpeg", quality=60)
            except PlaywrightError:
                shot = None
        return Observation("web", fp, sig, raw["title"], els, raw["texts"], shot, key=template(page.url), url=page.url)

    def act(self, element_id: str) -> None:
        self.page.locator(f'[data-ft-el="{element_id}"]').first.click(timeout=5_000)
        self.page.wait_for_timeout(600)
        try:
            self.page.wait_for_load_state("networkidle", timeout=3_000)
        except PlaywrightError:
            pass

    def back(self) -> None:
        try:
            self.page.go_back(wait_until="domcontentloaded", timeout=10_000)
        except PlaywrightError:
            pass
        self.page.wait_for_timeout(400)

    def restart(self) -> None:
        self.page.goto(self.start_url or self.page.url, wait_until="domcontentloaded", timeout=30_000)
        try:
            self.page.wait_for_load_state("networkidle", timeout=3_000)
        except PlaywrightError:
            pass


class AndroidConnector:
    platform = "android"

    def __init__(self, drv: Any):  # an android.engine.Driver
        self.drv = drv
        self._controls: dict[str, Any] = {}

    def observe(self, screenshot: bool = False) -> Observation:
        scr = self.drv.look()
        self._controls = {f"a{i}": c for i, c in enumerate(scr.controls, start=1)}
        els = [Element(i, "input" if c.role == "input" else ("tab" if c.role == "tab" else "button"), c.name,
                       bounds=[c.bounds[0], c.bounds[1], c.bounds[2] - c.bounds[0], c.bounds[3] - c.bounds[1]],
                       in_nav=c.role == "tab", locator=c.locator) for i, c in self._controls.items()]
        els += [Element(f"d{i}", "button", n, enabled=False) for i, n in enumerate(scr.disabled, start=1)]
        shot = None
        if screenshot:
            with tempfile.TemporaryDirectory() as d:
                p = Path(d) / "s.png"
                self.drv.dev.screenshot(p)
                shot = p.read_bytes()
        # another app in front (a system dialog) is its own kind of screen
        fp = scr.fingerprint if scr.package == self.drv.package else _sha("other-app", scr.package)
        return Observation("android", fp, scr.signature, scr.title, els, scr.texts, shot, key=fp, url=f"app://{scr.package}")

    def act(self, element_id: str) -> None:
        self.drv.tap(self._controls[element_id])

    def back(self) -> None:
        self.drv.back()

    def restart(self) -> None:
        self.drv.fresh_start()
