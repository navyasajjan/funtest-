"""The worker: claims queued runs and runs their engine handler. Start several for parallel projects.

Run: python -m app.worker [--name w1]   (from backend/)
"""
import argparse
import logging
import os
import socket
import threading
import time

from app.core import db
from app.core.config import get_settings
from app.engine.context import Aborted, RunContext
from app.engine.registry import HANDLERS
from app.runs import queue, retention

log = logging.getLogger("worker")


def _keep_alive(ctx: RunContext, stop: threading.Event, every_s: float) -> None:
    while not stop.wait(every_s):
        abort, ctx.paused = queue.heartbeat(ctx.id)
        if abort:
            ctx.abort_requested = True


def run_one(worker: str, heartbeat_s: float | None = None) -> int | None:
    """Claim one run and carry it to an end state. Returns its id, or None if nothing was runnable."""
    run = queue.claim(worker)
    if not run:
        return None
    ctx = RunContext(run)
    stop = threading.Event()
    beat = threading.Thread(target=_keep_alive, args=(ctx, stop, heartbeat_s or get_settings().heartbeat_s), daemon=True)
    beat.start()
    try:
        handler = HANDLERS.get(run["kind"])
        if handler is None:
            raise ValueError(f"no handler for run kind '{run['kind']}'")
        handler(ctx)
        ctx.flush()
        queue.finish(ctx.id, "done")
    except Aborted:
        ctx.log("aborted on request")
        ctx.flush()
        queue.finish(ctx.id, "aborted")
    except Exception as e:  # a broken handler ends its own run, never the worker
        log.exception("run %s failed", ctx.id)
        ctx.log(f"error: {e}")
        ctx.flush()
        queue.finish(ctx.id, "error", str(e)[:2000])
    finally:
        stop.set()
        beat.join()
    return ctx.id


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--name", default=f"{socket.gethostname()}-{os.getpid()}")
    p.add_argument("--idle-s", type=float, default=1.0)
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    settings = get_settings()
    db.open_pool(settings.database_url)
    log.info("worker %s started", args.name)
    next_purge = 0.0
    try:
        while True:
            if time.monotonic() > next_purge:  # hourly: drop evidence older than each project keeps it
                next_purge = time.monotonic() + 3600
                if cleaned := retention.purge():
                    log.info("removed old evidence of runs %s", cleaned)
            if reaped := queue.reap_stale(settings.stale_after_s):
                log.warning("marked stale runs as error: %s", reaped)
            if run_one(args.name) is None:
                time.sleep(args.idle_s)
    except KeyboardInterrupt:
        log.info("worker %s stopping", args.name)
    finally:
        db.close_pool()


if __name__ == "__main__":
    main()
