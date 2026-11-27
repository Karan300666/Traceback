from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import auth, chat, connections, conversations, health, memories, ws
from app.core.observability import instrument_api, setup_observability
from app.db.session import engine
from app.jobs.queue import queue

setup_observability("traceback-api")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    async with queue.open_async():
        yield
    await engine.dispose()


app = FastAPI(title="Traceback API", version="0.1.0", lifespan=lifespan)
instrument_api(app)
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(chat.router)
app.include_router(memories.router)
app.include_router(connections.router)
app.include_router(ws.router)
app.include_router(conversations.router)
