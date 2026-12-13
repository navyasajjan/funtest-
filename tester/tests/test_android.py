"""Android / TV logic without a device: observation building, locators, D-pad pathing, warnings, logcat, media, screenshots."""
import struct
import zlib
from pathlib import Path

import pytest

import android as A

FIX = Path(__file__).parent / "fixtures"
xml = lambda n: (FIX / n).read_text(encoding="utf-8")  # noqa: E731


def test_normal_screen_observation():
    els, focused = A.parse_screen(xml("android_normal.xml"), tv=False)
    names = [e["name"] for e in els]
    assert names[:3] == ["API Demos", "Access'ibility", "Accessibility"] and "Views" in names
    assert focused is None
    views = next(e for e in els if e["name"] == "Views")
    assert views["kind"] == "button" and views["locator"] == {"by": "desc", "value": "Views"}  # content-desc before text
    assert A.locate(xml("android_normal.xml"), views["locator"]) == views["bounds"]


def test_locator_priority_and_fallback():
    src = """<hierarchy width="100" height="100">
      <android.widget.Button class="android.widget.Button" resource-id="p:id/ok" text="OK" content-desc="okay" clickable="true" bounds="[0,0][50,10]"/>
      <android.widget.Button class="android.widget.Button" resource-id="p:id/row" content-desc="Save" text="Save" clickable="true" bounds="[0,10][50,20]"/>
      <android.widget.Button class="android.widget.Button" resource-id="p:id/row" text="Next" clickable="true" bounds="[0,20][50,30]"/>
      <android.widget.Button class="android.widget.Button" resource-id="p:id/row" text="Go" clickable="true" bounds="[0,30][50,40]"/>
      <android.widget.Button class="android.widget.Button" resource-id="p:id/row" text="Go" clickable="true" bounds="[0,40][50,50]"/>
    </hierarchy>"""
    locs = [e["locator"] for e in A.parse_screen(src, False)[0]]
    assert locs[0] == {"by": "id", "value": "p:id/ok"}            # unique resource-id wins
    assert locs[1] == {"by": "desc", "value": "Save"}             # id repeats -> content-desc
    assert locs[2] == {"by": "text", "value": "Next"}             # no desc -> text
    assert locs[3] == {"by": "class_index", "class": "android.widget.Button", "index": 4}  # nothing unique
    assert A.locate(src, locs[3]) == (0, 30, 50, 40)
    assert "xy" not in str(locs)  # never coordinates


def test_tv_screen_with_one_focused_element():
    els, focused = A.parse_screen(xml("tv_focused.xml"), tv=True)
    marked = [e for e in els if e["focused"]]
    assert len(marked) == 1 and marked[0]["name"].startswith("Network & Internet")
    assert focused["locator"] == {"by": "text", "value": "Network & Internet"}
    names = [e["name"] for e in els]
    assert "Display & Sound" in names and "Accessibility" in names
    assert len(names) == len(set(names))  # nested containers are not listed twice
    assert not any("Suggestions · " in n for n in names)  # the scrolling list itself is not an element


def test_flutter_empty_tree_warning():
    els, _ = A.parse_screen(xml("flutter_empty.xml"), tv=False)
    names = [e["name"] for e in els]
    assert len(names) < 3
    assert A.EMPTY_TREE in A.screen_warnings(names, black=False)
    assert A.EMPTY_TREE not in A.screen_warnings(names, black=True)  # a black screen explains an empty tree
    assert A.screen_warnings(list("abcdefgh"), black=False) == []


def test_unlabelled_repeats_are_numbered_and_warned():
    names = ["Home", "menu_icon", "menu_icon", "menu_icon", "Poster image", "Poster image"]
    assert A.number_repeats(names) == ["", "#1/3", "#2/3", "#3/3", "#1/2", "#2/2"]
    assert A.screen_warnings(names, black=False) == ['3 elements are all named "menu_icon": app is missing content descriptions']


@pytest.mark.parametrize("cur,tgt,key", [
    ((0, 0, 100, 100), (200, 0, 300, 100), "right"),
    ((200, 0, 300, 100), (0, 10, 100, 90), "left"),
    ((0, 0, 100, 100), (0, 300, 100, 400), "down"),
    ((0, 300, 100, 400), (0, 0, 100, 100), "up"),
    ((0, 0, 100, 100), (400, 300, 500, 400), "down"),   # different row and column: rows first
    ((1200, 501, 1920, 630), (1200, 759, 1920, 855), "down"),  # Settings: Network -> Display & Sound
])
def test_dpad_direction(cur, tgt, key):
    assert A.direction(cur, tgt) == key


def grid(rows, cols, start, target, walls=()):
    """Simulated TV grid of 100px cells; returns walk_focus's read/press and the press log."""
    pos = list(start)
    cell = lambda r, c: (c * 100, r * 100, c * 100 + 90, r * 100 + 90)  # noqa: E731

    def press(k):
        dr, dc = {"up": (-1, 0), "down": (1, 0), "left": (0, -1), "right": (0, 1)}[k]
        nr, nc = pos[0] + dr, pos[1] + dc
        if 0 <= nr < rows and 0 <= nc < cols and (nr, nc) not in walls:
            pos[:] = [nr, nc]
    return (lambda: (cell(*pos), cell(*target), f"cell {pos[0]},{pos[1]}")), press


