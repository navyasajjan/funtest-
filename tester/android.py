"""Android phone + Android TV drivers (Appium UiAutomator2 for the UI, adb for launch/logcat/screens/media). Act and capture only."""
import os
import re
import shutil
import struct
import subprocess
import time
import xml.etree.ElementTree as ET
import zlib
from collections import Counter
from glob import glob
from pathlib import Path

from core import ActionResult, Element, Observation, allowed_package, fill

APPIUM_URL = os.environ.get("APPIUM_URL", "http://127.0.0.1:4723")
KEYCODES = {"up": 19, "down": 20, "left": 21, "right": 22, "center": 23, "back": 4, "home": 3, "play_pause": 85}
MAX_FOCUS_PRESSES = 15
PERMISSION_IDS = ["com.android.permissioncontroller:id/permission_allow_foreground_only_button",
                  "com.android.permissioncontroller:id/permission_allow_button",
                  "com.android.permissioncontroller:id/permission_allow_one_time_button",
                  "com.android.packageinstaller:id/permission_allow_button", "android:id/button1"]
EMPTY_TREE = "Element tree nearly empty — app likely needs Semantics labels / keys."


# ---------- pure helpers (unit-tested without a device) ----------

def bounds(s: str) -> tuple[int, int, int, int]:
    m = re.match(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]", s or "")
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0, 0)  # type: ignore[return-value]


def _cls(e) -> str:
    return e.get("class") or e.tag


def _own(e) -> str:
    return re.sub(r"\s+", " ", (e.get("text") or e.get("content-desc") or "").strip())[:80]


def _child_texts(e) -> list[str]:
    out = []
    for c in e.iter():
        if c is not e and (t := _own(c)) and t not in out:
            out.append(t)
    return out


def _is_group(e, tv: bool) -> bool:
    """A clickable wrapper around 2+ separately labelled controls (e.g. a Compose bottom bar) is a group, not a button."""
    inner = [c for c in e.iter() if c is not e and (c.get("clickable") == "true" or (tv and c.get("focusable") == "true"))
             and (_own(c) or _child_texts(c))]
    return len(inner) >= 2


def _kind(e, tv: bool) -> str:
    c = _cls(e).rsplit(".", 1)[-1]
    for k, v in (("EditText", "textbox"), ("CheckBox", "checkbox"), ("Switch", "switch"), ("ToggleButton", "switch"),
                 ("RadioButton", "radio"), ("ImageButton", "button"), ("Button", "button"), ("Tab", "tab")):
        if k in c:
            return v
    interactive = e.get("clickable") == "true" or (tv and e.get("focusable") == "true")
    if interactive:
        return "card" if tv and _child_texts(e) else ("button" if "Text" in c or "Image" in c else "item")
    return "image" if "Image" in c else "text"


def center(b) -> tuple[float, float]:
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def same_spot(a, b) -> bool:
    """Two bounds are the same thing if either one's center lies inside the other (a card vs its title text)."""
    (ax, ay), (bx, by) = center(a), center(b)
    return (b[0] <= ax <= b[2] and b[1] <= ay <= b[3]) or (a[0] <= bx <= a[2] and a[1] <= by <= a[3])


