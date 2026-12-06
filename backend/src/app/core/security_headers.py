"""Security headers on every HTTP response of the API.

A plain ASGI middleware (not Starlette's BaseHTTPMiddleware, which gets in the way of streaming
responses and context variables). WebSocket connections pass through untouched: their origin is
checked in api/routes/ws.py.

Limitation: an unhandled exception is answered by Starlette's outermost ServerErrorMiddleware,
which sits outside every user middleware, so those 500 responses carry none of these headers.
"""

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings, is_production

HSTS = "max-age=63072000; includeSubDomains"  # no preload: that needs a separate decision
API_CSP = "default-src 'none'; frame-ancestors 'none'"

# FastAPI's interactive docs: they load Swagger UI / ReDoc from a CDN with inline scripts, so
# they get no CSP. They are only served outside production (main.py turns them off there).
DOCS_PATHS = frozenset({"/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"})


def _is_auth_path(path: str) -> bool:
    return path == "/auth" or path.startswith("/auth/")


def headers_for(path: str, authenticated: bool, production: bool) -> dict[str, str]:
    headers = {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
    }
    if not (path in DOCS_PATHS and not production):
        headers["Content-Security-Policy"] = API_CSP
    if production:
        headers["Strict-Transport-Security"] = HSTS
    # Tokens, codes and personal data must never sit in a browser or proxy cache.
    if _is_auth_path(path) or authenticated:
        headers["Cache-Control"] = "no-store"
    return headers


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Every signed-in route is called with a bearer token.
        authenticated = "authorization" in Headers(scope=scope)
        extra = headers_for(scope["path"], authenticated, is_production(get_settings().environment))

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in extra.items():
                    headers[name] = value
            await send(message)

        await self.app(scope, receive, send_with_headers)
