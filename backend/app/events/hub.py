"""One LISTEN connection per API process; wakes the WebSockets watching a run when its events arrive.

Subscribers get a wake-up, not the event: the socket then reads every event after the last one it sent, so
wake-ups can be merged or lost (listener reconnect) without losing or duplicating events.
The listener is a thread with a plain connection: psycopg's async mode can't run on Windows' default event loop.
"""
import asyncio
import json
import logging
import threading
from collections import defaultdict

import psycopg

from app.events.repo import CHANNEL

log = logging.getLogger(__name__)


class EventHub:
    def __init__(self, url: str):
        self._url = url
        self._subs: dict[int, set[asyncio.Queue[None]]] = defaultdict(set)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.listening = threading.Event()

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._thread = threading.Thread(target=self._listen, name="event-hub", daemon=True)
        self._thread.start()

    async def stop(self) -> None:
        self._stop.set()
        if self._thread:
            await asyncio.to_thread(self._thread.join, 5)

    def subscribe(self, run_id: int) -> asyncio.Queue[None]:
        q: asyncio.Queue[None] = asyncio.Queue(maxsize=1)
        self._subs[run_id].add(q)
        return q

    def unsubscribe(self, run_id: int, q: asyncio.Queue[None]) -> None:
        self._subs[run_id].discard(q)
        if not self._subs[run_id]:
            del self._subs[run_id]

    def _wake(self, run_id: int) -> None:
        """Runs on the event loop."""
        for q in list(self._subs.get(run_id, ())):
            if q.empty():  # one pending wake-up is enough
                q.put_nowait(None)

    def _wake_all(self) -> None:
        for run_id in list(self._subs):
            self._wake(run_id)

    def _listen(self) -> None:
        while not self._stop.is_set():
            try:
                with psycopg.connect(self._url, autocommit=True) as con:
                    con.execute(f"LISTEN {CHANNEL}")
                    self.listening.set()
                    while not self._stop.is_set():
                        for note in con.notifies(timeout=1.0):
                            run_id = int(json.loads(note.payload)["run_id"])
                            self._loop.call_soon_threadsafe(self._wake, run_id)
            except Exception:
                self.listening.clear()
                if self._stop.is_set():
                    return
                log.exception("event listener lost its connection; reconnecting")
                self._loop.call_soon_threadsafe(self._wake_all)  # sockets re-read, in case a notify was missed
                self._stop.wait(1)