def parse_screen(xml: str, tv: bool) -> tuple[list[dict], dict | None]:
    """Page-source XML -> visible elements (name, kind, bounds, locator, focused) and the focused node (TV).

    Locator priority: resource-id > content-desc > text > class+index; each used only if unique in the whole tree.
    """
    root = ET.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)
    nodes = [e for e in root.iter() if e.get("bounds")]
    w = int(root.get("width") or max((bounds(e.get("bounds"))[2] for e in nodes), default=0))
    h = int(root.get("height") or max((bounds(e.get("bounds"))[3] for e in nodes), default=0))
    ids = Counter(e.get("resource-id") for e in nodes if e.get("resource-id"))
    descs = Counter(e.get("content-desc") for e in nodes if e.get("content-desc"))
    texts = Counter(e.get("text") for e in nodes if e.get("text"))
    cls_seen: Counter = Counter()
    cls_index = {}
    for e in nodes:
        cls_seen[_cls(e)] += 1
        cls_index[id(e)] = cls_seen[_cls(e)]

    def locator(e) -> dict:
        rid, desc, text = e.get("resource-id"), e.get("content-desc"), e.get("text")
        if rid and ids[rid] == 1:
            return {"by": "id", "value": rid}
        if desc and descs[desc] == 1:
            return {"by": "desc", "value": desc}
        if text and texts[text] == 1:
            return {"by": "text", "value": text}
        for c in e.iter():  # a container: a unique label/icon inside it finds it too (tapping it hits the container)
            if c is not e and c.get("text") and texts[c.get("text")] == 1:
                return {"by": "text", "value": c.get("text")}
            if c is not e and c.get("content-desc") and descs[c.get("content-desc")] == 1:
                return {"by": "desc", "value": c.get("content-desc")}
        return {"by": "class_index", "class": _cls(e), "index": cls_index[id(e)]}

    out, focused = [], None

    def walk(e, parent_name: str):
        nonlocal focused
        b = bounds(e.get("bounds", ""))
        visible = e.get("displayed") != "false" and b[2] > b[0] and b[3] > b[1] and b[0] < w and b[1] < h \
            and b[2] > 0 and b[3] > 0
        interactive = e.get("clickable") == "true" or e.get("checkable") == "true" or e.get("long-clickable") == "true" \
            or "EditText" in _cls(e) or (tv and e.get("focusable") == "true")
        own = _own(e)
        name = own or " · ".join(_child_texts(e)[:2])[:80] if interactive else own
        if not name and interactive:
            name = (e.get("resource-id") or "").split("/")[-1].replace("_", " ") or _cls(e).rsplit(".", 1)[-1]
        is_focused = tv and e.get("focused") == "true"
        if visible and is_focused:
            focused = {"bounds": b, "name": name, "locator": locator(e)}
        if e.get("scrollable") == "true" or (interactive and not own and _is_group(e, tv)):
            interactive, own = False, ""  # a list or a bar of tabs is not a thing to press; its rows/tabs are
        if interactive:  # a nested wrapper with exactly the parent's name is the same control
            dup = bool(parent_name) and name == parent_name
        else:  # a label inside a named button/card is part of that name
            dup = bool(parent_name) and (not own or own[:40] in parent_name)
        take = visible and (interactive or own) and not dup and e is not root
        if take:
            out.append({"name": name, "kind": _kind(e, tv), "bounds": b, "locator": locator(e), "focused": is_focused,
                        "extra": ("checked" if e.get("checked") == "true" else "unchecked") if e.get("checkable") == "true"
                        else ("disabled" if e.get("enabled") == "false" else "")})
        for c in e:  # words inside a named button/card belong to it, not listed again
            walk(c, name if take and interactive and name else parent_name)
    walk(root, "")
    if focused and not any(x["focused"] for x in out):  # focused node was skipped (e.g. inside a named card): mark its card
        for x in out:
            if same_spot(x["bounds"], focused["bounds"]):
                x["focused"] = True
                break
    return out, focused


def locate(xml_or_nodes, loc: dict):
    """Find a locator in page-source XML without the device. Returns the node's bounds or None."""
    root = ET.fromstring(xml_or_nodes.encode("utf-8")) if isinstance(xml_or_nodes, str) else xml_or_nodes
    by, v = loc["by"], loc.get("value")
    if by == "class_index":
        hits = [e for e in root.iter() if e.get("bounds") and _cls(e) == loc["class"]]
        e = hits[loc["index"] - 1] if len(hits) >= loc["index"] else None
    else:
        attr = {"id": "resource-id", "desc": "content-desc", "text": "text"}[by]
        e = next((e for e in root.iter() if e.get(attr) == v), None)
    return bounds(e.get("bounds")) if e is not None else None