def test_walk_focus_reaches_target():
    read, press = grid(4, 5, (0, 0), (2, 3))
    ok, keys, detail = A.walk_focus(read, press)
    assert ok and keys == ["down", "down", "right", "right", "right"] and "cell 2,3" in detail


def test_walk_focus_goes_around_a_blocked_axis():
    read, press = grid(3, 3, (0, 0), (2, 2), walls={(1, 0)})  # can't go down from (0,0): try right instead
    ok, keys, _ = A.walk_focus(read, press)
    assert ok and keys[:2] == ["down", "right"]


def test_walk_focus_gives_up_after_15_presses():
    read, press = grid(1, 40, (0, 0), (0, 30))
    ok, keys, detail = A.walk_focus(read, press)
    assert not ok and len(keys) == 15 and "could not reach focus" in detail


def test_walk_focus_reports_stuck():
    read, press = grid(1, 3, (0, 0), (0, 2), walls={(0, 1)})
    ok, keys, detail = A.walk_focus(read, press)
    assert not ok and "stuck" in detail and len(keys) == 2


LOGCAT = """I/ActivityManager( 500): Start proc 1234:ahaflix.tv/u0a1
E/AndroidRuntime( 1234): FATAL EXCEPTION: main
E/AndroidRuntime( 1234): Process: ahaflix.tv, PID: 1234
E/AndroidRuntime( 1234): java.lang.NullPointerException
E/AndroidRuntime( 999): FATAL EXCEPTION: main
E/AndroidRuntime( 999): Process: com.other.app, PID: 999
E/ActivityManager( 500): ANR in ahaflix.tv (ahaflix.tv/.MainActivity)
E/AhaPlayer( 1234): playback failed: 403
W/AhaPlayer( 1234): just a warning
"""


def test_logcat_errors():
    errs = A.logcat_errors(LOGCAT, "ahaflix.tv", tag="AhaPlayer")
    assert len(errs) == 3
    assert "FATAL EXCEPTION" in errs[0] and "ANR in ahaflix.tv" in errs[1] and "playback failed" in errs[2]
    assert len(A.logcat_errors(LOGCAT, "ahaflix.tv")) == 2  # no tag given
    assert A.logcat_errors(LOGCAT, "com.quiet.app") == []


MEDIA = """  Sessions Stack - have 2 sessions:
    other com.music/Session (userId=0)
      package=com.music
      state=PlaybackState {state=PLAYING(3), position=99000, buffered position=0, speed=1.0, updated=1}
    aha ahaflix.tv/ExoPlayer (userId=0)
      ownerPid=1234
      package=ahaflix.tv
      active=true
      state=PlaybackState {state=PLAYING(3), position=12345, buffered position=20000, speed=1.0, updated=55}
"""


def test_media_state_and_playing_verdict():
    assert A.media_state(MEDIA, "ahaflix.tv") == (3, 12345)
    assert A.media_state(MEDIA.replace("PLAYING(3)", "3"), "ahaflix.tv") == (3, 12345)  # older Android format
    assert A.media_state(MEDIA, "com.none") is None
    ok, how = A.playing_verdict((3, 12000), (3, 17000), None, 5)
    assert ok and "12.0s -> 17.0s" in how and "media_session" in how
    assert not A.playing_verdict((3, 12000), (3, 12000), False, 5)[0]   # stuck position, frozen picture
    assert A.playing_verdict((3, 12000), (3, 12000), True, 5)[0]        # stale position but picture moves
    assert not A.playing_verdict((2, 12000), (2, 12000), True, 5)[0]    # paused
    ok, how = A.playing_verdict(None, None, True, 5)
    assert ok and "no media session" in how and "differ" in how
    assert not A.playing_verdict(None, None, None, 5)[0]                # FLAG_SECURE + no session: can't tell


def test_screenshot_helpers():
    w, h = 4, 2
    black = bytes(w * h * 4)
    lit = bytes([200, 100, 50, 255]) * (w * h)
    for head in (12, 16):
        data = struct.pack("<III", w, h, 1) + bytes(head - 12) + black
        assert A.raw_shot(data) == (w, h, black)
    assert A.is_black(bytes([0, 0, 0, 255]) * 100) and not A.is_black(lit * 20)
    assert A.differ(black * 50, lit * 50) and not A.differ(lit * 50, lit * 50)
    png = A.to_png(w, h, lit)
    assert png.startswith(b"\x89PNG") and zlib.decompress(png[png.index(b"IDAT") + 4:-16])[:5] == b"\x00" + lit[:4]


def test_compose_screen_without_ids():
    """Compose apps (no resource-ids): a clickable bar around tabs is a group, not a button; cards use a unique inner label."""
    els, _ = A.parse_screen(xml("compose_bar.xml"), tv=False)
    got = {e["name"]: e["locator"] for e in els}
    assert list(got) == ["Big Movie", "Search", "Home", "Movies", "Shows"]
    assert got["Big Movie"] == {"by": "desc", "value": "Big Movie"} and got["Movies"] == {"by": "text", "value": "Movies"}
