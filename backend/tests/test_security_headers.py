"""Security headers on API responses (app/core/security_headers.py)."""

import uuid
from collections.abc import Awaitable, Callable

import httpx
import pytest

from app.core.config import get_settings
from app.core.security_headers import API_CSP, HSTS

BASE_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "content-security-policy": API_CSP,
}


def assert_base_headers(response: httpx.Response) -> None:
    for name, value in BASE_HEADERS.items():
        assert response.headers.get(name) == value, name


async def test_headers_on_a_normal_route(client: httpx.AsyncClient) -> None:
    response = await client.get("/health")

    assert response.status_code == 200
    assert_base_headers(response)
    assert "cache-control" not in response.headers  # public, unauthenticated
    assert "strict-transport-security" not in response.headers  # not production


async def test_auth_route_is_never_cached(client: httpx.AsyncClient) -> None:
    # Rejected (no internal key), but an /auth response still gets every header.
    response = await client.post("/auth/login", json={})

    assert response.status_code in {401, 403, 422}
    assert_base_headers(response)
    assert response.headers["cache-control"] == "no-store"


async def test_authenticated_response_is_never_cached(
    client: httpx.AsyncClient,
    make_user: Callable[[], Awaitable[uuid.UUID]],
    sign_in: Callable[[uuid.UUID], None],
) -> None:
    sign_in(await make_user())

    response = await client.get("/connections", headers={"Authorization": "Bearer test"})

    assert response.status_code == 200
    assert_base_headers(response)
    assert response.headers["cache-control"] == "no-store"


async def test_hsts_only_in_production(client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    assert "strict-transport-security" not in (await client.get("/health")).headers

    monkeypatch.setattr(get_settings(), "environment", "production")
    response = await client.get("/health")

    assert response.headers["strict-transport-security"] == HSTS
    assert "includeSubDomains" in HSTS and "preload" not in HSTS


async def test_docs_have_no_csp_outside_production(client: httpx.AsyncClient) -> None:
    # Swagger UI loads its script from a CDN and runs an inline script: a CSP would break it.
    response = await client.get("/docs")

    assert response.status_code == 200
    assert "content-security-policy" not in response.headers
    assert response.headers["x-content-type-options"] == "nosniff"
