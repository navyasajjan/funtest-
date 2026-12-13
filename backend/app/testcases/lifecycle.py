"""How test cases follow the app (PLAN §4). Pure functions: no database, no browser.

After each Discover, every case of the app gets a status:
  new         first seen in this Discover
  active      seen again, steps unchanged
  changed     seen again, but its steps or locators moved (re-run it; it becomes active when stable)
  obsolete    not seen for OBSOLETE_AFTER Discovers in a row (kept for history, never run, never deleted)
  quarantined flipped PASS/FAIL often with no change to the case: runs, but a FAIL counts as INCONCLUSIVE
  disabled    switched off by a person; Discover never switches it back on
Cases a person wrote or edited (source 'user') are never rewritten or retired by Discover.
"""
from dataclasses import dataclass, field
from typing import Any

from app.engine.generate import CaseSpec

OBSOLETE_AFTER = 2       # Discovers in a row without the case
FLAKY_WINDOW = 5         # last N PASS/FAIL results looked at
FLAKY_FLIPS = 3          # this many PASS↔FAIL changes in the window → quarantined
STICKY = ("disabled", "quarantined")  # only a person changes these


@dataclass
class SyncPlan:
    inserts: list[CaseSpec] = field(default_factory=list)
    updates: list[tuple[int, dict[str, Any]]] = field(default_factory=list)  # (case id, columns to set)
    counts: dict[str, int] = field(default_factory=lambda: {"new": 0, "changed": 0, "active": 0, "obsolete": 0, "missing_once": 0})


def plan_sync(existing: list[dict[str, Any]], specs: list[CaseSpec], version: int, retire: bool = True) -> SyncPlan:
    """retire=False for a Discover that looked at part of the app (one level): a case it did not see is only missing."""
    plan = SyncPlan()
    by_key = {c["key"]: c for c in existing}
    seen: set[str] = set()
    for spec in specs:
        seen.add(spec.key)
        old = by_key.get(spec.key)
        if old is None:
            plan.inserts.append(spec)
            plan.counts["new"] += 1
            continue
        cols: dict[str, Any] = {"last_model": version, "blocked_reason": spec.blocked_reason}
        if old["source"] == "user":
            if old["status"] == "obsolete":
                cols["status"] = "active"
            plan.updates.append((old["id"], cols))
            continue
        moved = old["steps"] != spec.steps or old["expected"] != spec.expected
        cols.update(title=spec.title, steps=spec.steps, expected=spec.expected, priority=spec.priority, suites=spec.suites,
                    level=spec.level)
        if moved:
            cols["changed_at"] = "now"
        if old["status"] not in STICKY:
            cols["status"] = "changed" if moved else "active"
            plan.counts[cols["status"]] += 1
        plan.updates.append((old["id"], cols))
    for old in existing:
        if old["key"] in seen or old["source"] == "user" or old["status"] in ("disabled", "obsolete"):
            continue
        if retire and version - old["last_model"] >= OBSOLETE_AFTER:
            plan.updates.append((old["id"], {"status": "obsolete"}))
            plan.counts["obsolete"] += 1
        else:
            plan.counts["missing_once"] += 1
    return plan


def flips(statuses: list[str]) -> int:
    """PASS↔FAIL changes in a sequence; other statuses are ignored."""
    pf = [s for s in statuses if s in ("PASS", "FAIL")]
    return sum(1 for a, b in zip(pf, pf[1:]) if a != b)


def is_flaky(recent_oldest_first: list[str]) -> bool:
    pf = [s for s in recent_oldest_first if s in ("PASS", "FAIL")][-FLAKY_WINDOW:]
    return flips(pf) >= FLAKY_FLIPS
