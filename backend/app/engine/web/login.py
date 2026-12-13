"""Log in to a website once, the way a person would, and return the browser session (cookies + storage).

Rules (PLAN §2, S7–S9):
- one attempt per run: a wrong password is reported, never retried, so a real account is never locked out;
- a captcha stops the login with a clear message; it is never bypassed;
- this browser context records no video or trace, and nothing here logs the username, password or code.
"""
import re
import time
from collections.abc import Callable
from typing import Any

from playwright.sync_api import Browser, Locator, Page
from playwright.sync_api import Error as PlaywrightError

from app.engine.observe import WebConnector
from app.engine.onboard import Helpers, get_in, tab_pattern
from app.logins.repo import Login

PASSWORD = "input[type=password]"
USERNAME_IN_FORM = ("form:has(input[type=password]) input:not([type=password]):not([type=hidden]):not([type=checkbox])"
                    ":not([type=radio]):not([type=submit]):not([type=button])")
USERNAME = ("input[type=email], input[autocomplete=username], input[name*=user i], input[name*=email i], input[name*=login i], "
            "input[id*=user i], input[id*=email i]")
OTP = ("input[autocomplete=one-time-code], input[name*=otp i], input[id*=otp i], input[name*=code i], input[id*=code i], "
       "input[name*=token i], input[name*=verif i], input[inputmode=numeric], input[maxlength='1']")
CAPTCHA = ("iframe[src*=recaptcha], iframe[src*=hcaptcha], iframe[src*=turnstile], iframe[title*=captcha i], .g-recaptcha, "
           ".h-captcha, .cf-turnstile, [data-sitekey]")
MASK = f"{PASSWORD}, {OTP}"  # blacked out in every screenshot
SUBMIT = re.compile(r"^\s*(continue|next|log ?in|sign ?in|submit|verify|proceed|confirm|get otp|send otp|send code)\s*$", re.I)
NO_FORM = ("No login form found on the login page. If a pop-up or a tab (like \"Email\") hides it, add the buttons "
           "to press first in the login settings, under \"Before the form, press\".")


class LoginError(RuntimeError):
    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason  # captcha | no_form | rejected | otp_missing | otp_rejected


def _visible(page: Page, selector: str) -> Locator | None:
    loc = page.locator(selector)
    for i in range(min(loc.count(), 10)):
        if loc.nth(i).is_visible():
            return loc.nth(i)
    return None


def _settle(page: Page) -> None:
    try:
        page.wait_for_load_state("networkidle", timeout=5_000)
    except PlaywrightError:
        pass


def _appear(page: Page, selector: str, timeout_s: float = 10) -> Locator | None:
    """Wait for a box to show: apps often fetch the next step instead of loading a new page."""
    end = time.monotonic() + timeout_s
    while True:
        found = _visible(page, selector)
        if found is not None or time.monotonic() > end:
            return found
        page.wait_for_timeout(250)


def _before(page: Page, clicks: list[str], log: Callable[[str], None] | None, wait_s: float = 8) -> None:
    """Press the buttons a person presses before the form shows; one that is not there is skipped."""
    for text in clicks:
        target = None
        end = time.monotonic() + wait_s
        while target is None and time.monotonic() < end:
            for loc in (page.get_by_role("button", name=text, exact=True), page.get_by_text(text, exact=True)):
                target = next((loc.nth(i) for i in range(min(loc.count(), 10)) if loc.nth(i).is_visible()), None)
                if target is not None:
                    break
            else:
                page.wait_for_timeout(250)
        if target is None:
            if log:
                log(f'"{text}" is not on the page, so it was skipped')
            continue
        target.click()
        page.wait_for_timeout(400)


def _first(loc: Locator, enabled: bool = False) -> Locator | None:
    for i in range(min(loc.count(), 10)):
        el = loc.nth(i)
        if el.is_visible() and (not enabled or el.is_enabled()):
            return el
    return None


def _login_box(page: Page, username: str) -> Locator | None:
    if _visible(page, PASSWORD) is not None:
        return _visible(page, PASSWORD)
    if re.fullmatch(r"\+?[\d\s-]{6,}", username):
        return _visible(page, "input[type=tel]") or _visible(page, USERNAME)
    return _visible(page, USERNAME)


def _submit(page: Page, box: Locator) -> None:
    """Press the page's Continue/Verify button like a person; Enter only when there is none (no <form> needed)."""
    buttons = page.get_by_role("button", name=SUBMIT)
    for i in range(min(buttons.count(), 10)):
        b = buttons.nth(i)
        if b.is_visible() and b.is_enabled():
            b.click()
            _settle(page)
            return
    box.press("Enter")
    _settle(page)


