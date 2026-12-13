"""An Android device through adb only (no Appium server): screen tree, taps, text, back, screenshots, crashes.

The engine talks to the `Device` protocol, so tests can drive a scripted fake app with the same code paths.
"""
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Protocol

from app.engine.android.apk import package_name


class DeviceError(RuntimeError):
    pass


class Device(Protocol):
    serial: str

    def install(self, apk: Path, known: str | None = None) -> str: ...
    def launch(self, package: str) -> None: ...
    def stop(self, package: str) -> None: ...
    def dump(self) -> str: ...
    def tap(self, x: int, y: int) -> None: ...
    def type_text(self, text: str) -> None: ...
    def back(self) -> None: ...
    def screenshot(self, path: Path) -> None: ...
    def clear_log(self) -> None: ...
    def crash_log(self, package: str) -> str: ...
    def swipe(self, x1: int, y1: int, x2: int, y2: int) -> None: ...
    def start_recording(self) -> None: ...
    def stop_recording(self, path: Path) -> bool: ...


def adb_path() -> str | None:
    for home in (os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT"),
                 str(Path.home() / "AppData/Local/Android/Sdk"), str(Path.home() / "Library/Android/sdk")):
        if home and (Path(home) / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")).is_file():
            return str(Path(home) / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb"))
    return shutil.which("adb")


CRASH = re.compile(r"FATAL EXCEPTION.*?(?=\n\S|\Z)|ANR in .*", re.S)


class Adb:
    """A real device or emulator."""

    def __init__(self, serial: str, adb: str):
        self.serial, self._adb = serial, adb
        self._rec: subprocess.Popen | None = None

    def _run(self, *args: str, timeout: float = 60, binary: bool = False) -> str | bytes:
        out = subprocess.run([self._adb, "-s", self.serial, *args], capture_output=True, timeout=timeout)
        if out.returncode != 0:
            raise DeviceError(f"adb {' '.join(args[:2])} failed: {out.stderr.decode(errors='replace').strip()[:300]}")
        return out.stdout if binary else out.stdout.decode(errors="replace")

    def _packages(self) -> set[str]:
        return {ln.removeprefix("package:").strip() for ln in str(self._run("shell", "pm", "list", "packages", "-3")).splitlines() if ln}

    def install(self, apk: Path, known: str | None = None) -> str:
        """Install or update, and return the package name. The name is read from the APK itself, so an app already on
        the device (from an earlier or failed run, or put there by hand) is just updated: no uninstalling by hand."""
        name = package_name(apk) or known
        before = self._packages()
        try:
            self._run("install", "-r", "-d", "-g", str(apk), timeout=300)
        except DeviceError as e:
            # the copy on the device was signed with another key, or is newer: replace it (its app data goes with it)
            if name and name in before and any(k in str(e) for k in ("UPDATE_INCOMPATIBLE", "VERSION_DOWNGRADE", "DUPLICATE_PERMISSION")):
                self._run("uninstall", name)
                self._run("install", "-r", "-d", "-g", str(apk), timeout=300)
            else:
                raise
        after = self._packages()
        if name and name in after:
            return name
        new = after - before
        if len(new) == 1:
            return new.pop()
        raise DeviceError("installed, but could not tell which app it is: the APK's manifest could not be read")

    def launch(self, package: str) -> None:
        self._run("shell", "monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1")
        time.sleep(2)

    def stop(self, package: str) -> None:
        self._run("shell", "am", "force-stop", package)

    def dump(self, tries: int = 8) -> str:
        """The screen tree. While an app starts or animates, uiautomator may say "dumped" yet write nothing: retry."""
        for _ in range(tries):
            # remove the old file first, so a failed dump can never hand back the previous screen
            self._run("shell", "rm -f /sdcard/ft-ui.xml; uiautomator dump /sdcard/ft-ui.xml >/dev/null 2>&1; true")
            xml = str(self._run("exec-out", "sh", "-c", "cat /sdcard/ft-ui.xml 2>/dev/null; true"))
            if "<hierarchy" in xml:
                return xml[xml.index("<?xml"):] if "<?xml" in xml else xml
            time.sleep(1.5)
        raise DeviceError("could not read the screen (the app may be animating non-stop, or the device is busy). "
                          "Try again; if it keeps happening, restart the emulator.")

    def tap(self, x: int, y: int) -> None:
        self._run("shell", "input", "tap", str(x), str(y))

    def type_text(self, text: str) -> None:
        self._run("shell", "input", "text", text.replace(" ", "%s"))

    def back(self) -> None:
        self._run("shell", "input", "keyevent", "4")

    def screenshot(self, path: Path) -> None:
        path.write_bytes(self._run("exec-out", "screencap", "-p", binary=True))  # type: ignore[arg-type]

    def clear_log(self) -> None:
        self._run("logcat", "-c")

    def swipe(self, x1: int, y1: int, x2: int, y2: int) -> None:
        self._run("shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), "300")

    REC = "/sdcard/ft-rec.mp4"

    def start_recording(self) -> None:
        # shortcut: one file, so a test longer than Android's 180 s limit keeps only its first 3 minutes; record in
        # parts if long tests appear
        self.stop_recording(None)
        self._rec = subprocess.Popen([self._adb, "-s", self.serial, "shell", "screenrecord", "--time-limit", "180", self.REC],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def stop_recording(self, path: Path | None) -> bool:
        """Stop the screen recording and save it to path. False when there was none (or the device can't record)."""
        if self._rec is None:
            return False
        rec, self._rec = self._rec, None
        try:
            self._run("shell", "pkill", "-INT", "screenrecord")
        except DeviceError:
            pass
        try:
            rec.wait(timeout=10)
        except subprocess.TimeoutExpired:
            rec.kill()
        if path is None:
            return False
        time.sleep(1)  # the file is finished a moment after the recorder stops
        try:
            data = self._run("exec-out", "cat", self.REC, binary=True)
            self._run("shell", "rm", "-f", self.REC)
        except DeviceError:
            return False
        if not data:
            return False
        path.write_bytes(data)  # type: ignore[arg-type]
        return True

    def crash_log(self, package: str) -> str:
        """A crash or 'not responding' of this app since the log was cleared ('' if none)."""
        text = str(self._run("logcat", "-d", "-v", "brief", "AndroidRuntime:E", "ActivityManager:E", "*:S"))
        hits = [m.group(0) for m in CRASH.finditer(text) if package in m.group(0)]
        return hits[0][:1500] if hits else ""


def online_serials() -> list[str]:
    adb = adb_path()
    if not adb:
        return []
    out = subprocess.run([adb, "devices"], capture_output=True, text=True, timeout=20).stdout
    return [ln.split()[0] for ln in out.splitlines()[1:] if ln.strip().endswith("\tdevice")]


def connect() -> Device:
    """The first online device. Tests replace this function with a fake."""
    adb = adb_path()
    if not adb:
        raise DeviceError("adb was not found: install Android platform-tools (or set ANDROID_HOME), then start an emulator")
    serials = online_serials()
    if not serials:
        raise DeviceError("No Android device is connected: start an emulator or plug in a phone (check `adb devices`)")
    return Adb(serials[0], adb)
