"""The connection pool: idle connections are pinged before use, busy ones are not, and a dead
one is replaced instead of failing the request. Uses the test database (conftest.py)."""

from typing import Any

import pytest
from sqlalchemy import text

from app.db import session as db


class PingSpy:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, fail_first: bool = False) -> None:
        self.calls = 0
        self.fail_first = fail_first
        self._real = db.engine.dialect.do_ping
        monkeypatch.setattr(db.engine.dialect, "do_ping", self.ping)

    def ping(self, dbapi_connection: Any) -> bool:
        self.calls += 1
        if self.fail_first and self.calls == 1:
            raise OSError("server closed the connection")
        return bool(self._real(dbapi_connection))


async def _select_one() -> int:
    async with db.SingleStatementSession() as session:
        return int((await session.execute(text("select 1"))).scalar_one())


async def test_a_connection_in_use_is_not_pinged(monkeypatch: pytest.MonkeyPatch) -> None:
    spy = PingSpy(monkeypatch)
    await _select_one()
    await _select_one()  # checked in a moment ago: no ping
    assert spy.calls == 0


async def test_an_idle_connection_is_pinged_before_use(monkeypatch: pytest.MonkeyPatch) -> None:
    await _select_one()
    spy = PingSpy(monkeypatch)
    monkeypatch.setattr(db, "IDLE_PING_SECONDS", 0.0)  # everything counts as idle
    assert await _select_one() == 1
    assert spy.calls == 1


async def test_a_dead_idle_connection_is_replaced(monkeypatch: pytest.MonkeyPatch) -> None:
    await _select_one()
    spy = PingSpy(monkeypatch, fail_first=True)
    monkeypatch.setattr(db, "IDLE_PING_SECONDS", 0.0)
    assert await _select_one() == 1  # the request still succeeds, on a new connection
    assert spy.calls >= 1


async def test_vector_types_are_looked_up_once(monkeypatch: pytest.MonkeyPatch) -> None:
    await _select_one()
    assert db._type_infos is not None and len(db._type_infos) >= 2  # vector and bit at least
    looked_up: list[str] = []
    real_fetch = db.TypeInfo.fetch

    async def fetch(conn: Any, name: str) -> Any:
        looked_up.append(name)
        return await real_fetch(conn, name)

    monkeypatch.setattr(db.TypeInfo, "fetch", fetch)
    await db.engine.dispose()  # the next query opens a new connection
    assert await _select_one() == 1
    assert looked_up == []  # the new connection reused the cached types
