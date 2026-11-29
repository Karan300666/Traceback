"""The search cache: per user, per identical search, encrypted, purged when a source changes.

Uses the Redis in REDIS_URL with random user ids; every test purges what it wrote.
"""

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.agent.evidence import Evidence
from app.agent.nodes import retrieval
from app.agent.plan import SearchStep, Source, TimeRange
from app.core.crypto import encrypt
from app.core.redis import get_redis
from app.db.models import Connection, ConnectionStatus, Provider
from app.db.session import SessionLocal
from app.services import connections, search_cache

MakeUser = Callable[[], Awaitable[uuid.UUID]]
SECRET_TEXT = "Quarterly numbers for Zephyr"


def _step(keywords: list[str], source: Source = Source.GMAIL, time_range: TimeRange = TimeRange.ANY) -> SearchStep:
    return SearchStep(source=source, keywords=keywords, status=None, person=None, time_range=time_range)


def _item(ref: str = "gmail:1", source: Source = Source.GMAIL) -> Evidence:
    return Evidence(ref=ref, source=source, title="Q3", snippet=SECRET_TEXT, url="https://mail.google.com/x",
                    author="sam@example.com", timestamp=datetime(2026, 11, 1, tzinfo=UTC))


@pytest.fixture
async def users() -> AsyncIterator[list[str]]:
    ids = [str(uuid.uuid4()), str(uuid.uuid4())]
    yield ids
    for user_id in ids:
        await search_cache.purge(user_id)
    await get_redis().aclose()


async def test_a_cached_search_is_returned_only_to_the_same_user(users: list[str]) -> None:
    alice, bob = users
    await search_cache.put(alice, _step(["zephyr"]), [_item()])

    assert await search_cache.get(alice, _step(["zephyr"])) == [_item()]
    assert await search_cache.get(bob, _step(["zephyr"])) is None  # never across users
    assert search_cache.cache_key(alice, _step(["zephyr"])) != search_cache.cache_key(bob, _step(["zephyr"]))


async def test_the_same_search_written_differently_shares_an_entry(users: list[str]) -> None:
    alice = users[0]
    await search_cache.put(alice, _step(["Zephyr", "Q3  report"]), [_item()])

    assert await search_cache.get(alice, _step(["q3 report", "zephyr"])) == [_item()]
    assert await search_cache.get(alice, _step(["zephyr", "q3 report"], time_range=TimeRange.LAST_7_DAYS)) is None
    assert await search_cache.get(alice, _step(["zephyr", "q3 report"], source=Source.NOTION)) is None


async def test_keys_hold_no_query_text_and_values_are_encrypted(users: list[str]) -> None:
    alice = users[0]
    step = _step(["zephyr"])
    await search_cache.put(alice, step, [_item()])

    key = search_cache.cache_key(alice, step)
    assert "zephyr" not in key.lower() and key.startswith(f"search:{alice}:gmail:")
    raw = await get_redis().get(key)
    assert raw is not None and SECRET_TEXT not in raw and "Zephyr" not in raw
    assert 0 < await get_redis().ttl(key) <= 60


async def test_purge_removes_one_source_of_one_user(users: list[str]) -> None:
    alice, bob = users
    await search_cache.put(alice, _step(["a"]), [_item()])
    await search_cache.put(alice, _step(["a"], source=Source.NOTION), [_item("notion:1", Source.NOTION)])
    await search_cache.put(bob, _step(["a"]), [_item()])

    assert await search_cache.purge(alice, "gmail") == 1

    assert await search_cache.get(alice, _step(["a"])) is None
    assert await search_cache.get(alice, _step(["a"], source=Source.NOTION)) is not None
    assert await search_cache.get(bob, _step(["a"])) is not None


async def test_a_broken_entry_or_redis_is_a_miss(users: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    alice = users[0]
    step = _step(["zephyr"])
    await get_redis().set(search_cache.cache_key(alice, step), encrypt("not json"), ex=60)
    assert await search_cache.get(alice, step) is None

    def broken() -> Any:
        raise ConnectionError("redis down")

    monkeypatch.setattr(search_cache, "get_redis", broken)
    assert await search_cache.get(alice, step) is None
    await search_cache.put(alice, step, [_item()])  # does not raise


async def test_fetch_source_reuses_results_for_the_same_user_only(
    users: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    alice, bob = users
    searched_for: list[str] = []

    async def fake_token(user_id: uuid.UUID, provider: Provider) -> str:
        return f"token-{user_id}"

    async def fake_search(step: SearchStep, token: str) -> list[Evidence]:
        searched_for.append(token)
        return [_item(f"gmail:{token}")]

    monkeypatch.setattr(retrieval, "get_valid_access_token", fake_token)
    monkeypatch.setattr(retrieval, "search_gmail", fake_search)
    step = _step(["zephyr"])

    first = await retrieval.fetch_source({"step": step, "user_id": alice})
    again = await retrieval.fetch_source({"step": step, "user_id": alice})
    other = await retrieval.fetch_source({"step": step, "user_id": bob})

    assert searched_for == [f"token-{alice}", f"token-{bob}"]  # alice's second search came from the cache
    assert again["evidence"] == first["evidence"]
    assert other["evidence"][0].ref == f"gmail:token-{bob}"


async def test_disconnecting_a_source_purges_its_cached_results(
    make_user: MakeUser, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user()
    async with SessionLocal() as session:
        session.add(Connection(
            user_id=user, provider=Provider.GMAIL, status=ConnectionStatus.ACTIVE, account_label="x",
            access_token_enc=encrypt("a"), refresh_token_enc=encrypt("r"),
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        ))
        await session.commit()

    async def no_revoke(conn: Connection) -> None:
        pass

    monkeypatch.setattr(connections, "_revoke_at_provider", no_revoke)
    await search_cache.put(user, _step(["zephyr"]), [_item()])

    assert await connections.disconnect(user, Provider.GMAIL)

    assert await search_cache.get(user, _step(["zephyr"])) is None
    await get_redis().aclose()
