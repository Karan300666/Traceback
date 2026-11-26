from collections.abc import AsyncIterator
from typing import Any

from pgvector.psycopg import register_vector_async
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

_settings = get_settings()

engine = create_async_engine(
    _settings.database_url.get_secret_value(),
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=5,
    connect_args={"prepare_threshold": None},
)


@event.listens_for(engine.sync_engine, "connect")
def _register_vector(dbapi_connection: Any, connection_record: Any) -> None:
    # Teaches the psycopg driver how to read and write pgvector's vector type.
    dbapi_connection.run_async(register_vector_async)


SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session