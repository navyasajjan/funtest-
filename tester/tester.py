"""AI functional tester for web, Android and Android TV.

  python tester.py run --platform web --url <url> --goal "..." --name <n>
  python tester.py run --platform android|androidtv --app <apk|package[/activity]> --device <udid> --goal "..." --name <n>
  python tester.py replay tests/<n>.json [--device <udid>]
"""
import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import core


def load_env(path: Path) -> None:
    """KEY=value lines from tester/.env; real environment variables win. Empty values are skipped."""
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            k, sep, v = line.partition("=")
            if sep and not line.lstrip().startswith("#") and v.strip():
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def device_lock(udid: str):
    """One run per device: an OS file lock, released automatically if the process dies."""
    f = open(Path(tempfile.gettempdir()) / f"tester-{re.sub(r'[^A-Za-z0-9._-]', '_', udid)}.lock", "w")
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise SystemExit(f"device {udid} is busy with another run")
    return f


def make_driver(platform: str, target: dict, a, restart: bool):
    if platform == "web":
        from web import WebDriver
        return WebDriver(target["url"], headed=a.headed)
    from android import AndroidDriver, TvDriver
    cls = TvDriver if platform == "androidtv" else AndroidDriver
    return cls(target["app"], target["device"], restart=restart, error_tag=target.get("error_tag"))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--headed", action="store_true", help="web: show the browser")
    common.add_argument("--no-screenshots", action="store_true")
    common.add_argument("--allow-errors", action="store_true", help="don't fail on crash/ANR/console error/5xx")
    r = sub.add_parser("run", parents=[common])
    r.add_argument("--platform", required=True, choices=["web", "android", "androidtv"])
    r.add_argument("--url")
    r.add_argument("--app", help="path to .apk, or package[/activity]")
    r.add_argument("--device", help="adb serial / udid")
    r.add_argument("--goal", required=True)
    r.add_argument("--name", required=True)
    r.add_argument("--max-steps", type=int)
    r.add_argument("--allow-destructive", action="store_true")
    r.add_argument("--error-tag", help="android: the app's own logcat error tag")
    p = sub.add_parser("replay", parents=[common])
    p.add_argument("test", help="tests/<name>.json")
    p.add_argument("--device")
    p.add_argument("--no-restart", action="store_true",
                   help="android/tv: start from the current screen instead of relaunching the app (e.g. to test focus drift)")
    a = ap.parse_args(argv)
    load_env(Path(__file__).parent / ".env")

    if a.cmd == "run":
        if a.platform == "web":
            if not a.url:
                ap.error("--url is required for web")
            target = {"url": a.url}
        else:
            if not (a.app and a.device):
                ap.error("--app and --device are required for android/androidtv")
            app = str(Path(a.app).resolve()) if a.app.lower().endswith(".apk") else a.app  # replay works from any folder
            target = {"app": app, "device": a.device, **({"error_tag": a.error_tag} if a.error_tag else {})}
        platform = a.platform
        if not re.fullmatch(r"[A-Za-z0-9_-]+", a.name):
            ap.error("--name may only use letters, digits, _ and -")
    else:
        test = json.loads(Path(a.test).read_text(encoding="utf-8"))
        platform, target = test["platform"], dict(test["target"])
        if a.device:
            target["device"] = a.device

    lock = device_lock(target["device"]) if platform != "web" else None
    driver = make_driver(platform, target, a, restart=a.cmd == "run" or not a.no_restart)
    try:
        if a.cmd == "run":
            data = core.run(driver, platform, a.goal, a.name, target, a.max_steps, not a.no_screenshots,
                            a.allow_destructive, a.allow_errors)
        else:
            data = core.replay(driver, test, not a.no_screenshots, a.allow_errors)
    finally:
        driver.close()
        if lock:
            lock.close()
    return 0 if data["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
