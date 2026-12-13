"""Getting into an app: past offers, consent notices, language choices, intro pages and tabs (PLAN-AI steps 2 and 4).

For each screen, cheapest first:
  1. a step learned on an earlier run for this kind of screen (no AI, no guessing);
  2. rules: close/skip a pop-up, confirm it (picking the first choice when its button is greyed out), open a tab;
  3. the AI, only when the project turns it on, only for a screen it has not seen, and only from real elements;
  4. a person, when there is a goal that was not reached, or the AI says there is no way forward.
Every press must visibly change the screen; one that doesn't is never tried again in this run. Words that must never
be pressed (pay, subscribe, delete...) are refused, except when a person picks them. What worked is returned so the
caller can store it: the next run gets in with no AI and no questions.
"""
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from app.engine.observe import Connector, Element, Observation

CLOSE = re.compile(r"^\s*(close|close ad|skip|skip intro|skip ad|not now|maybe later|later|no thanks|no,? thanks|got it|"
                   r"dismiss|×|✕|✖)\s*$", re.I)
GO = re.compile(r"^\s*(save( preferences?)?|continue|done|get started|let'?s go|proceed|ok|okay|accept|accept all|"
                r"accept all cookies|allow all|agree|i agree|start|next)\s*$", re.I)
NEVER = ["pay", "buy", "purchase", "subscribe", "trial", "delete", "remove", "log out", "logout", "sign out",
         "with google", "with facebook", "with apple"]  # also for the AI's picks, whatever the project allows


def tab_pattern(username: str) -> re.Pattern[str]:
    """The login tab that fits this username: "Email" for an address, "Mobile" for a number."""
    by_phone = re.fullmatch(r"\+?[\d\s-]{6,}", username or "") is not None
    what = r"(mobile|phone)( number)?" if by_phone else r"e-?mail( id| address)?"
    return re.compile(rf"^\s*((use|login with|log in with|sign in with|continue with)\s+)?{what}\s*$", re.I)


@dataclass
class Step:
    fingerprint: str
    title: str
    action: str          # tap | arrived
    element_name: str
    source: str          # rule | ai | person


@dataclass
class Helpers:
    learned: dict[str, Step] = field(default_factory=dict)
    ai: object | None = None                                       # engine.ai.Ai
    ask: Callable[[Observation, str], str | None] | None = None    # a person: returns an element id, words, or None
    never_click: list[str] = field(default_factory=list)
    log: Callable[[str], None] = lambda s: None
    used: list[Step] = field(default_factory=list)                 # what worked, for the caller to store


def rule_pick(obs: Observation, bad: set[str], prefer: re.Pattern[str] | None = None, anywhere: bool = False) -> Element | None:
    """Pop-up rules. Without a goal, on a website only elements inside a pop-up count: "Next" or "OK" on the page itself
    is content. With a goal (a login form to reach), a full-page chooser counts too."""
    if prefer is not None:  # a tab such as "Email": first, so a "Continue" for the other tab is never pressed empty
        tab = next((e for e in obs.elements if e.enabled and e.name not in bad and prefer.match(e.name)), None)
        if tab:
            return tab
    # a chooser (pick a language, then Save) blocks the app even when it is a whole page rather than a pop-up
    choices = [e for e in obs.elements if e.role == "choice"]
    confirm = [e for e in obs.elements if GO.match(e.name)]
    chooser = len(choices) >= 2 and bool(confirm) and (any(not e.enabled for e in confirm) or any(c.checked for c in choices))
    pool = [e for e in obs.elements if (e.in_overlay or anywhere or chooser) and e.name not in bad and e.role != "input"]
    live = [e for e in pool if e.enabled]
    for pattern in (CLOSE, GO):
        hit = next((e for e in live if pattern.match(e.name)), None)
        if hit:
            return hit
    if any(GO.match(e.name) for e in pool if not e.enabled):  # e.g. Save stays greyed out until a choice is made
        choices = [e for e in live if e.role == "choice" and not e.checked] or (live if obs.platform == "android" else [])
        if choices:
            return choices[0]
    return None


