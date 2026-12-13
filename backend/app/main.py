"""The API app. Run: uvicorn app.main:app --host 127.0.0.1 --port 8000 (from backend/)."""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core import db
from app.core.config import get_settings
from app.core.security import CLIENT_HEADER, RequireClientHeader
from app.events.hub import EventHub
from app.events.ws import router as ws_router
from app.projects.router import router as projects_router
from app.runs.router import router as runs_router
from app.apps.router import router as apps_router
from app.testcases.router import router as cases_router
from app.results.router import router as results_router
from app.logins.router import router as logins_router
from app.apps.upload import router as upload_router
from app.discovery.router import router as discovery_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    db.open_pool(settings.database_url)
    app.state.hub = EventHub(settings.database_url)
    await app.state.hub.start()
    yield
    await app.state.hub.stop()
    db.close_pool()


def create_app() -> FastAPI:
    app = FastAPI(title="AI Functional Testing Platform", lifespan=lifespan)
    app.add_middleware(RequireClientHeader)
    app.add_middleware(CORSMiddleware, allow_origins=get_settings().origins, allow_credentials=True,
                       allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Content-Type", CLIENT_HEADER])

    @app.get("/api/health")
    def health() -> dict:
        with db.transaction() as con:
            con.execute("SELECT 1")
        return {"ok": True}

    app.include_router(projects_router)
    app.include_router(runs_router)
    app.include_router(apps_router)
    app.include_router(cases_router)
    app.include_router(results_router)
    app.include_router(logins_router)
    app.include_router(upload_router)
    app.include_router(discovery_router)
    app.include_router(ws_router)
    return app


app = create_app()
