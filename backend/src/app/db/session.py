from collections.abc import AsyncIterator
from typing import Any

from pgvector.psycopg import register_vector_async
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

_settings = get_settings()

# No pre-ping: it costs a round trip on every checkout (about 300 ms to a remote database).
# Instead connections are replaced after 240 s, before Neon suspends an idle compute (5 min),
# so a pooled connection is never older than the server side of it.
engine = create_async_engine(
    _settings.database_url.get_secret_value(),
    pool_pre_ping=False,
    pool_recycle=240,
    pool_size=5,
    max_overflow=5,
    connect_args={"prepare_threshold": None},
)

# Same pool, but every statement commits on its own: no BEGIN / COMMIT round trips. Only for
# work that is a single statement (reads, or one statement that writes atomically); anything
# that needs several statements to succeed together uses SessionLocal.
autocommit_engine = engine.execution_options(isolation_level="AUTOCOMMIT")


@event.listens_for(engine.sync_engine, "connect")
def _register_vector(dbapi_connection: Any, connection_record: Any) -> None:
    # Teaches the psycopg driver how to read and write pgvector's vector type.
    dbapi_connection.run_async(register_vector_async)


SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
SingleStatementSession = async_sessionmaker(autocommit_engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session