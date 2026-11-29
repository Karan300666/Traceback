import asyncio
import hmac
from dataclasses import dataclass

import httpx
import structlog
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from app.core.config import get_settings

GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"

log = structlog.get_logger()


class GoogleSignInError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class GoogleSignInNotConfigured(Exception):
    pass


@dataclass(frozen=True)
class GoogleIdentity:
    sub: str
    email: str
    name: str


# How far this machine's clock may be off from Google's. Too small and a slightly slow PC clock
# rejects every fresh token as "used too early". The token is still bound to this sign-in by
# the nonce, PKCE verifier and state.
CLOCK_SKEW_SECONDS = 120


def _verify_id_token(raw: str, audience: str) -> dict[str, object]:
    # Checks the signature against Google's published keys, plus issuer, audience and expiry.
    claims: dict[str, object] = id_token.verify_oauth2_token(
        raw, google_requests.Request(), audience, clock_skew_in_seconds=CLOCK_SKEW_SECONDS
    )
    return claims


async def exchange_code(code: str, code_verifier: str, nonce: str) -> GoogleIdentity:
    settings = get_settings()
    if not settings.google_signin_client_id or settings.google_signin_client_secret is None:
        raise GoogleSignInNotConfigured

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "code": code,
                    "client_id": settings.google_signin_client_id,
                    "client_secret": settings.google_signin_client_secret.get_secret_value(),
                    "redirect_uri": settings.google_signin_redirect_uri,
                    "grant_type": "authorization_code",
                    "code_verifier": code_verifier,
                },
            )
    except httpx.HTTPError as exc:
        log.warning("google_signin_failed", step="exchange", error=type(exc).__name__)
        raise GoogleSignInError("exchange_failed") from exc
    if response.status_code != 200:
        # Google's error code only (e.g. invalid_grant, redirect_uri_mismatch), never the body.
        error = response.json().get("error") if "json" in response.headers.get("content-type", "") else None
        log.warning("google_signin_failed", step="exchange", status=response.status_code, error=error)
        raise GoogleSignInError("exchange_failed")

    raw = response.json().get("id_token")
    if not isinstance(raw, str):
        log.warning("google_signin_failed", step="exchange", error="no_id_token")
        raise GoogleSignInError("invalid_token")
    try:
        claims = await asyncio.to_thread(_verify_id_token, raw, settings.google_signin_client_id)
    except ValueError as exc:
        # The library's message names the failed check (e.g. "Token used too early"); no token data.
        log.warning("google_signin_failed", step="verify", error=str(exc)[:120])
        raise GoogleSignInError("invalid_token") from exc

    token_nonce = claims.get("nonce")
    if not isinstance(token_nonce, str) or not hmac.compare_digest(token_nonce, nonce):
        log.warning("google_signin_failed", step="verify", error="nonce_mismatch")
        raise GoogleSignInError("invalid_token")
    if claims.get("email_verified") is not True:
        raise GoogleSignInError("email_unverified")

    sub, email = claims.get("sub"), claims.get("email")
    if not isinstance(sub, str) or not isinstance(email, str):
        raise GoogleSignInError("invalid_token")
    name = claims.get("name")
    return GoogleIdentity(
        sub=sub,
        email=email.strip().lower(),
        name=(name if isinstance(name, str) and name.strip() else email.split("@")[0])[:200],
    )