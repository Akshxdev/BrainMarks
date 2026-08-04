"""HTTP middleware for remote-mode token auth (P2-G1).

Localhost requests are zero-auth. Non-localhost requests (LAN IP / hostname /
tunnel) must present the configured access token as `Authorization: Bearer
<token>` or `?token=<token>`; otherwise 401. /health stays open so clients can
probe availability.
"""
import secrets
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from brainmarks.config import is_localhost_url

AUTH_EXEMPT_PATHS = ("/health", "/openapi.json", "/docs", "/redoc")


class TokenAuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        host = (request.headers.get("host") or "").strip()
        path = request.url.path

        if path in AUTH_EXEMPT_PATHS or is_localhost_url(f"http://{host}"):
            return await call_next(request)

        settings = getattr(request.app.state, "settings", None)
        expected = getattr(settings, "access_token", "") or ""
        if not expected:
            return await call_next(request)

        provided = request.headers.get("authorization", "")
        token = ""
        if provided.lower().startswith("bearer "):
            token = provided[7:].strip()
        else:
            token = (request.query_params.get("token") or "").strip()

        if not token or not secrets.compare_digest(token, expected):
            return JSONResponse(
                status_code=401,
                content={"detail": "Unauthorized: valid access token required for remote access."},
                headers={"WWW-Authenticate": "Bearer"},
            )
        return await call_next(request)
