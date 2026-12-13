"""The optional AI layer (PLAN Phase 6). Off unless the project turns it on; fixed rules still decide PASS/FAIL.

- propose_cases: the model reads the app map (titles, headings, control names; never page text from login pages, never
  passwords or codes) and proposes extra tests in the engine's own step format. Every proposal is schema-checked,
  must stay on the app's site, and gets a trial run: a proposal whose steps don't exist on the page is dropped.
- second_look: with ai_mode "screens", a PASS on a weak expectation gets a look at its last screenshot. Only a clear
  "no" turns it into INCONCLUSIVE; the AI can never turn anything into a PASS.
- Budget: every call is priced from its token usage; once the run's cap is spent, no more calls.
- Additive only: missing credentials, a refusal or an API error means "no AI help this run", never a failed run.
"""
import base64
import json
import logging
from collections.abc import Callable
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field, ValidationError

from app.core.config import get_settings
from app.testcases.schemas import Expected, Step

log = logging.getLogger(__name__)

GROQ_URL = "https://api.groq.com/openai/v1"
USD_PER_M_IN, USD_PER_M_OUT = 0.11, 0.34  # shortcut: rough Groq price, not checked for qwen3.8-27b; set from console.groq.com pricing

SYSTEM = """You help test websites. You get a map of a site that an automated explorer built, and you write extra
functional tests a careful human tester would add: realistic user journeys across pages, and checks the explorer's
one-click tests miss. Use only pages, links, buttons, tabs and search boxes that appear in the map, named exactly as
in the map. Never write tests that log out, delete, buy, pay, subscribe or change account data. Keep each test short
(2-6 steps) and give it one clear expectation."""

STEP_HELP = """Steps (JSON): {"do":"goto","url":<an address from the map>} | {"do":"click","target":<locator>} |
{"do":"fill","target":<locator>,"value":"text"} | {"do":"press","target":<locator>,"key":"Enter"}.
A locator is {"role":"link"|"button"|"tab"|"searchbox","name":<exact name from the map>}.
The first step is always a goto. Expected: any of status_ok (bool), url_template (e.g. "/products/{n}"),
dom_changes (bool), text_contains (text that must appear)."""