def _captcha(page: Page) -> None:
    if page.locator(CAPTCHA).count():
        raise LoginError("captcha", "The login page shows a captcha. It is never bypassed: log in needs a site without one "
                                    "(ask the site team for a test login that skips it).")


def _fill_code(page: Page, box: Locator, code: str) -> None:
    """One box, or one box per digit (auto-advancing or not)."""
    boxes = page.locator(f"{OTP}")
    singles = [boxes.nth(i) for i in range(boxes.count()) if boxes.nth(i).is_visible() and boxes.nth(i).get_attribute("maxlength") == "1"]
    if len(singles) >= len(code):
        for b, ch in zip(singles, code):
            b.fill(ch)
        _submit(page, singles[len(code) - 1])
    else:
        box.fill(code)
        _submit(page, box)


GOAL = "show the sign-in form, where the username, email or mobile number is typed"


def _reach_form(page: Page, login: Login, h: Helpers, patience_s: float) -> bool:
    return get_in(WebConnector(page), "login", h, goal=lambda o: _login_box(page, login.username) is not None,
                  goal_text=GOAL, prefer=tab_pattern(login.username), patience_s=patience_s)


def is_logged_in(browser: Browser, state: dict[str, Any], login: Login, h: Helpers | None = None) -> bool:
    """Open the login page with the session: a site that still asks for a password means the session is gone."""
    ctx = browser.new_context(storage_state=state)
    try:
        page = ctx.new_page()
        page.goto(login.login_url, wait_until="domcontentloaded", timeout=20_000)
        _settle(page)
        if _visible(page, PASSWORD) is not None or _visible(page, USERNAME_IN_FORM) is not None:
            return False
        # the form may sit behind a pop-up or tab: open it the same way; a login box showing up means signed out
        if login.before_clicks:
            _before(page, login.before_clicks, None, wait_s=3)
        h = h or Helpers()
        h.ai = h.ask = None  # a quick check: learned steps and rules only
        pressed = len(h.used)
        reached = _reach_form(page, login, h, patience_s=6)
        return not ((len(h.used) > pressed or login.before_clicks) and reached)
    except PlaywrightError:
        return False
    finally:
        ctx.close()


def log_in(browser: Browser, login: Login, get_code: Callable[[], str | None], log: Callable[[str], None],
           h: Helpers | None = None) -> dict[str, Any]:
    ctx = browser.new_context(viewport={"width": 1280, "height": 800})  # no video, no trace
    try:
        page = ctx.new_page()
        page.set_default_timeout(10_000)
        page.goto(login.login_url, wait_until="domcontentloaded", timeout=20_000)
        _settle(page)
        _captcha(page)
        _before(page, login.before_clicks, log)
        _reach_form(page, login, h or Helpers(log=log), patience_s=15)
        _captcha(page)

        pw = _visible(page, PASSWORD)
        user = (_visible(page, USERNAME_IN_FORM) if pw else
                _login_box(page, login.username) or _visible(page, "input[type=text]"))
        if pw is None:  # two-step login: username first, then a password page or a code
            if user is None:
                raise LoginError("no_form", NO_FORM)
            user.fill(login.username)
            log("Entered the username")
            _submit(page, user)
            _captcha(page)
            _appear(page, f"{PASSWORD}, {OTP}")
            pw, user = _visible(page, PASSWORD), None
            if pw is None and _visible(page, OTP) is None:
                raise LoginError("no_form", "After the username, no password or code box appeared.")
        if pw is not None:
            if not login.password:
                raise LoginError("no_password", "The site asks for a password, but none is saved. Add it in the login settings.")
            if user is not None:
                user.fill(login.username)
            log("Entered the username and password")
            pw.fill(login.password)
            _submit(page, pw)
            _captcha(page)
            _appear(page, OTP, timeout_s=3)

        box = _visible(page, OTP)
        if box is not None and _visible(page, PASSWORD) is None:
            log("The site asks for a one-time code")
            code = get_code()
            if not code:
                raise LoginError("otp_missing", "No one-time code arrived in time, so the login stopped.")
            _fill_code(page, box, code)
            _settle(page)
            end = time.monotonic() + 10  # apps check the code with a fetch, then move on
            while _visible(page, OTP) is not None and time.monotonic() < end:
                page.wait_for_timeout(250)
            if _visible(page, OTP) is not None:
                raise LoginError("otp_rejected", "The site did not accept the one-time code (tried once).")
        elif _visible(page, PASSWORD) is not None:
            raise LoginError("rejected", "The site did not accept the username or password. It was tried once and not "
                                         "again, so the account is not locked. Check the saved login.")
        log("Logged in")
        return ctx.storage_state()
    finally:
        ctx.close()
