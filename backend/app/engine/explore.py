"""Exploring by pressing, one step at a time, for any app behind a Connector (web page or Android screen).

Each step: observe → understand + choose (one AI call, or the level rules when AI is off) → check the choice is a real,
allowed element → press → observe again → decide what happened → record it. `max_steps` is the budget: every chosen
step counts, including one that is rejected (an id not on the screen, a never-press word), so a confused AI can't spin.
Nothing is cached per kind of screen: one screen often needs several different presses.

Replay follows the actions of an earlier exploration in order (taps by element name, backs, restarts) with zero AI
calls, and checks each lands on the same screen as before.
"""
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.engine.levels import classify
from app.engine.observe import Connector, Element, Observation
from app.engine.web.crawl import blocked_word

Record = Callable[[dict[str, Any]], None]

FORM_ROLES = ("input",)  # typing is not exploring: forms are tested by their own cases


@dataclass
class Explored:
    steps: int = 0            # chosen steps (AI calls when AI is on), the budget's unit
    pressed: int = 0
    rejected: int = 0
    screens: dict[str, str] = field(default_factory=dict)        # screen key → title
    links: set[tuple[str, str, str]] = field(default_factory=set)  # (from key, element name, to key)
    stopped_by: str = "done"  # done | steps | aborted


def describe(obs: Observation, options: list[Element]) -> str:
    """The screen for the AI: title, some text, and the elements that may be pressed, with their boxes."""
    lines = [f"Screen: {obs.title or '(no title)'}" + (f"  ({obs.url})" if obs.url else "")]
    lines += [f"Text: {t}" for t in obs.texts[:12]]
    for e in options[:80]:
        where = f" at {e.bounds}" if e.bounds else ""
        flags = (" [in navigation]" if e.in_nav else "") + (" [in a pop-up]" if e.in_overlay and obs.platform == "web" else "")
        lines.append(f"{e.id} [{e.role}] {e.name}{where}{flags}")
    return "\n".join(lines)


def rule_level(e: Element) -> int:
    return classify(e.role if e.role in ("tab", "card", "search") else "button", e.name, main=e.in_nav)


def rule_choice(options: list[Element]) -> tuple[Element, int, str]:
    """AI off: main navigation first (tabs, header and bar items), then menus/settings, then content; page order within."""
    best = min(options, key=lambda e: (rule_level(e), not e.in_nav, e.role != "tab"))
    lvl = rule_level(best)
    where = "in the navigation" if best.in_nav else ("a tab" if best.role == "tab" else "on the page")
    return best, lvl, f"Level {lvl}: {where}, not pressed yet on this screen"


