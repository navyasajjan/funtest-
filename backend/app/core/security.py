"""Request guards.

shortcut: single-user, localhost-only for now (PLAN §11 decision 5). Writes need the X-FT-Client header: a
plain cross-site form or <img> cannot send it, and CORS only lets our own origins add it, which blocks CSRF.
WebSockets are not covered by CORS, so they check Origin themselves. Upgrade to real logins before the API
listens on anything but 127.0.0.1.
"""
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.config import get_settings

CLIENT_HEADER = "X-FT-Client"
WRITES = {"POST", "PUT", "PATCH", "DELETE"}


class RequireClientHeader(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.method in WRITES and request.headers.get(CLIENT_HEADER) != "1":
            return JSONResponse({"detail": f"missing {CLIENT_HEADER} header"}, status_code=403)
        return await call_next(request)


def origin_allowed(origin: str | None) -> bool:
    return origin is not None and origin in get_settings().origins
