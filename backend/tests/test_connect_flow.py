"""Connecting a source: the OAuth state round trip, for Notion (no PKCE) and Gmail (PKCE)."""

import uuid
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest

from app.core.config import get_settings
from app.db.models import Provider
from app.services import connections, oauth_state


class FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    async def set(self, key: str, value: str, ex: int) -> None:
        self.data[key] = value

    async def eval(self, script: str, numkeys: int, key: str) -> str | None:
        return self.data.pop(key, None)  # the GET-and-DEL script


@pytest.fixture
def redis(monkeypatch: pytest.MonkeyPatch) -> FakeRedis:
    fake = FakeRedis()
    monkeypatch.setattr(oauth_state, "get_redis", lambda: fake)
    settings = get_settings()
    monkeypatch.setattr(settings, "notion_client_id", "notion-client-id")
    monkeypatch.setattr(settings, "notion_redirect_uri", "http://localhost:3000/connect/notion/callback")
    return fake


def _state_from(url: str) -> dict[str, list[str]]:
    return parse_qs(urlparse(url).query)


async def test_notion_connect_starts_without_a_pkce_verifier(redis: FakeRedis) -> None:
    # Was a 500: the state model required a verifier string and Notion has none.
    user = uuid.uuid4()
    url = await connections.start_connect(user, Provider.NOTION)

    assert url.startswith(connections.NOTION_AUTH_URL)
    query = _state_from(url)
    assert query["client_id"] == ["notion-client-id"]
    assert query["redirect_uri"] == ["http://localhost:3000/connect/notion/callback"]
    assert query["owner"] == ["user"]

    saved = await oauth_state.pop_state(query["state"][0])
    assert saved is not None
    assert (saved.user_id, saved.provider, saved.code_verifier) == (user, Provider.NOTION, None)


async def test_notion_connect_completes(redis: FakeRedis, monkeypatch: pytest.MonkeyPatch) -> None:
    user = uuid.uuid4()
    url = await connections.start_connect(user, Provider.NOTION)
    state = _state_from(url)["state"][0]
    grant = connections.TokenGrant(access_token="tok", refresh_token=None, expires_at=None, account_label="WS")
    stored: list[Any] = []

    async def fake_exchange(code: str) -> connections.TokenGrant:
        assert code == "the-code"
        return grant

    async def fake_store(user_id: uuid.UUID, provider: Provider, g: connections.TokenGrant) -> str:
        stored.append((user_id, provider, g))
        return "connection"

    monkeypatch.setattr(connections, "_exchange_notion", fake_exchange)
    monkeypatch.setattr(connections, "_store", fake_store)

    assert await connections.complete_connect(user, Provider.NOTION, "the-code", state) == "connection"
    assert stored == [(user, Provider.NOTION, grant)]


@pytest.mark.parametrize("who", ["other_user", "other_provider", "reused"])
async def test_state_is_bound_to_user_and_provider_and_works_once(
    redis: FakeRedis, monkeypatch: pytest.MonkeyPatch, who: str
) -> None:
    user = uuid.uuid4()
    state = _state_from(await connections.start_connect(user, Provider.NOTION))["state"][0]

    async def fake_exchange(code: str) -> connections.TokenGrant:
        return connections.TokenGrant(access_token="tok", refresh_token=None, expires_at=None)

    async def fake_store(*args: Any) -> str:
        return "connection"

    monkeypatch.setattr(connections, "_exchange_notion", fake_exchange)
    monkeypatch.setattr(connections, "_store", fake_store)

    if who == "reused":
        await connections.complete_connect(user, Provider.NOTION, "c", state)
        finisher, provider = user, Provider.NOTION
    else:
        finisher = uuid.uuid4() if who == "other_user" else user
        provider = Provider.GMAIL if who == "other_provider" else Provider.NOTION
    with pytest.raises(connections.ConnectFlowError) as raised:
        await connections.complete_connect(finisher, provider, "c", state)
    assert raised.value.reason == "invalid_state"


async def test_gmail_still_requires_its_pkce_verifier() -> None:
    with pytest.raises(connections.ConnectFlowError) as raised:
        await connections._exchange_gmail("code", None)
    assert raised.value.reason == "invalid_state"