def explore(conn: Connector, *, max_steps: int, never_click: list[str], record: Record, ai: Any = None,
            shots: Path, should_stop: Callable[[], bool] = lambda: False, log: Callable[[str], None] = lambda s: None,
            same_site: Callable[[Observation], bool] = lambda o: True,
            problem: Callable[[], str] = lambda: "") -> Explored:
    """problem: after each press, a crash or similar ('' when fine); the app is then restarted."""
    shots.mkdir(parents=True, exist_ok=True)
    res = Explored()
    tried: dict[str, set[str]] = {}   # screen key → element names already pressed (or refused) there
    reveals: dict[tuple[str, str], set[str]] = {}  # a menu button → what it showed: pressed again while that has untried items
    opens: dict[str, str] = {}        # element name → the screen it opened: a header or menu item repeated on every screen
                                      # is pressed once per run, not once per screen
    moves = 0                         # backs and restarts, so a dead end can't loop forever
    restarted = False
    obs = conn.observe(screenshot=True)
    before_shot = _save(obs, shots, "start")
    res.screens[obs.key] = obs.title

    while True:
        if should_stop():
            res.stopped_by = "aborted"
            break
        if res.steps >= max_steps:
            res.stopped_by = "steps"
            break
        done = tried.setdefault(obs.key, set())
        visible = {e.name for e in obs.elements}
        known = done | set(opens)
        options = [e for e in obs.elements if e.enabled and e.name and e.role not in FORM_ROLES and e.name not in known
                   and _worth_reopening(_reveals(reveals, e.name, obs.key), known, visible)]
        if not options:
            if moves >= max_steps or restarted:  # a fresh start has nothing left either: the app is explored
                break
            moves += 1
            kind = "back" if moves % 3 else "restart"  # Back is cheap; now and then start over to reach other branches
            (conn.back if kind == "back" else conn.restart)()
            after = conn.observe(screenshot=True)
            shot = _save(after, shots, f"m{moves}")
            record({"kind": kind, "from_screen": obs.key, "to_screen": after.key, "url": after.url, "chosen_by": "rule",
                    "reason": "Nothing left to press on this screen", "before_shot": before_shot, "after_shot": shot})
            restarted = kind == "restart"
            obs, before_shot = after, shot
            res.screens.setdefault(obs.key, obs.title)
            continue

        res.steps += 1
        restarted = False
        understanding: dict[str, Any] | None = None
        if ai is not None and getattr(ai, "on", False):
            pick = ai.next_step(describe(obs, options), sorted(done), obs.screenshot)
            if pick is None:  # no answer (error, refusal): fall back to the rules for this step
                el, lvl, reason = rule_choice(options)
                chosen_by = "rule"
            else:
                understanding = pick.model_dump(exclude={"element", "reason"})
                chosen_by, lvl, reason = "ai", pick.level, pick.reason
                el = next((e for e in options if e.id == pick.element), None)
                if el is None:
                    res.rejected += 1
                    what = "chose nothing" if pick.element is None else f"chose “{pick.element}”, which is not on this screen"
                    record({"kind": "tap", "from_screen": obs.key, "to_screen": obs.key, "url": obs.url, "level": lvl,
                            "chosen_by": "ai", "reason": f"Rejected: the AI {what}. {reason}"[:500], "status": "blocked",
                            "understanding": understanding, "verdict": {"rejected": True}})
                    if pick.element is None:
                        done.update(e.name for e in options)  # the AI says nothing useful is left here
                    continue
        else:
            el, lvl, reason = rule_choice(options)
            chosen_by = "rule"
        done.add(el.name)
        word = blocked_word(el.name, never_click)
        element = {"name": el.name, "role": el.role, "bounds": el.bounds, "locator": el.locator,
                   "properties": {"in_nav": el.in_nav, "in_popup": el.in_overlay and obs.platform == "web"}}
        if word:
            res.rejected += 1
            record({"kind": "tap", "from_screen": obs.key, "to_screen": obs.key, "url": obs.url, "level": lvl, "element": element,
                    "chosen_by": chosen_by, "reason": f"Not pressed: never-press word “{word}”", "status": "blocked",
                    "understanding": understanding})
            continue

        t0 = time.monotonic()
        try:
            conn.act(el.id)
            error = None
        except Exception as e:  # the press itself failed (covered, detached): recorded, exploring goes on
            error = str(e).splitlines()[0][:200]
        after = conn.observe(screenshot=True)
        shot = _save(after, shots, f"s{res.steps}")
        res.pressed += 1
        left = not same_site(after)
        crash = problem()
        if crash:
            status, what = "failed", crash.splitlines()[0][:200]
        elif error:
            status, what = "failed", f"The press did not work: {error}"
        elif left:
            status, what = "interacted", "It opened another site or app"
        elif after.key != obs.key:
            status, what = "navigation_verified", f"It opened “{after.title or after.key}”"
            res.links.add((obs.key, el.name, after.key))
            opens.setdefault(el.name, after.key)
        elif after.signature != obs.signature:
            status, what = "interacted", "The screen changed"
            shown = {e.name for e in after.elements if e.enabled and e.name} - {e.name for e in obs.elements}
            stays = any(e.name == el.name for e in after.elements)  # a toggle that renames itself is not a menu button
            if shown and stays:  # it opened a menu or panel: may be needed again to reach those items after coming back
                reveals[(obs.key, el.name)] = shown
                done.discard(el.name)
                what = f"It showed {len(shown)} more: " + ", ".join(sorted(shown)[:5])
        else:
            status, what = "failed", "Nothing visible changed"
        record({"kind": "tap", "from_screen": obs.key, "to_screen": after.key, "url": after.url, "level": lvl,
                "element": element, "chosen_by": chosen_by, "reason": reason, "status": status,
                "understanding": understanding, "before_shot": before_shot, "after_shot": shot,
                "duration_ms": int((time.monotonic() - t0) * 1000),
                "verdict": {"what": what, "screen_changed": after.key != obs.key, "content_changed": after.signature != obs.signature,
                            "left": left}})
        log(f"{chosen_by.upper():<4} press “{el.name}” → {what}")
        if crash:
            conn.restart()
            after = conn.observe(screenshot=True)
            shot = _save(after, shots, f"s{res.steps}c")
            record({"kind": "restart", "from_screen": None, "to_screen": after.key, "url": after.url, "chosen_by": "rule",
                    "reason": "Started again after the problem above", "after_shot": shot})
        elif left:  # never explore someone else's site or app: come straight back
            conn.back()
            after = conn.observe(screenshot=True)
            shot = _save(after, shots, f"s{res.steps}b")
            record({"kind": "back", "from_screen": None, "to_screen": after.key, "url": after.url, "chosen_by": "rule",
                    "reason": "Left the app: back to it", "after_shot": shot})
        obs, before_shot = after, shot
        res.screens.setdefault(obs.key, obs.title)
    return res


