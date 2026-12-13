"""GET /ws/projects/{project_id}/runs/{run_id}?since=<event id>

Sends every event after `since` (replay), then new ones as they happen, as JSON
{"id", "type", "payload", "at"}. Closes with 1000 after the run's final state, 1008 for a foreign Origin,
4404 for a run that is not in this project.
"""
import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from app.core.db import transaction
from app.core.security import origin_allowed
from app.events import repo as events
from app.runs import repo as runs

router = APIRouter()

END_STATES = {"done", "aborted", "error"}
SAFETY_POLL_S = 5.0  # re-read even without a wake-up, in case the listener missed a notify


def _run_exists(project_id: int, run_id: int) -> bool:
    with transaction() as con:
        return runs.get(con, project_id, run_id) is not None


def _events_after(run_id: int, after: int) -> list[dict]:
    with transaction() as con:
        return events.since(con, run_id, after)


@router.websocket("/ws/projects/{project_id}/runs/{run_id}")
async def run_socket(ws: WebSocket, project_id: int, run_id: int, since: int = 0) -> None:
    if not origin_allowed(ws.headers.get("origin")):
        await ws.close(code=1008)
        return
    if not await run_in_threadpool(_run_exists, project_id, run_id):
        await ws.close(code=4404)
        return
    await ws.accept()
    hub = ws.app.state.hub
    wake = hub.subscribe(run_id)  # subscribe before the replay, so nothing slips between the two
    last = since
    try:
        while True:
            for ev in await run_in_threadpool(_events_after, run_id, last):
                await ws.send_json({"id": ev["id"], "type": ev["type"], "payload": ev["payload"], "at": ev["at"].isoformat()})
                last = ev["id"]
                if ev["type"] == "state" and ev["payload"].get("state") in END_STATES:
                    await ws.close(code=1000)
                    return
            try:
                await asyncio.wait_for(wake.get(), timeout=SAFETY_POLL_S)
            except TimeoutError:
                pass
    except WebSocketDisconnect:
        pass
    finally:
        hub.unsubscribe(run_id, wake)
