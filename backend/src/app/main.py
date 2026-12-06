import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

import structlog
from fastapi import FastAPI

from app.agent.router import example_index
from app.api.routes import auth, chat, connections, conversations, health, memories, ws
from app.core.config import get_settings, is_production
from app.core.observability import instrument_api, setup_observability
from app.core.security_headers import SecurityHeadersMiddleware
from app.db.session import engine
from app.jobs.queue import queue

setup_observability("traceback-api")
log = structlog.get_logger()


async def _warm_router() -> None:
    """Embed the router's examples now, so the first question does not wait for it."""
    try:
        await example_index()
    except Exception:
        log.exception("router_warmup_failed")  # retried on the first question


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    warmup = asyncio.create_task(_warm_router())
    async with queue.open_async():
        yield
    warmup.cancel()
    with suppress(asyncio.CancelledError):
        await warmup
    await engine.dispose()


# The interactive docs and the OpenAPI schema are for development only.
_docs = not is_production(get_settings().environment)
app = FastAPI(
    title="Traceback API",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if _docs else None,
    redoc_url="/redoc" if _docs else None,
    openapi_url="/openapi.json" if _docs else None,
)
instrument_api(app)
app.add_middleware(SecurityHeadersMiddleware)
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(chat.router)
app.include_router(memories.router)
app.include_router(connections.router)
app.include_router(ws.router)
app.include_router(conversations.router)