def replay(conn: Connector, actions: list[dict[str, Any]], *, record: Record, shots: Path,
           should_stop: Callable[[], bool] = lambda: False, log: Callable[[str], None] = lambda s: None) -> dict[str, int]:
    """Follow recorded actions again, with no AI: same presses in the same order, each checked against where it led."""
    shots.mkdir(parents=True, exist_ok=True)
    counts = {"same": 0, "different": 0, "not_found": 0}
    conn.restart()
    obs = conn.observe(screenshot=True)
    before_shot = _save(obs, shots, "start")
    for n, a in enumerate(actions, start=1):
        if should_stop():
            break
        kind = a["kind"]
        if kind in ("back", "restart"):
            (conn.back if kind == "back" else conn.restart)()
            after = conn.observe(screenshot=True)
            shot = _save(after, shots, f"r{n}")
            record({"kind": kind, "from_screen": obs.key, "to_screen": after.key, "url": after.url, "chosen_by": "replay",
                    "reason": f"Replay of step {a['seq']}", "before_shot": before_shot, "after_shot": shot})
            obs, before_shot = after, shot
            continue
        name = (a.get("element") or {}).get("name", "")
        el = obs.by_name(name)
        element = {**(a.get("element") or {}), "bounds": el.bounds if el else None}
        if el is None:
            counts["not_found"] += 1
            record({"kind": kind, "from_screen": obs.key, "to_screen": obs.key, "url": obs.url, "element": element,
                    "chosen_by": "replay", "status": "not_found", "before_shot": before_shot,
                    "reason": f"Replay of step {a['seq']}: “{name}” is not on this screen any more"})
            log(f"REPLAY “{name}” not found")
            continue
        conn.act(el.id)
        after = conn.observe(screenshot=True)
        shot = _save(after, shots, f"r{n}")
        same = after.key == a.get("to_screen")
        counts["same" if same else "different"] += 1
        status = ("navigation_verified" if after.key != obs.key else "interacted") if same else "failed"
        record({"kind": kind, "from_screen": obs.key, "to_screen": after.key, "url": after.url, "element": element,
                "level": a.get("level"), "chosen_by": "replay", "status": status, "before_shot": before_shot, "after_shot": shot,
                "reason": f"Replay of step {a['seq']}" + ("" if same else f": went to {after.key} instead of {a.get('to_screen')}"),
                "verdict": {"same_as_recorded": same, "expected_screen": a.get("to_screen")}})
        log(f"REPLAY “{name}” → {'same screen as recorded' if same else 'a different screen'}")
        obs, before_shot = after, shot
    return counts


def _reveals(reveals: dict[tuple[str, str], set[str]], name: str, key: str) -> set[str] | None:
    """What this menu button showed, here or on any screen (a header menu is the same menu everywhere)."""
    if (key, name) in reveals:
        return reveals[(key, name)]
    seen = [v for (k, n), v in reveals.items() if n == name]
    return set().union(*seen) if seen else None


def _worth_reopening(shown: set[str] | None, done: set[str], visible: set[str]) -> bool:
    """A plain control: yes. A menu button: only while what it shows is hidden now and still has untried items."""
    if shown is None:
        return True
    return not (shown & visible) and bool(shown - done)


def _save(obs: Observation, shots: Path, name: str) -> str | None:
    if not obs.screenshot:
        return None
    ext = "png" if obs.screenshot[:4] == b"\x89PNG" else "jpg"
    p = shots / f"{re.sub(r'[^a-z0-9]+', '-', name.lower())}.{ext}"
    p.write_bytes(obs.screenshot)
    return str(p)
