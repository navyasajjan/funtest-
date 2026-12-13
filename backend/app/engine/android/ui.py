"""Reading an Android screen tree (uiautomator dump or Appium page source) into controls and a screen fingerprint.

Naming and roles follow the earlier funtest engine (droid.py): a control's name is its text, else its description,
else the words inside it, else its resource id; roles are input, tab, card (an item in a list) or button.
"""
import hashlib
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any

LIST_CLASSES = ("RecyclerView", "ListView", "GridView", "ScrollView")
TAB_PARENTS = ("TabLayout", "BottomNavigationView", "NavigationBarView", "TabWidget")
AD_LABEL = re.compile(r"(?i)^(ad|ads|sponsored|advertisement)(\s|$)")  # "Ad", "Ad 1 of 2"; never "Adventure", "Add to list"
AD_CONTROL = re.compile(r"(?i)^ad\b|\b(test ad|ad ?choices|advertisement|sponsored)\b")  # an ad's own buttons
TAB_BAR_SHARE = 0.8  # a row of 3+ buttons below this share of the screen height is a bottom tab bar (Compose has no tab classes)


def _cls(e: ET.Element) -> str:
    return (e.get("class") or e.tag).rsplit(".", 1)[-1]


def _bounds(s: str) -> tuple[int, int, int, int]:
    m = re.match(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]", s or "")
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0, 0)  # type: ignore[return-value]


def _rid(e: ET.Element) -> str:
    return (e.get("resource-id") or "").split("/")[-1]


def _own_texts(e: ET.Element) -> list[str]:
    out: list[str] = []

    def walk(x: ET.Element, top: bool) -> None:
        if not top and x.get("clickable") == "true":
            return  # a nested button's words are not part of the row's name
        if t := (x.get("text") or x.get("content-desc") or "").strip():
            out.append(t)
        for c in x:
            walk(c, False)
    walk(e, True)
    return out


def _name(e: ET.Element) -> str:
    own = (e.get("text") or e.get("content-desc") or "").strip()
    if own:
        return re.sub(r"\s+", " ", own)[:80]
    inner = list(dict.fromkeys(_own_texts(e)))[:2]  # a label and a description often say the same word
    if inner:
        return re.sub(r"\s+", " ", " · ".join(inner))[:80]
    return _rid(e).replace("_", " ").strip()[:80]


@dataclass
class Control:
    role: str
    name: str
    rid: str
    bounds: tuple[int, int, int, int]
    locator: dict[str, Any] = field(default_factory=dict)

    @property
    def center(self) -> tuple[int, int]:
        x1, y1, x2, y2 = self.bounds
        return (x1 + x2) // 2, (y1 + y2) // 2


@dataclass
class AppScreen:
    package: str          # the app in front
    title: str
    controls: list[Control]
    texts: list[str]
    fingerprint: str      # screen type: which ids and roles it holds, not its words
    signature: str        # exact content: changes when anything visible changes
    has_video: bool
    disabled: list[str] = field(default_factory=list)  # greyed-out buttons, e.g. Save until a choice is made
    is_ad: bool = False   # the whole screen is an ad (an ad label, a few buttons, no app tab bar); a banner ad is not
    size: tuple[int, int] = (0, 0)  # width, height of the app's area (for swipes)


def _inside(b: tuple[int, int, int, int], box: tuple[int, int, int, int]) -> bool:
    return box[0] <= b[0] and box[1] <= b[1] and b[2] <= box[2] and b[3] <= box[3]


