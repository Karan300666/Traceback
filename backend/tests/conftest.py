"""Shared fixtures.

Tests run against their own database, `traceback_test` in the local Postgres container
(docker-compose.yml), and Redis database 1 of the local Redis container, never the databases in
DATABASE_URL / REDIS_URL. The database is dropped, recreated and migrated at the start of every
run. Override with TEST_DATABASE_URL and TEST_REDIS_URL (the compose `tools` service does);
both must point at a local server, and the database name must end in `_test`.
"""

import asyncio
import os
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import psycopg
import pytest
from sqlalchemy import delete
from sqlalchemy.engine import URL, make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]
LOCAL_HOSTS = {"localhost", "127.0.0.1", "postgres", "redis"}


def _test_database_url() -> URL:
    url = make_url(
        os.environ.get(
            "TEST_DATABASE_URL",
            "postgresql+psycopg://traceback:traceback@localhost:5433/traceback_test",
        )
    )
    if url.host not in LOCAL_HOSTS or not (url.database or "").endswith("_test"):
        raise pytest.UsageError(
            "TEST_DATABASE_URL must point at a local Postgres (localhost or the compose "
            "`postgres` service) and a database whose name ends in _test: tests drop and "
            "recreate it."
        )
    return url.set(drivername="postgresql+psycopg")


def _test_redis_url() -> str:
    url = os.environ.get("TEST_REDIS_URL", "redis://localhost:6380/1")
    if urlsplit(url).hostname not in LOCAL_HOSTS:
        raise pytest.UsageError("TEST_REDIS_URL must point at a local Redis.")
    return url


TEST_DATABASE_URL = _test_database_url()

# Set before any app import: settings and Logfire are configured at import time, and variables
# set here win over backend/.env.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL.render_as_string(hide_password=False)
os.environ["QUEUE_DATABASE_URL"] = TEST_DATABASE_URL.set(drivername="postgresql").render_as_string(
    hide_password=False
)
os.environ["REDIS_URL"] = _test_redis_url()
# Never send test traces to Logfire, even when an env file has a token.
os.environ["LOGFIRE_TOKEN"] = ""
# Tests never call OpenAI or Google (calls are faked); settings still require values to load.
os.environ.setdefault("OPENAI_API_KEY", "sk-test-not-used")
os.environ.setdefault("AUTH_SECRET", "test-auth-secret-not-used-anywhere-else-0123456789")
os.environ.setdefault("INTERNAL_API_KEY", "test-internal-key")
os.environ.setdefault("ENCRYPTION_KEYS", "dGVzdC1rZXktbm90LXVzZWQtYW55d2hlcmUtZWxzZTA=")
os.environ.setdefault("GOOGLE_CLIENT_ID", "test-google-client-id")
os.environ.setdefault("GOOGLE_CLIENT_SECRET", "test-google-client-secret")
os.environ.setdefault("GOOGLE_REDIRECT_URI", "http://localhost:3000/connect/gmail/callback")
# The connect-flow tests need Notion and Jira to count as configured.
os.environ.setdefault("NOTION_CLIENT_ID", "test-notion-client-id")
os.environ.setdefault("NOTION_CLIENT_SECRET", "test-notion-client-secret")
os.environ.setdefault("JIRA_CLIENT_ID", "test-jira-client-id")
os.environ.setdefault("JIRA_CLIENT_SECRET", "test-jira-client-secret")

from app.api.deps import Principal, get_current_principal
from app.core import redis as redis_module
from app.db.models import User
from app.db.session import SessionLocal, engine
from app.main import app


def pytest_sessionstart(session: pytest.Session) -> None:
    """Start every run from an empty, fully migrated test database."""
    admin = TEST_DATABASE_URL.set(drivername="postgresql", database="postgres")
    name = TEST_DATABASE_URL.database
    try:
        with psycopg.connect(admin.render_as_string(hide_password=False), autocommit=True) as conn:
            conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            conn.execute(f'CREATE DATABASE "{name}"')
    except psycopg.OperationalError as exc:
        raise pytest.UsageError(
            f"Cannot reach the test Postgres at {TEST_DATABASE_URL.host}:{TEST_DATABASE_URL.port}."
            " Start it with `.\\dev.ps1 up` (or `make up`)."
        ) from exc
    # In its own process: alembic's env.py configures logging and runs its own event loop.
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=os.environ,
        check=True,
        stdout=subprocess.DEVNULL,
    )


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