def direction(cur, tgt) -> str:
    """D-pad key that moves focus from bounds `cur` toward bounds `tgt`: same row -> left/right, else up/down."""
    (cx, cy), (tx, ty) = center(cur), center(tgt)
    same_row = cur[1] < tgt[3] and tgt[1] < cur[3]
    if same_row:
        return "right" if tx > cx else "left"
    return "down" if ty > cy else "up"


def walk_focus(read, press, max_presses: int = MAX_FOCUS_PRESSES) -> tuple[bool, list[str], str]:
    """Press the D-pad until focus is on the target. read() -> (focused_bounds|None, target_bounds|None, focused_name).

    Re-checks focus after every press; if a press doesn't move focus, tries the other axis once; gives up after max_presses.
    """
    keys: list[str] = []
    cur, tgt, name = read()
    while len(keys) < max_presses:
        if cur is None:
            return False, keys, "nothing has focus"
        if tgt is None:
            return False, keys, "target is no longer on screen"
        if same_spot(cur, tgt):
            return True, keys, f'focus on "{name}"'
        key = direction(cur, tgt)
        press(key)
        keys.append(key)
        new, tgt, name = read()
        if new == cur and len(keys) < max_presses:  # stuck on this axis: try the other one toward the target
            (cx, cy), (tx, ty) = center(cur), center(tgt or cur)
            alt = ("down" if ty > cy else "up") if key in ("left", "right") else ("right" if tx > cx else "left")
            press(alt)
            keys.append(alt)
            new, tgt, name = read()
            if new == cur:
                return False, keys, f'could not reach focus: stuck on "{name}"'
        cur = new
    return False, keys, f'could not reach focus after {max_presses} presses (focus on "{name}")'


def screen_warnings(names: list[str], black: bool) -> list[str]:
    out = ["screenshot is all black (FLAG_SECURE?): working from the element list only"] if black else []
    if len(names) < 3 and not black:  # a blank screen explains an empty tree; a drawn one means the app hides its UI
        out.append(EMPTY_TREE)
    out += [f'{n} elements are all named "{name}": app is missing content descriptions'
            for name, n in Counter(names).items() if n >= 3]
    return out


def number_repeats(names: list[str]) -> list[str]:
    """'#k/n' for names that repeat on screen, so the AI can say which "menu_icon" it means."""
    total, seen, out = Counter(names), Counter(), []
    for n in names:
        seen[n] += 1
        out.append(f"#{seen[n]}/{total[n]}" if total[n] > 1 else "")
    return out


def logcat_errors(text: str, package: str, tag: str | None = None) -> list[str]:
    """`logcat -v brief` lines that matter: FATAL EXCEPTION of this app, ANR in this app, the app's own error tag."""
    lines, out = text.splitlines(), []
    for i, line in enumerate(lines):
        if "FATAL EXCEPTION" in line and any(f"Process: {package}" in x for x in lines[i + 1:i + 3]):
            out.append(f"logcat: {line.strip()} ({package})")
        elif re.search(rf"ANR in {re.escape(package)}\b", line):
            out.append(f"logcat: {line.strip()}")
        elif tag and re.match(rf"[EF]/{re.escape(tag)}\s*\(", line):
            out.append(f"logcat: {line.strip()}")
    return [x[:300] for x in out]


STATES = {0: "none", 1: "stopped", 2: "paused", 3: "playing", 6: "buffering", 7: "error", 8: "connecting"}


def media_state(dumpsys: str, package: str) -> tuple[int, int] | None:
    """(state, position_ms) of the app's media session from `dumpsys media_session`, or None if it has none."""
    pkg, found = "", []
    for line in dumpsys.splitlines():
        if m := re.search(r"\bpackage=([\w.]+)", line):
            pkg = m.group(1)
        if pkg == package and (m := re.search(r"state=PlaybackState \{state=(?:\w+\()?(\d+)\)?, position=(-?\d+)", line)):
            found.append((int(m.group(1)), int(m.group(2))))
    return next((f for f in found if f[0] == 3), found[0] if found else None)