def read(xml: str, package: str) -> AppScreen:
    root = ET.fromstring(xml.encode("utf-8"))
    parent = {c: p for p in root.iter() for c in p}
    front = next((e.get("package") for e in root.iter() if e.get("package")), "") or ""
    mine = [e for e in root.iter() if e.get("package") == package and e.get("displayed") != "false"]
    controls: list[Control] = []
    selected: set[int] = set()  # controls shown as already chosen (the current tab)
    ad_boxes: list[tuple[int, int, int, int]] = []
    seen: dict[tuple[str, str], int] = {}
    disabled: list[str] = []
    for e in mine:
        if e.get("clickable") == "true" and e.get("enabled") == "false" and _name(e):
            disabled.append(_name(e))
        if e.get("clickable") != "true" or e.get("enabled") == "false":
            continue
        b = _bounds(e.get("bounds", ""))
        if b[2] - b[0] < 4 or b[3] - b[1] < 4:
            continue
        ups, p = [], parent.get(e)
        while p is not None:
            ups.append(p)
            p = parent.get(p)
        box = parent.get(e)
        cls = _cls(e)
        if "EditText" in cls:
            role = "input"
        elif "Tab" in cls or any(any(k in _cls(u) for k in TAB_PARENTS) for u in ups[:3]):
            role = "tab"
        elif box is not None and any(k in _cls(box) for k in LIST_CLASSES) and len(list(box)) >= 3:
            role = "card"
        else:
            role = "button"
        name = _name(e)
        if name and AD_CONTROL.search(name):
            ad_boxes.append(b)  # ads are not the app: never tapped, and their changing words are not the screen's
            continue
        if not name or (role == "tab" and e.get("selected") == "true"):
            continue
        if e.get("selected") == "true":
            selected.add(len(controls))
        n = seen.get((name, _rid(e)), 0)
        seen[(name, _rid(e))] = n + 1
        controls.append(Control(role, name, _rid(e), b, {"rid": _rid(e), "name": name, "nth": n, "role": role}))
    height = max((_bounds(e.get("bounds", ""))[3] for e in mine), default=0)
    rows: dict[tuple[int, int], list[int]] = {}
    for i, c in enumerate(controls):
        if c.role == "button" and c.bounds[1] >= TAB_BAR_SHARE * height:
            rows.setdefault((c.bounds[1], c.bounds[3]), []).append(i)
    tabs_here = False
    for row in rows.values():
        xs = sorted(controls[i].bounds[0::2] for i in row)
        if len(row) >= 3 and all(a[1] <= b[0] for a, b in zip(xs, xs[1:])):  # side by side, not overlapping
            tabs_here = True
            for i in row:
                controls[i].role = controls[i].locator["role"] = "tab"
    controls = [c for i, c in enumerate(controls) if not (c.role == "tab" and i in selected)]
    texts = [t for e in mine if (t := (e.get("text") or "").strip())
             and not any(_inside(_bounds(e.get("bounds", "")), box) for box in ad_boxes)]
    labels = [t for e in mine if (t := (e.get("text") or "").strip())]
    shape = sorted({f"{_cls(e)}#{_rid(e)}" for e in mine if _rid(e)}) + sorted({f"{c.role}:{c.rid}" for c in controls})
    # list items count as one kind: 3 or 30 cards of the same list are the same screen type
    fp = hashlib.sha1("|".join(shape).encode()).hexdigest()[:12]
    sig = hashlib.sha1(("\n".join(texts) + "|" + "|".join(f"{c.name}@{c.bounds}" for c in controls)).encode()).hexdigest()[:16]
    title = next((t for t in texts if not AD_LABEL.match(t)), "")[:120]
    is_ad = any(AD_LABEL.match(t) for t in labels[:3]) and not tabs_here and len(controls) <= 3
    video = any(_cls(e) in ("SurfaceView", "TextureView") for e in mine)
    width = max((_bounds(e.get("bounds", ""))[2] for e in mine), default=0)
    return AppScreen(front, title, controls, texts, fp, sig, video, disabled, is_ad, (width, height))


def find(screen: AppScreen, loc: dict[str, Any]) -> Control | None:
    """Locator ladder (Optics idea, as in the earlier engine): id + name, then name, then id if only one control has it."""
    same = [c for c in screen.controls if c.rid == loc.get("rid") and c.name == loc.get("name")]
    if same:
        return same[min(loc.get("nth", 0), len(same) - 1)]
    named = [c for c in screen.controls if c.name == loc.get("name")]
    if named:
        return named[0]
    by_id = [c for c in screen.controls if loc.get("rid") and c.rid == loc.get("rid")]
    if len(by_id) == 1:
        return by_id[0]
    # a card in a rotating banner or list: its words change between visits, its kind does not
    if loc.get("role") == "card":
        cards = [c for c in screen.controls if c.role == "card" and c.rid == loc.get("rid")]
        return cards[min(loc.get("nth", 0), len(cards) - 1)] if cards else None
    return None
