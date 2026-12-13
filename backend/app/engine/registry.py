"""Run kinds → handlers. Phases add kinds here (discover, generate, execute, login …)."""
import time
from collections.abc import Callable

from app.engine.context import RunContext
from app.engine import exploring
from app.engine.web import handlers as web

Handler = Callable[[RunContext], None]


def ping(ctx: RunContext) -> None:
    """A run that does nothing but report: proves queue → worker → events → WebSocket end to end."""
    steps = int(ctx.params.get("steps", 3))
    pause = float(ctx.params.get("pause_s", 0.2))
    for n in range(1, steps + 1):
        ctx.check_abort()
        ctx.log(f"step {n} of {steps}")
        time.sleep(pause)
        ctx.progress(n, steps)
    ctx.log("ping finished")


HANDLERS: dict[str, Handler] = {"ping": ping, "discover": web.discover, "execute": web.execute, "full": web.full, "login": web.login,
                                "levels": web.levels, "explore": exploring.explore_run, "replay": exploring.replay_run}
NEEDS_ENVIRONMENT = {"discover", "execute", "full", "login", "levels", "explore", "replay"}