def playing_verdict(s1, s2, shots_differ: bool | None, seconds: float) -> tuple[bool, str]:
    """Decide assert_playing from two media-session samples and whether two screenshots differ (None = can't tell)."""
    if s1 and s2:
        p1, p2 = s1[1] / 1000, s2[1] / 1000
        how = f"media_session: {STATES.get(s1[0], s1[0])} -> {STATES.get(s2[0], s2[0])}, position {p1:.1f}s -> {p2:.1f}s"
        if s1[0] == 3 and s2[0] == 3 and p2 > p1:
            return True, how
        if s1[0] == 3 and s2[0] == 3 and shots_differ:  # some players only refresh position on events
            return True, how + " (position not refreshed; screenshots differ, so the picture is moving)"
        return False, how + f" over {seconds}s: not advancing"
    if shots_differ is None:
        return False, "no media session and screenshots are blocked: cannot tell if it plays"
    return shots_differ, f"no media session; screenshots taken {seconds}s apart {'differ' if shots_differ else 'are identical'}"


def raw_shot(data: bytes) -> tuple[int, int, bytes] | None:
    """`adb exec-out screencap` raw RGBA -> (w, h, pixels). Header is 12 or 16 bytes depending on Android version."""
    if len(data) < 16:
        return None
    w, h = struct.unpack("<II", data[:8])
    head = len(data) - w * h * 4
    return (w, h, data[head:]) if head in (12, 16) else None


def is_black(px: bytes) -> bool:
    return max(max(px[0::40]), max(px[1::40]), max(px[2::40])) < 10  # every 10th pixel's R, G, B


def differ(a: bytes, b: bytes) -> bool:
    if len(a) != len(b):
        return True
    step = 97
    changed = sum(1 for x, y in zip(a[::step], b[::step]) if abs(x - y) > 24)
    return changed > len(a[::step]) * 0.01


def to_png(w: int, h: int, px: bytes) -> bytes:
    stride = w * 4
    raw = b"".join(b"\x00" + px[i * stride:(i + 1) * stride] for i in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)  # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(raw, 1)) + chunk(b"IEND", b"")


def sdk_tool(name: str) -> str:
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or \
        str(Path(os.environ.get("LOCALAPPDATA", "~")) / "Android" / "Sdk")
    exe = ".exe" if os.name == "nt" else ""
    if name == "adb":
        hit = shutil.which("adb") or str(Path(sdk) / "platform-tools" / f"adb{exe}")
    else:  # aapt lives in build-tools/<version>/
        hit = shutil.which(name) or next(iter(sorted(glob(str(Path(sdk) / "build-tools" / "*" / f"{name}{exe}")), reverse=True)), "")
    if not hit or not Path(hit).exists():
        raise SystemExit(f"{name} not found: set ANDROID_HOME or put it on PATH")
    return hit


# ---------- drivers ----------

