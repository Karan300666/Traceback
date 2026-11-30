"""Shared fixtures.

These tests use the database in DATABASE_URL (the dev database). Each test creates its own
throwaway users with random emails and deletes them afterwards; the delete cascades to their
conversations and messages, so no test data is left behind.
"""

import asyncio
import os
import sys
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator

# Never send test traces to Logfire, even when backend/.env has a token.
# Set before any app import: settings and Logfire are configured at import time.
os.environ["LOGFIRE_TOKEN"] = ""
# Tests never call OpenAI (model calls are faked); settings still require a key to load.
os.environ.setdefault("OPENAI_API_KEY", "sk-test-not-used")

import httpx
import pytest
from sqlalchemy import delete

from app.api.deps import Principal, get_current_principal
from app.core import redis as redis_module
from app.db.models import User
from app.db.session import SessionLocal, engine
from app.main import app


def pytest_asyncio_loop_factories(
    config: pytest.Config, item: pytest.Item
) -> dict[str, Callable[[], asyncio.AbstractEventLoop]]:
    # psycopg's async mode on Windows needs the selector event loop.
    if sys.platform == "win32":
        return {"selector": asyncio.SelectorEventLoop}
    return {"default": asyncio.new_event_loop}


@pytest.fixture(autouse=True)
async def _fresh_pool() -> AsyncIterator[None]:
    # Every test runs on its own event loop; pooled connections cannot cross loops.
    yield
    await engine.dispose()
    if redis_module._client is not None:  # nor can the Redis client's connections
        await redis_module._client.aclose()
        redis_module._client = None


@pytest.fixture
async def make_user() -> AsyncIterator[Callable[[], Awaitable[uuid.UUID]]]:
    created: list[uuid.UUID] = []

    async def _make() -> uuid.UUID:
        async with SessionLocal() as session:
            user = User(email=f"pytest-{uuid.uuid4().hex}@example.invalid", name="Pytest")
            session.add(user)
            await session.commit()
            created.append(user.id)
            return user.id

    yield _make

    if created:
        async with SessionLocal() as session:
            await session.execute(delete(User).where(User.id.in_(created)))
            await session.commit()


@pytest.fixture
def sign_in() -> Iterator[Callable[[uuid.UUID], None]]:
    """Choose which user the request is authenticated as.

    Only token decoding is replaced; get_current_user_id still runs as in production.
    """

    def _sign_in(user_id: uuid.UUID) -> None:
        app.dependency_overrides[get_current_principal] = lambda: Principal(
            user_id=user_id, session_id=None
        )

    yield _sign_in
    app.dependency_overrides.pop(get_current_principal, None)


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