def get_in(conn: Connector, purpose: str, h: Helpers, goal: Callable[[Observation], bool] | None = None,
           goal_text: str = "reach the app's main screen", prefer: re.Pattern[str] | None = None,
           max_presses: int = 10, patience_s: float = 0.0) -> bool:
    """Press through what stands before the app. With a goal, returns whether it was reached; without one (just
    "get to the app"), returns True when nothing more stands in the way."""
    bad: dict[str, set[str]] = {}
    asked_ai: set[str] = set()
    obs = conn.observe()
    waited_until = time.monotonic() + patience_s
    presses = 0
    while presses < max_presses:
        if goal is not None and goal(obs):
            return True
        tried = bad.setdefault(obs.fingerprint, set())
        known = h.learned.get(obs.fingerprint)
        if known and known.action == "arrived" and goal is None:
            h.used.append(known)
            return True
        pick: tuple[Element, str] | None = None
        if known and known.action == "tap" and known.element_name not in tried:
            el = obs.by_name(known.element_name)
            if el:
                pick = (el, known.source)
        if pick is None:
            el = rule_pick(obs, tried, prefer, anywhere=goal is not None)
            if el:
                pick = (el, "rule")
        if pick is None and time.monotonic() < waited_until:  # pop-ups often appear a few seconds after the page
            time.sleep(0.7)
            obs = conn.observe()
            continue
        stuck = goal is not None
        ai = h.ai
        if pick is None and ai is not None and getattr(ai, "on", False) and obs.fingerprint not in asked_ai:
            asked_ai.add(obs.fingerprint)
            seen = conn.observe(screenshot=True)
            adv = ai.understand(seen.describe(), goal_text, seen.screenshot)  # type: ignore[attr-defined]
            if adv is not None:
                h.log(f"AI: this looks like {adv.kind.replace('_', ' ')}. {adv.reason}")
                if adv.kind == "app" and goal is None:
                    step = Step(obs.fingerprint, obs.title, "arrived", "", "ai")
                    h.used.append(step)
                    h.learned[obs.fingerprint] = step
                    return True
                el = obs.by_id(adv.element) if adv.element else None
                if el and el.enabled and el.name not in tried:  # never-press words are refused below, for every source
                    pick = (el, "ai")
                stuck = stuck or adv.kind == "blocked"
        if pick is None and h.ask is not None and stuck:
            answer = h.ask(conn.observe(screenshot=True), _question(goal_text))
            if answer:
                fresh = conn.observe()  # ids are given out again on every look
                obs = fresh
                el = fresh.by_id(answer) or fresh.by_name(answer)
                if el:
                    pick = (el, "person")
                else:
                    h.log(f"Nothing called “{answer}” is on the screen.")
        if pick is None:
            return goal is None
        el, source = pick
        if source not in ("person",) and _never(el.name, h.never_click):
            tried.add(el.name)
            continue
        before = obs
        try:
            conn.act(el.id)
        except Exception as e:  # covered or gone: try something else
            h.log(f"Could not press “{el.name}”: {str(e).splitlines()[0][:120]}")
            tried.add(el.name)
            obs = conn.observe()
            continue
        presses += 1
        obs = conn.observe()
        if obs.signature == before.signature:
            tried.add(el.name)
            h.log(f"Pressing “{el.name}” changed nothing")
            continue
        tried.add(el.name)  # done here: pressing it again would undo it (a ticked box) or repeat it
        step = Step(before.fingerprint, before.title, "tap", el.name, source)
        h.used.append(step)
        h.learned.setdefault(before.fingerprint, step)
        h.log(f"Got past “{before.title or 'a screen'}” by pressing “{el.name}”" + {"rule": "", "ai": " (AI)", "person": " (you)"}.get(source, ""))
    return goal is None or goal(obs)


def _never(name: str, project_words: list[str]) -> bool:
    """Whole words, as crawl.blocked_word ("pay" blocks "Pay now", not "Display"); kept here to avoid an import cycle."""
    low = name.lower()
    return any(w.strip() and re.search(rf"\b{re.escape(w.strip().lower())}\b", low) for w in [*NEVER, *project_words])


def _question(goal_text: str) -> str:
    return f"I'm stuck trying to {goal_text}. What should I press on this screen?"
