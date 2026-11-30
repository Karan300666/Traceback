"""Refresh-token rotation: a token is used once, a racing duplicate within the grace window
still works, and an old token coming back later is treated as stolen (the session ends)."""

import uuid
from collections.abc import Awaitable, Callable

import httpx
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import AuthSession, User
from app.db.session import SessionLocal
from app.services import sessions
from app.services.revocation import is_access_revoked

MakeUser = Callable[[], Awaitable[uuid.UUID]]


async def _login(user_id: uuid.UUID) -> sessions.IssuedTokens:
    async with SessionLocal() as db:
        user = await db.get(User, user_id)
        assert user is not None
        return await sessions.start_session(db, user)


async def _refresh(raw: str) -> sessions.IssuedTokens:
    async with SessionLocal() as db:
        return await sessions.refresh(db, raw)


async def _session_of(user_id: uuid.UUID) -> AuthSession:
    async with SessionLocal() as db:
        return (await db.execute(select(AuthSession).where(AuthSession.user_id == user_id))).scalar_one()


async def test_refresh_rotates_the_token(make_user: MakeUser) -> None:
    user = await make_user()
    first = await _login(user)
    assert first.refresh_token is not None

    rotated = await _refresh(first.refresh_token)

    assert rotated.refresh_token is not None and rotated.refresh_token != first.refresh_token
    assert (await _refresh(rotated.refresh_token)).refresh_token is not None  # the new one works


async def test_a_racing_duplicate_within_the_grace_window_gets_an_access_token_only(make_user: MakeUser) -> None:
    user = await make_user()
    first = await _login(user)
    assert first.refresh_token is not None
    await _refresh(first.refresh_token)

    again = await _refresh(first.refresh_token)  # e.g. two tabs refreshing at once

    assert again.access_token and again.refresh_token is None
    assert (await _session_of(user)).revoked_at is None


async def test_an_old_token_after_the_grace_window_ends_the_session(
    make_user: MakeUser, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user()
    first = await _login(user)
    assert first.refresh_token is not None
    rotated = await _refresh(first.refresh_token)
    assert rotated.refresh_token is not None
    monkeypatch.setattr(get_settings(), "refresh_grace_seconds", -1)  # the grace window has passed

    with pytest.raises(sessions.InvalidRefreshToken):
        await _refresh(first.refresh_token)  # reuse: treated as stolen

    auth_session = await _session_of(user)
    assert auth_session.revoked_at is not None
    assert await is_access_revoked(auth_session.id)  # its access tokens are denied at once
    with pytest.raises(sessions.InvalidRefreshToken):
        await _refresh(rotated.refresh_token)  # the newer token is dead too


async def test_the_refresh_route_answers_401_for_a_reused_token(
    make_user: MakeUser, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user()
    first = await _login(user)
    assert first.refresh_token is not None
    await _refresh(first.refresh_token)
    monkeypatch.setattr(get_settings(), "refresh_grace_seconds", -1)

    response = await client.post(
        "/auth/refresh",
        json={"refresh_token": first.refresh_token},
        headers={"X-Internal-Key": get_settings().internal_api_key.get_secret_value()},
    )

    assert response.status_code == 401  # was a 500: refresh() returned None here