class AndroidDriver:
    platform = "android"
    tv = False

    def __init__(self, app: str, device: str, restart: bool = True, error_tag: str | None = None):
        from appium import webdriver
        from appium.options.android import UiAutomator2Options
        self.device, self.tag = device, error_tag
        self.adb_bin = sdk_tool("adb")
        self.activity = ""
        if app.lower().endswith(".apk"):
            badging = subprocess.run([sdk_tool("aapt"), "dump", "badging", app], capture_output=True, text=True,
                                     errors="replace").stdout
            m = re.search(r"package: name='([^']+)'", badging)
            if not m:
                raise SystemExit(f"cannot read package name from {app}")
            self.package = m.group(1)
            print(f"installing {Path(app).name} ({self.package}) ...", flush=True)
            r = self.adb("install", "-r", "-g", app, timeout=600)
            if b"Success" not in r.stdout:
                raise SystemExit(f"install failed: {(r.stdout + r.stderr).decode(errors='replace')[-300:]}")
        else:
            self.package, _, self.activity = app.partition("/")
        opts = UiAutomator2Options()
        opts.udid = device
        opts.no_reset = True
        opts.new_command_timeout = 600
        opts.set_capability("appium:disableWindowAnimation", True)
        self.d = webdriver.Remote(APPIUM_URL, options=opts)
        self.d.update_settings({"waitForIdleTimeout": 1500})
        self.adb("logcat", "-c")
        if restart or self.d.current_package != self.package:
            if restart:
                self.adb("shell", "am", "force-stop", self.package)
            self.launch()
        self.parsed, self.focused_node, self.xml = [], None, ""

    # --- adb ---
    def adb(self, *args, timeout=60) -> subprocess.CompletedProcess:
        return subprocess.run([self.adb_bin, "-s", self.device, *args], capture_output=True, timeout=timeout)

    def shell(self, cmd: str) -> str:
        return self.adb("shell", cmd).stdout.decode(errors="replace")

    def launch(self):
        comp = f"{self.package}/{self.activity}" if self.activity else ""
        if not comp:
            cats = ["LEANBACK_LAUNCHER", "LAUNCHER"] if self.tv else ["LAUNCHER", "LEANBACK_LAUNCHER"]
            for c in cats:
                out = self.shell(f"cmd package resolve-activity --brief -a android.intent.action.MAIN "
                                 f"-c android.intent.category.{c} {self.package}")
                if "/" in (last := out.strip().splitlines()[-1] if out.strip() else ""):
                    comp = last.strip()
                    break
        if not comp:
            raise SystemExit(f"no launchable activity for {self.package}: is it installed on {self.device}?")
        self.shell(f"am start -n {comp}")
        end = time.time() + 20
        while time.time() < end:  # wait past the splash: the first real screen has a few elements
            if self.d.current_package == self.package and len(parse_screen(self.d.page_source, self.tv)[0]) >= 3:
                break
            time.sleep(1)
        time.sleep(1)

    def screencap(self) -> tuple[int, int, bytes] | None:
        return raw_shot(self.adb("exec-out", "screencap", timeout=30).stdout)

    def media(self):
        return media_state(self.shell("dumpsys media_session"), self.package)

    # --- interface ---
    def observe(self, shot: str | None) -> Observation:
        time.sleep(0.5)
        self.xml = self.d.page_source
        self.parsed, self.focused_node = parse_screen(self.xml, self.tv)
        names = [p["name"] for p in self.parsed]
        els = [Element(i, p["kind"], p["name"], p["focused"], " ".join(x for x in (rep, p["extra"]) if x))
               for i, (p, rep) in enumerate(zip(self.parsed, number_repeats(names)), 1)]
        path, black = "", False
        if shot and (cap := self.screencap()):
            w, h, px = cap
            black = is_black(px)
            if not black:
                Path(shot).write_bytes(to_png(w, h, px))
                path = shot
        log = self.adb("logcat", "-d", "-v", "brief").stdout.decode(errors="replace")
        self.adb("logcat", "-c")
        errs = logcat_errors(log, self.package, self.tag)
        pkg = self.d.current_package
        obs = Observation(self.platform, (self.d.current_activity or "").rsplit(".", 1)[-1], f"{pkg}/{self.d.current_activity}",
                          els, errs, list(errs), screenshot=path)
        obs.warnings += screen_warnings(names, black)
        if (m := self.media()) is not None:
            obs.player = f"{STATES.get(m[0], m[0])}, position {m[1] // 60000:02d}:{m[1] // 1000 % 60:02d}"
        if not allowed_package(pkg, self.package):
            self.adb("shell", "input", "keyevent", str(KEYCODES["back"]))
            gone = not self.shell(f"pidof {self.package}").strip()
            obs.stop = (f"app process ended (no Java crash in logcat: check native crash / low memory); foreground is {pkg}"
                        if gone else f"app left: foreground is {pkg} (allowed: {self.package} + permission dialogs)") \
                + "; pressed back once"
            if gone:
                obs.fatal.append(obs.stop)
        return obs

    def resolve(self, ref: int) -> dict:
        return self.parsed[ref - 1]["locator"]

    def find(self, loc: dict):
        from appium.webdriver.common.appiumby import AppiumBy
        by, v = loc["by"], loc.get("value", "")
        q = (lambda s: "concat('" + "', \"'\", '".join(s.split("'")) + "')" if "'" in s else f"'{s}'")  # noqa: E731
        how = {"id": (AppiumBy.ID, v), "desc": (AppiumBy.ACCESSIBILITY_ID, v),
               "text": (AppiumBy.XPATH, f"//*[@text={q(v)}]"),
               "class_index": (AppiumBy.XPATH, f"(//{loc.get('class')})[{loc.get('index')}]")}[by]
        found = self.d.find_elements(*how)
        return found[0] if found else None

    def act(self, action: dict) -> ActionResult:
        args = action["args"]
        loc = self.resolve(args["ref"]) if "ref" in args else None
        return self.replay_step({"tool": action["tool"], "args": args, "locator": loc})

    def check(self, action: dict) -> ActionResult:
        args = action.get("args", {})
        loc = action.get("locator") or (self.resolve(args["ref"]) if "ref" in args else None)
        return self.replay_step({"tool": action["tool"], "args": args, "locator": loc})

    def _fresh(self):
        self.xml = self.d.page_source
        return ET.fromstring(self.xml.encode("utf-8"))

    def replay_step(self, step: dict) -> ActionResult:
        tool, args, loc = step["tool"], step.get("args") or {}, step.get("locator")
        try:
            r = self._step(tool, args, loc, step)
        except ValueError as ex:  # a missing {{TEST_*}} env var
            return ActionResult(False, str(ex), loc)
        except Exception as ex:  # Appium/selenium errors: report, never retry
            return ActionResult(False, f"{type(ex).__name__}: {str(ex).splitlines()[0][:200] if str(ex) else ''}", loc)
        r.locator = r.locator or loc
        return r

    def _step(self, tool, args, loc, step) -> ActionResult:
        d = self.d
        if tool == "assert_text":
            want = args["text"].lower()
            for _ in range(6):
                root = self._fresh()
                if any(want in (e.get("text") or e.get("content-desc") or "").lower() for e in root.iter()):
                    return ActionResult(True, f'text "{args["text"]}" is on screen')
                time.sleep(0.5)
            return ActionResult(False, f'text "{args["text"]}" not on screen')
        if tool == "assert_visible":
            for _ in range(6):
                if locate(self._fresh(), loc):
                    return ActionResult(True, "visible")
                time.sleep(0.5)
            return ActionResult(False, f"not on screen: {loc}")
        if tool == "wait":
            time.sleep(args["seconds"])
            return ActionResult(True, f"waited {args['seconds']}s")
        if tool == "back":
            self.adb("shell", "input", "keyevent", str(KEYCODES["back"])) if self.tv else d.back()
            return ActionResult(True, "back")
        if tool in ("tap", "type"):
            el = self.find(loc)
            if el is None:
                return ActionResult(False, f"element not found: {loc}")
            el.click()
            if tool == "type":  # tapping a field redraws it (Compose): type into whichever field now has focus
                from appium.webdriver.common.appiumby import AppiumBy
                time.sleep(0.3)
                el = next(iter(d.find_elements(AppiumBy.XPATH, "//android.widget.EditText[@focused='true']")), None) \
                    or self.find(loc) or el
                el.clear()
                el.send_keys(fill(args["text"]))
            return ActionResult(True, "done")
        if tool == "swipe":
            size = d.get_window_size()
            w, h = size["width"], size["height"]
            x1, y1, x2, y2 = {"up": (w / 2, h * .7, w / 2, h * .3), "down": (w / 2, h * .3, w / 2, h * .7),
                              "left": (w * .8, h / 2, w * .2, h / 2), "right": (w * .2, h / 2, w * .8, h / 2)}[args["direction"]]
            d.swipe(int(x1), int(y1), int(x2), int(y2), 400)
            return ActionResult(True, f"swiped {args['direction']}")
        if tool == "hide_keyboard":
            if d.is_keyboard_shown():
                d.hide_keyboard()
                return ActionResult(True, "keyboard hidden")
            return ActionResult(True, "keyboard was not shown")
        if tool == "accept_permission_dialog":
            from appium.webdriver.common.appiumby import AppiumBy
            for rid in PERMISSION_IDS:
                if hits := d.find_elements(AppiumBy.ID, rid):
                    hits[0].click()
                    return ActionResult(True, f"tapped {rid.split('/')[-1]}")
            hits = d.find_elements(AppiumBy.XPATH, "//*[@text='Allow' or @text='ALLOW' or @text='While using the app']")
            if hits:
                hits[0].click()
                return ActionResult(True, "tapped Allow")
            return ActionResult(False, "no permission dialog on screen")
        if tool == "restart_app":
            self.adb("shell", "am", "force-stop", self.package)
            self.launch()
            return ActionResult(True, "app restarted")
        return ActionResult(False, f"{tool} is not supported by {self.platform}")

    def close(self):
        try:
            self.d.quit()
        except Exception:
            pass


