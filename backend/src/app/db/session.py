import time
from collections.abc import AsyncIterator, Callable
from typing import Any

from pgvector.psycopg.bit import register_bit_info
from pgvector.psycopg.halfvec import register_halfvec_info
from pgvector.psycopg.sparsevec import register_sparsevec_info
from pgvector.psycopg.vector import register_vector_info
from psycopg import AsyncConnection
from psycopg.types import TypeInfo
from sqlalchemy import event, exc
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

_settings = get_settings()

# A pooled connection is checked with a ping only after it sat idle for this long. Busy
# connections skip it (a ping is a round trip, about 300 ms to a remote database); idle ones
# may have been closed by the server (Neon suspends an idle compute after 5 minutes), and a
# failed ping makes the pool open a new connection instead of failing the request.
IDLE_PING_SECONDS = 30.0

engine = create_async_engine(
    _settings.database_url.get_secret_value(),
    # Connections are kept, not replaced on a timer: opening one costs several round trips
    # (TCP, TLS, authentication), seconds to a remote database. See _ping_if_idle instead.
    pool_pre_ping=False,
    pool_size=5,
    max_overflow=5,
    connect_args={"prepare_threshold": None},
)

# Same pool, but every statement commits on its own: no BEGIN / COMMIT round trips. Only for
# work that is a single statement (reads, or one statement that writes atomically); anything
# that needs several statements to succeed together uses SessionLocal.
autocommit_engine = engine.execution_options(isolation_level="AUTOCOMMIT")


# pgvector's types, looked up once per process: the type ids do not change, and looking them
# up costs four queries on every new connection.
_TYPES: list[tuple[str, Callable[[Any, TypeInfo], None]]] = [
    ("vector", register_vector_info),
    ("bit", register_bit_info),
    ("halfvec", register_halfvec_info),
    ("sparsevec", register_sparsevec_info),
]
_type_infos: list[tuple[Callable[[Any, TypeInfo], None], TypeInfo]] | None = None


async def _register_vector_types(conn: AsyncConnection[Any]) -> None:
    global _type_infos
    if _type_infos is None:
        infos = []
        for name, register in _TYPES:
            info = await TypeInfo.fetch(conn, name)
            if info is None and name == "vector":
                raise RuntimeError("the pgvector extension is not installed in this database")
            if info is not None:
                infos.append((register, info))
        _type_infos = infos
    for register, info in _type_infos:
        register(conn, info)


@event.listens_for(engine.sync_engine, "connect")
def _register_vector(dbapi_connection: Any, connection_record: Any) -> None:
    # Teaches the psycopg driver how to read and write pgvector's vector type.
    dbapi_connection.run_async(_register_vector_types)


@event.listens_for(engine.sync_engine, "checkin")
def _mark_idle(dbapi_connection: Any, connection_record: Any) -> None:
    connection_record.info["idle_since"] = time.monotonic()


@event.listens_for(engine.sync_engine, "checkout")
def _ping_if_idle(dbapi_connection: Any, connection_record: Any, connection_proxy: Any) -> None:
    """Ping a connection that sat idle; if it is dead, the pool replaces it (DisconnectionError
    makes the pool retry with a new connection)."""
    idle_since = connection_record.info.get("idle_since")
    if idle_since is None or time.monotonic() - idle_since < IDLE_PING_SECONDS:
        return
    try:
        engine.dialect.do_ping(dbapi_connection)  # in autocommit: opens no transaction
    except Exception as error:
        raise exc.DisconnectionError("idle connection was closed") from error


SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
SingleStatementSession = async_sessionmaker(autocommit_engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session
