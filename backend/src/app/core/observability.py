"""Pydantic Logfire tracing for the API and the worker.

What is recorded: request routes and timings, agent steps, Gemini calls (model, tokens,
latency, errors), SQL statements (no parameter values), Redis commands (no values),
outgoing HTTP calls (no bodies), background jobs, and every structlog event.

What is never recorded: question, answer, prompt or email/page text (unless
LOGFIRE_CAPTURE_LLM_CONTENT is turned on), request bodies, headers, and Redis values.
"""

import os
from collections.abc import Callable
from typing import Any

import logfire
import structlog
from fastapi import FastAPI, Request, WebSocket

from app.core.config import get_settings

_GENAI_CONTENT_ENV = "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT"
# Redacted wherever they appear, on top of Logfire's defaults (password, token, session, ...).
_EXTRA_SCRUB_PATTERNS = ["ticket", "verifier", "nonce"]

_configured = False


def setup_observability(service_name: str) -> None:
    """Configure Logfire and instrument shared libraries. Safe to call more than once."""
    global _configured
    if _configured:
        return
    _configured = True

    settings = get_settings()
    token = settings.logfire_token.get_secret_value() if settings.logfire_token else ""

    # Must be set before the Gemini instrumentation reads it.
    os.environ[_GENAI_CONTENT_ENV] = "SPAN_ONLY" if settings.logfire_capture_llm_content else "NO_CONTENT"

    logfire.configure(
        service_name=service_name,
        environment=settings.environment,
        token=token or None,
        send_to_logfire="if-token-present",
        console=False,  # structlog already prints to the terminal
        distributed_tracing=True,  # continue traces started by the Next.js server
        scrubbing=logfire.ScrubbingOptions(extra_patterns=_EXTRA_SCRUB_PATTERNS),
    )

    from app.db.session import engine  # imported here: it reads settings at import time

    # Tracing must never stop the app from starting: a failing integration is skipped.
    _instrument("sqlalchemy", lambda: logfire.instrument_sqlalchemy(
        engine=engine,
        # The integration declares support up to SQLAlchemy 2.0; verified to work on 2.1
        # (spans emitted, no parameter values recorded).
        skip_dep_check=True,
    ))
    _instrument("httpx", logfire.instrument_httpx)
    _instrument("redis", logfire.instrument_redis)
    _instrument("google_genai", logfire.instrument_google_genai)

    # Send every structlog event (plan_created, llm_model_unavailable, turn_failed, ...)
    # to Logfire inside the current trace, and keep the console output as it was.
    processors = list(structlog.get_config()["processors"])
    if not any(isinstance(p, logfire.StructlogProcessor) for p in processors):
        if isinstance(processors[-1], structlog.dev.ConsoleRenderer):
            # Logfire installs `rich`, which makes structlog draw tracebacks with box characters.
            # On a non-UTF-8 Windows console printing those raises UnicodeEncodeError inside
            # log.exception(), which would break error handling. Keep plain tracebacks.
            processors[-1] = structlog.dev.ConsoleRenderer(exception_formatter=structlog.dev.plain_traceback)
        processors.insert(len(processors) - 1, logfire.StructlogProcessor())
        structlog.configure(processors=processors)


def _instrument(name: str, enable: Callable[[], object]) -> None:
    try:
        enable()
    except Exception as exc:  # noqa: BLE001 - any failure here must not take the app down
        logfire.warn("could not enable {integration} tracing: {error}", integration=name, error=str(exc))


def _validation_errors_only(request: Request | WebSocket, attributes: dict[str, Any]) -> dict[str, Any] | None:
    """Never record endpoint argument values (questions, emails); keep only where validation failed."""
    errors = attributes.get("errors") or []
    if not errors:
        return None
    return {"errors": [{"loc": e.get("loc"), "type": e.get("type")} for e in errors]}


def instrument_api(app: FastAPI) -> None:
    logfire.instrument_fastapi(
        app,
        capture_headers=False,
        excluded_urls="/health,/ready",
        request_attributes_mapper=_validation_errors_only,
    )