class TvDriver(AndroidDriver):
    """Android TV: D-pad only. Same Appium session; adds press / focus / assert_focused / assert_playing."""
    platform = "androidtv"
    tv = True

    def _read(self, loc):
        root = self._fresh()
        _, focused = parse_screen(self.xml, True)
        return (focused["bounds"] if focused else None), locate(root, loc) if loc else None, (focused or {}).get("name", "")

    def act(self, action: dict) -> ActionResult:
        if action["tool"] == "focus":
            loc = self.resolve(action["args"]["ref"])
            ok, keys, detail = walk_focus(lambda: self._read(loc), self._press)
            return ActionResult(ok, detail, loc, keys)
        return super().act(action)

    def _press(self, key: str):
        # adb injects like a real remote; Appium's injection fails while the app swaps windows
        r = self.adb("shell", "input", "keyevent", str(KEYCODES[key]), timeout=15)
        if r.returncode:
            raise RuntimeError(f"key {key} not sent: {r.stderr.decode(errors='replace')[:120]}")
        time.sleep(0.35)

    def _step(self, tool, args, loc, step) -> ActionResult:
        if tool == "press":
            self._press(args["key"])
            return ActionResult(True, f"pressed {args['key']}", keys=[args["key"]])
        if tool == "focus":  # replay: send the recorded keys; core then checks expect_focus for drift
            for k in step.get("keys", []):
                self._press(k)
            cur, tgt, name = self._read(loc)
            if cur and tgt and same_spot(cur, tgt):
                return ActionResult(True, f'focus on "{name}"', keys=step.get("keys", []))
            return ActionResult(False, f'focus drift: expected {loc}, focus is on "{name}"', keys=step.get("keys", []))
        if tool == "assert_focused":
            cur, tgt, name = self._read(loc)
            if tgt is None:
                return ActionResult(False, f"expected focus on {loc}, but it is not on screen (focus is on \"{name}\")")
            if cur and same_spot(cur, tgt):
                return ActionResult(True, f'focus on "{name}"')
            return ActionResult(False, f'expected focus on {loc}, but focus is on "{name}"')
        if tool == "assert_playing":
            s = args["seconds"]
            m1, c1 = self.media(), self.screencap()
            time.sleep(s)
            m2, c2 = self.media(), self.screencap()
            shots = None if not (c1 and c2) or is_black(c1[2]) or is_black(c2[2]) else differ(c1[2], c2[2])
            ok, how = playing_verdict(m1, m2, shots, s)
            return ActionResult(ok, how)
        return super()._step(tool, args, loc, step)
