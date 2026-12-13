"""A scripted Android app behind the Device protocol: the oracle for Phase 5 without a phone or emulator.

Home:     "Movies" → Movies list · "Settings" → Settings · "Crash me" → the app crashes · "Delete account" (never pressed)
          "Do nothing" → nothing happens · "Share" → another app opens
Movies:   3 cards (one kind) → Movie details · "Back to home"
Settings: "Dark mode" → its label changes; "About" is below the fold until the screen is swiped up
"""
from pathlib import Path

PKG = "com.demo.movies"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32

SCREENS = {
    "home": [("TextView", "Demo Movies", "title", None), ("Button", "Movies", "movies", "go:movies"),
             ("Button", "Settings", "settings", "go:settings"), ("Button", "Crash me", "crash", "crash"),
             ("Button", "Delete account", "delete", "go:home"), ("Button", "Do nothing", "noop", "none"),
             ("Button", "Share", "share", "leave")],
    "movies": [("TextView", "Movies", "title", None), ("Button", "Back to home", "back_home", "go:home")]
              + [("card", f"Movie {i}", "movie_card", "go:details") for i in (1, 2, 3)],
    "details": [("TextView", "Movie details", "title", None), ("Button", "Play", "play", "toggle")],
    "settings": [("TextView", "Settings", "title", None), ("Switch", "Dark mode", "dark", "toggle")],
}
BELOW_FOLD = {"settings": [("Button", "About", "about", "toggle")]}


class FakeDevice:
    serial = "fake-1"

    def __init__(self) -> None:
        self.stack: list[str] = []
        self.toggled: set[str] = set()
        self.crashed = False
        self.left = False
        self.taps: list[str] = []
        self.installed: list[str] = []
        self.scrolled = False
        self.recording = False
        self.swipes = 0

    # Device protocol
    def install(self, apk: Path, known: str | None = None) -> str:
        self.installed.append(str(apk))
        return PKG

    def launch(self, package: str) -> None:
        self.stack, self.crashed, self.left, self.scrolled = ["home"], False, False, False

    def stop(self, package: str) -> None:
        self.stack = []

    def clear_log(self) -> None:
        self.crashed = False

    def crash_log(self, package: str) -> str:
        return f"FATAL EXCEPTION: main\nProcess: {PKG}, PID: 4242\njava.lang.IllegalStateException: boom" if self.crashed else ""

    def back(self) -> None:
        if len(self.stack) > 1:
            self.stack.pop()
            self.scrolled = False

    def swipe(self, x1: int, y1: int, x2: int, y2: int) -> None:
        self.swipes += 1
        if y2 < y1:  # content moves up: what was below the fold comes into view
            self.scrolled = True

    def start_recording(self) -> None:
        self.recording = True

    def stop_recording(self, path: Path | None) -> bool:
        was, self.recording = self.recording, False
        if was and path is not None:
            path.write_bytes(b"fake-mp4")
        return was and path is not None

    def type_text(self, text: str) -> None:
        pass

    def screenshot(self, path: Path) -> None:
        path.write_bytes(PNG)

    def _widgets(self):
        if not self.stack or self.crashed or self.left:
            return []
        y = 200
        out = []
        here = SCREENS[self.stack[-1]] + (BELOW_FOLD.get(self.stack[-1], []) if self.scrolled else [])
        for cls, text, rid, action in here:
            label = f"{text} (on)" if rid in self.toggled else text
            out.append((cls, label, rid, action, (40, y, 1040, y + 120)))
            y += 140
        return out

    def dump(self) -> str:
        ws = self._widgets()
        pkg = PKG if ws else ("com.other.app" if self.left else "com.android.launcher")
        nodes = []
        cards = [w for w in ws if w[0] == "card"]
        for cls, text, rid, action, (x1, y1, x2, y2) in ws:
            if cls == "card":
                continue
            klass = f"android.widget.{cls}"
            nodes.append(f'<node class="{klass}" package="{pkg}" text="{text}" resource-id="{PKG}:id/{rid}" '
                         f'clickable="{"true" if action else "false"}" enabled="true" bounds="[{x1},{y1}][{x2},{y2}]" />')
        if cards:
            inner = "".join(f'<node class="android.widget.FrameLayout" package="{pkg}" text="{t}" resource-id="{PKG}:id/{r}" '
                            f'clickable="true" enabled="true" bounds="[{a},{b}][{c},{d}]" />' for _, t, r, _, (a, b, c, d) in cards)
            nodes.append(f'<node class="androidx.recyclerview.widget.RecyclerView" package="{pkg}" resource-id="{PKG}:id/list" '
                         f'clickable="false" enabled="true" bounds="[0,0][1080,2400]">{inner}</node>')
        if not ws:
            nodes.append(f'<node class="android.widget.FrameLayout" package="{pkg}" text="" clickable="false" bounds="[0,0][1080,2400]" />')
        return f'<?xml version="1.0"?><hierarchy rotation="0">{"".join(nodes)}</hierarchy>'

    def tap(self, x: int, y: int) -> None:
        for cls, text, rid, action, (x1, y1, x2, y2) in self._widgets():
            if action and x1 <= x <= x2 and y1 <= y <= y2:
                self.taps.append(rid)
                if action.startswith("go:"):
                    self.stack.append(action[3:])
                    self.scrolled = False
                elif action == "crash":
                    self.crashed = True
                elif action == "leave":
                    self.left = True
                elif action == "toggle":
                    self.toggled ^= {rid}
                return
