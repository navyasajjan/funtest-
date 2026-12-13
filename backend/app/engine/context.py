"""What an engine handler gets: the run, and ways to report back (log, progress, events, abort)."""
import json
import time
from typing import Any

import psycopg

from app.core.config import get_settings
from app.core.db import transaction
from app.events import repo as events
from app.runs import queue


class Aborted(Exception):
    """Raised inside a handler when the run was asked to stop."""


class RunContext:
    LOG_FLUSH_S = 0.5  # log lines go out in batches, so a chatty run can't flood the WebSocket

    def __init__(self, run: dict[str, Any]):
        self.run = run
        self.id: int = run["id"]
        self.params: dict[str, Any] = run["params"] or {}
        self.abort_requested = False
        self._lines: list[str] = []
        self._last_flush = time.monotonic()
        self._secrets: list[str] = []
        self.paused = False
        self._seq: int | None = None  # actions recorded by this run, continued after a restart

    def add_secret(self, value: str | None) -> None:
        """Never let this value reach a log line or an event (defence in depth: nothing should print it anyway)."""
        if value and len(value) >= 3:
            self._secrets.append(value)

    def scrub(self, text: str) -> str:
        for s in self._secrets:
            text = text.replace(s, "•••")
        return text

    def emit(self, type_: str, payload: dict[str, Any]) -> None:
        if self._secrets:
            payload = json.loads(self.scrub(json.dumps(payload)))
        with transaction() as con:
            events.emit(con, self.id, type_, payload)

    def log(self, line: str) -> None:
        self._lines.append(self.scrub(line))
        if time.monotonic() - self._last_flush >= self.LOG_FLUSH_S:
            self.flush()

    def flush(self) -> None:
        if self._lines:
            lines, self._lines = self._lines, []
            self.emit("log", {"lines": lines})
        self._last_flush = time.monotonic()

    def progress(self, done: int, total: int) -> None:
        self.flush()
        queue.progress(self.id, done, total)

    def wait_for_otp(self, prompt: str) -> str | None:
        """Ask the person watching for a one-time code and wait for it (it arrives by NOTIFY, never stored).
        Returns None on timeout or abort."""
        deadline = time.monotonic() + get_settings().otp_wait_s
        with psycopg.connect(get_settings().database_url, autocommit=True) as con:
            con.execute(f"LISTEN {queue.otp_channel(self.id)}")  # listening before we ask, so no code is missed
            queue.set_waiting(self.id, True)
            self.emit("otp_required", {"prompt": prompt, "wait_s": int(get_settings().otp_wait_s)})
            self.flush()
            try:
                while time.monotonic() < deadline and not self.abort_requested:
                    for note in con.notifies(timeout=2.0, stop_after=1):
                        self.add_secret(note.payload)
                        return note.payload
            finally:
                queue.set_waiting(self.id, False)
        return None

    def wait_for_help(self, prompt: str, screen: bytes | None, choices: list[dict[str, str]], shot_path) -> str | None:
        """Show a person the screen the run is stuck on and wait for what to press (an element id, or its words).
        Returns None on timeout or abort. Answers are not secret, but are still scrubbed like everything else."""
        if screen:
            shot_path.write_bytes(screen)
        deadline = time.monotonic() + get_settings().otp_wait_s
        with psycopg.connect(get_settings().database_url, autocommit=True) as con:
            con.execute(f"LISTEN {queue.help_channel(self.id)}")
            queue.set_waiting(self.id, True)
            self.emit("help_required", {"prompt": prompt, "choices": choices[:40], "has_screen": bool(screen),
                                        "wait_s": int(get_settings().otp_wait_s)})
            self.flush()
            try:
                while time.monotonic() < deadline and not self.abort_requested:
                    for note in con.notifies(timeout=2.0, stop_after=1):
                        self.emit("help_answered", {"answer": self.scrub(note.payload)})
                        return note.payload
            finally:
                queue.set_waiting(self.id, False)
        return None

    def check_abort(self) -> None:
        """Stop if asked to; while paused, wait here (between two actions) until resumed or stopped."""
        self.wait_if_paused()
        if self.abort_requested:
            raise Aborted()

    def should_stop(self) -> bool:
        """For loops that stop on their own: waits while paused, then says whether to stop."""
        self.wait_if_paused()
        return self.abort_requested

    def wait_if_paused(self) -> None:
        if self.paused and not self.abort_requested:
            self.log("Paused")
            self.flush()
            while self.paused and not self.abort_requested:
                time.sleep(0.5)
            if not self.abort_requested:
                self.log("Resumed")

    def record(self, app_id: int, action: dict[str, Any]) -> int:
        """Save one action the moment it happens (see discovery.repo.add_action) and tell the live view."""
        from app.discovery import repo as knowledge  # the engine package must not import the API packages at load
        with transaction() as con:
            if self._seq is None:
                self._seq = con.execute("SELECT coalesce(max(seq), 0) AS n FROM actions WHERE run_id = %s",
                                        (self.id,)).fetchone()["n"]
            self._seq += 1
            action = json.loads(self.scrub(json.dumps(action, default=str)))
            aid = knowledge.add_action(con, self.id, app_id, self._seq, action, get_settings().runs_dir)
        self.emit("action", {"id": aid, "seq": self._seq, "kind": action.get("kind"), "phase": action.get("phase"),
                             "element": (action.get("element") or {}).get("name", ""), "status": action.get("status", "interacted"),
                             "reason": action.get("reason", ""), "has_after": bool(action.get("after_shot"))})
        return aid
