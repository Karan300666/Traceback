import asyncio
import time
from typing import TypeVar

import httpx
import logfire
import structlog
from google import genai
from google.genai import errors, types
from pydantic import BaseModel

from app.core.config import get_settings

log = structlog.get_logger()

T = TypeVar("T", bound=BaseModel)

# A model that just failed is skipped for this long, so every call does not wait out
# the same timeout again while it is overloaded.
COOLDOWN_SECONDS = 120.0
_FALL_BACK_STATUS = {404, 429, 500, 502, 503, 504}

_client = genai.Client(
    api_key=get_settings().gemini_api_key.get_secret_value(),
    # Our own time limit and fallback handle failures; no silent SDK retries.
    http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1)),
)
_unhealthy_until: dict[str, float] = {}


class LLMUnavailable(Exception):
    """No configured model answered in time."""


def _models() -> list[str]:
    settings = get_settings()
    fallbacks = [m.strip() for m in settings.gemini_fallback_models.split(",") if m.strip()]
    return list(dict.fromkeys([settings.gemini_model, *fallbacks]))


def _should_fall_back(exc: BaseException) -> bool:
    if isinstance(exc, (TimeoutError, httpx.TimeoutException, httpx.TransportError)):
        return True
    return isinstance(exc, errors.APIError) and exc.code in _FALL_BACK_STATUS


async def _generate_content(
    contents: str, config: types.GenerateContentConfigDict | None
) -> types.GenerateContentResponse:
    timeout = get_settings().llm_timeout_seconds
    models = _models()
    now = time.monotonic()
    healthy = [m for m in models if _unhealthy_until.get(m, 0.0) <= now]
    skipped = [m for m in models if m not in healthy]
    # If every model is cooling down, still try them all rather than fail at once.
    for attempt, model in enumerate(healthy or models, start=1):
        # One span per attempt: a fallback shows as "main: timeout" then "backup: ok".
        with logfire.span(
            "gemini {model}",
            model=model,
            attempt=attempt,
            timeout_seconds=timeout,
            structured=config is not None and "response_schema" in config,
            skipped_cooling_down=skipped,
        ) as span:
            try:
                response = await asyncio.wait_for(
                    _client.aio.models.generate_content(model=model, contents=contents, config=config),
                    timeout=timeout,
                )
            except Exception as exc:
                if not _should_fall_back(exc):
                    raise  # recorded on the span as an error
                _unhealthy_until[model] = time.monotonic() + COOLDOWN_SECONDS
                status = getattr(exc, "code", None)
                span.set_attributes({"outcome": "fallback", "error": type(exc).__name__, "status": status})
                span.set_level("warning")
                log.warning("llm_model_unavailable", model=model, error=type(exc).__name__, status=status)
                continue
            span.set_attribute("outcome", "ok")
            usage = getattr(response, "usage_metadata", None)
            if usage is not None:
                span.set_attributes(
                    {
                        "input_tokens": usage.prompt_token_count,
                        "output_tokens": usage.candidates_token_count,
                        "thinking_tokens": getattr(usage, "thoughts_token_count", None),
                    }
                )
        _unhealthy_until.pop(model, None)
        return response
    log.error("llm_unavailable", models=models)
    raise LLMUnavailable("No Gemini model answered in time")


async def generate(prompt: str, system: str | None = None) -> str:
    config: types.GenerateContentConfigDict | None = {"system_instruction": system} if system else None
    response = await _generate_content(prompt, config)
    return response.text or ""


async def generate_structured(prompt: str, schema: type[T], system: str | None = None) -> T:
    config: types.GenerateContentConfigDict = {
        "response_mime_type": "application/json",
        "response_schema": schema,
        "temperature": 0,
    }
    if system:
        config["system_instruction"] = system
    response = await _generate_content(prompt, config)
    parsed = response.parsed
    if not isinstance(parsed, schema):
        # ValueError on purpose: the planner retries on ValueError.
        raise ValueError("Model returned no structured output")  # noqa: TRY004
    return parsed