class AiCase(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    why: str = Field(max_length=300, description="What this catches that one-click tests don't")
    steps: list[Step] = Field(min_length=1, max_length=8)
    expected: Expected


class AiPlan(BaseModel):
    cases: list[AiCase] = Field(max_length=10)


class Verdict(BaseModel):
    worked: Literal["yes", "no", "unsure"]
    reason: str = Field(max_length=300)


ONBOARD_SYSTEM = """You help an automated tester get into an app, the way a careful person would. You see one screen
(a screenshot and the list of elements that can be pressed, each with an id) and a goal. Say what kind of screen it is
and, if something stands in the way of the goal, which ONE element to press next. Use only an id from the list.
Prefer closing or skipping offers and ads, accepting cookie or consent notices, picking any one language or
preference, confirming an age gate, and skipping intro pages. Never press anything that pays, buys, subscribes, starts
a trial, deletes, logs out, signs in with another service (Google, Facebook, Apple) or shares data."""

FEATURE_SYSTEM = """You name the features of an app from a map of its screens. Give each screen one short feature
name a product person would use (for example: Home, Search, Player, Show details, Profile, Settings, Plans, Login,
Help, Downloads, Watchlist, Cart, Checkout). Reuse the same name for screens of the same feature."""

ScreenKind = Literal["popup", "consent", "language", "intro", "age_gate", "login", "app", "blocked", "other"]


class Advice(BaseModel):
    kind: ScreenKind = Field(description="popup/consent/language/intro/age_gate: something to get past; login: a sign-in "
                                         "screen; app: the app itself, nothing to get past; blocked: no way forward")
    element: str | None = Field(None, description="the id of the one element to press next, or null")
    reason: str = Field(max_length=300)


EXPLORE_SYSTEM = """You explore an app the way a careful human tester maps it, one press at a time. You see one screen (a
screenshot and the numbered list of elements that can be pressed, with their boxes) and what was already pressed.
First say what the screen is and how it is laid out. Then pick the ONE element to press next, from the list, by this
order: main navigation (top bar, bottom tab bar, side menu, menu toggle, search, account) before menus, settings,
categories and filters, before content cards and banners, before deep features (player controls, forms). Never repeat
an element already pressed on this kind of screen. Never press anything that pays, buys, subscribes, deletes, logs
out or shares. If nothing useful is left on this screen, answer element null."""

Region = Literal["top_bar", "bottom_bar", "side_menu", "menu", "tabs", "search", "content", "banner", "card_list",
                 "player", "form", "dialog", "footer", "other"]


class ScreenRegion(BaseModel):
    kind: Region
    elements: list[str] = Field(default_factory=list, max_length=60, description="ids of the elements in this region")


class NextStep(BaseModel):
    app_type: str = Field(max_length=60, description="e.g. video streaming, shop, news, banking")
    screen_kind: str = Field(max_length=60, description="e.g. home, search, details, player, settings, login")
    summary: str = Field(max_length=300, description="what this screen is for, in one sentence")
    regions: list[ScreenRegion] = Field(default_factory=list, max_length=12)
    element: str | None = Field(None, description="the id of the one element to press next, or null")
    level: int = Field(2, ge=1, le=4, description="1 main navigation, 2 menus/settings/categories, 3 content, 4 deep features")
    reason: str = Field(max_length=300)


class ScreenLabel(BaseModel):
    screen: str = Field(description="the screen key from the map")
    feature: str = Field(min_length=2, max_length=40)


class Labels(BaseModel):
    labels: list[ScreenLabel] = Field(max_length=200)


class Budget:
    def __init__(self, usd: float):
        self.usd, self.spent = usd, 0.0

    def charge(self, usage: dict[str, Any]) -> None:
        self.spent += (usage.get("prompt_tokens") or 0) * USD_PER_M_IN / 1e6 + (usage.get("completion_tokens") or 0) * USD_PER_M_OUT / 1e6

    @property
    def left(self) -> bool:
        return self.spent < self.usd


def default_client() -> Any:
    """None without a key, which turns AI off for the run."""
    key = get_settings().groq_api_key
    return httpx.Client(base_url=GROQ_URL, headers={"Authorization": f"Bearer {key}"}, timeout=90) if key else None


def image(screenshot: bytes) -> dict[str, Any]:
    kind = "image/png" if screenshot[:4] == b"\x89PNG" else "image/jpeg"
    return {"type": "image_url", "image_url": {"url": f"data:{kind};base64,{base64.b64encode(screenshot).decode()}"}}


class Ai:
    def __init__(self, mode: str, budget_usd: float, scrub: Callable[[str], str], note: Callable[[str], None],
                 client_factory: Callable[[], Any] = default_client):
        self.mode, self.budget, self.scrub, self.note = mode, Budget(budget_usd), scrub, note
        self._factory, self._client, self.off_reason = client_factory, None, None

    @property
    def on(self) -> bool:
        return self.mode != "off" and self.off_reason is None

    def _call(self, content: list[dict[str, Any]], schema: type[BaseModel], system: str = SYSTEM,
              budgeted: bool = True) -> Any:
        """budgeted=False: no spending cap (exploring is limited by its step budget instead)."""
        if not self.on:
            return None
        if budgeted and not self.budget.left:
            self.off_reason = f"the AI budget for this run (${self.budget.usd:.2f}) is spent"
            self.note(f"AI stopped: {self.off_reason}")
            return None
        self._client = self._client or self._factory()
        if self._client is None:
            return self._no_key()
        # text-only requests go as a plain string: some Groq models reject a list of parts without images
        user: Any = content if any(c["type"] != "text" for c in content) else "\n\n".join(c["text"] for c in content)
        try:
            r = self._client.post("/chat/completions", json={
                "model": get_settings().groq_model, "max_completion_tokens": 8000, "temperature": 0.2,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "response_format": {"type": "json_schema",
                                    "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()}}})
            r.raise_for_status()
            data = r.json()
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (401, 403):
                return self._no_key()
            self.note(f"AI call skipped: HTTP {e.response.status_code}")  # rate limit, overload, bad request
            return None
        except httpx.HTTPError as e:  # connection or timeout: skip AI, keep testing
            self.note(f"AI call skipped: {type(e).__name__}")
            return None
        self.budget.charge(data.get("usage") or {})
        try:
            return schema.model_validate_json(data["choices"][0]["message"]["content"] or "")
        except (KeyError, IndexError, ValidationError):
            self.note("The AI answer did not fit the expected shape; continuing without it.")
            return None

    def _no_key(self) -> None:
        self.off_reason = "no working Groq API key (set GROQ_API_KEY in backend/.env)"
        self.note(f"AI off for this run: {self.off_reason}")
        return None

    def propose_cases(self, app_map: str, existing: list[str]) -> list[AiCase]:
        text = (f"{STEP_HELP}\n\nSite map:\n{self.scrub(app_map)}\n\nTests that already exist (don't repeat them):\n"
                + "\n".join(f"- {self.scrub(t)}" for t in existing[:200]) + "\n\nPropose up to 8 new tests.")
        plan = self._call([{"type": "text", "text": text}], AiPlan)
        return list(plan.cases) if plan else []

    def second_look(self, title: str, expected: dict[str, Any], screenshot: bytes) -> Verdict | None:
        if self.mode != "screens":
            return None
        content = [
            image(screenshot),
            {"type": "text", "text": self.scrub(
                f"An automated check passed this test: “{title}” (expectation: {json.dumps(expected)}). The image is "
                "the screen after the last step. Does the screen show the feature actually worked? Answer no only if "
                "it clearly did not (an error, an empty or broken view, the wrong page); otherwise yes or unsure.")},
        ]
        return self._call(content, Verdict)


    def understand(self, screen: str, goal: str, screenshot: bytes | None) -> Advice | None:
        """One screen that rules and learned steps could not get past. The answer is a suggestion: the caller checks the
        element exists, is not a never-press word, and that pressing it changes the screen."""
        content: list[dict[str, Any]] = []
        if screenshot:
            content.append(image(screenshot))
        content.append({"type": "text", "text": self.scrub(f"Goal: {goal}\n\n{screen}")})
        return self._call(content, Advice, ONBOARD_SYSTEM)

    def next_step(self, screen: str, tried: list[str], screenshot: bytes | None) -> NextStep | None:
        """One exploring step: read the screen and pick the next element. Called once per step; the caller checks the
        pick is a real, allowed element and counts every call against the run's step budget."""
        content: list[dict[str, Any]] = []
        if screenshot and self.mode == "screens":
            content.append(image(screenshot))
        done = "\n".join(f"- {t}" for t in tried[-40:]) or "(nothing yet)"
        content.append({"type": "text", "text": self.scrub(f"{screen}\n\nAlready pressed on this kind of screen:\n{done}")})
        return self._call(content, NextStep, EXPLORE_SYSTEM, budgeted=False)

    def label_screens(self, app_map: str) -> dict[str, str]:
        """screen key → feature name. Names group screens and name tests; they never decide a result."""
        out = self._call([{"type": "text", "text": self.scrub(app_map)}], Labels, FEATURE_SYSTEM)
        return {x.screen: x.feature.strip() for x in out.labels} if out else {}


def describe_map(screens: list[Any], limit: int = 40) -> str:
    """The app map as plain text for the AI: names and structure only, no page body text."""
    out = []
    for s in screens[:limit]:
        f = s.facts
        if any(fm.get("password") for fm in f.get("forms", [])):
            out.append(f"- {s.template}: a login page (not shown to the AI)")
            continue
        links = sorted({f"“{ln['name']}”" for ln in f.get("links", []) if ln.get("name")})[:25]
        buttons = sorted({f"“{b['name']}”" for b in f.get("buttons", []) if b.get("name")})[:20]
        tabs = [f"“{t['name']}”" for t in f.get("tabs", [])][:10]
        out.append(f"- {s.url} (page type {s.template}, status {s.status}) title “{f.get('h1') or f.get('title')}”"
                   + (f"\n  links: {', '.join(links)}" if links else "")
                   + (f"\n  buttons: {', '.join(buttons)}" if buttons else "")
                   + (f"\n  tabs: {', '.join(tabs)}" if tabs else "")
                   + ("\n  has a search box" if f.get("search") else "")
                   + ("\n  has a video player" if f.get("videos") else ""))
    return "\n".join(out)
