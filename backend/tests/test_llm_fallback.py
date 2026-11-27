"""The LLM wrapper never hangs: slow or overloaded models fall back to the next one."""

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from google.genai import errors

from app.core.config import get_settings
from app.services import llm


def _server_error(code: int) -> errors.APIError:
    body = {"error": {"code": code, "message": "high demand", "status": "UNAVAILABLE"}}
    return errors.ServerError(code, body) if code >= 500 else errors.ClientError(code, body)


@pytest.fixture
def models(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Primary "main", fallbacks "backup-1" and "backup-2"; records the order of calls."""
    settings = get_settings()
    monkeypatch.setattr(settings, "gemini_model", "main")
    monkeypatch.setattr(settings, "gemini_fallback_models", "backup-1, backup-2")
    monkeypatch.setattr(settings, "llm_timeout_seconds", 0.2)
    monkeypatch.setattr(llm, "_unhealthy_until", {})
    return []


def _fake(monkeypatch: pytest.MonkeyPatch, calls: list[str], behaviour: dict[str, Any]) -> None:
    async def generate_content(*, model: str, contents: str, config: Any) -> SimpleNamespace:
        calls.append(model)
        outcome = behaviour.get(model, "ok")
        if outcome == "hang":
            await asyncio.sleep(30)
        if isinstance(outcome, BaseException):
            raise outcome
        return SimpleNamespace(text=f"answer from {model}")

    monkeypatch.setattr(llm._client.aio.models, "generate_content", generate_content)


async def test_hanging_model_falls_back(models: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    _fake(monkeypatch, models, {"main": "hang"})
    assert await llm.generate("q") == "answer from backup-1"
    assert models == ["main", "backup-1"]


async def test_overloaded_model_falls_back(models: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    _fake(monkeypatch, models, {"main": _server_error(503), "backup-1": _server_error(429)})
    assert await llm.generate("q") == "answer from backup-2"
    assert models == ["main", "backup-1", "backup-2"]


async def test_failed_model_is_skipped_while_cooling_down(
    models: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake(monkeypatch, models, {"main": _server_error(503)})
    await llm.generate("first")
    await llm.generate("second")
    assert models == ["main", "backup-1", "backup-1"]


async def test_request_errors_do_not_fall_back(models: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    _fake(monkeypatch, models, {"main": _server_error(400)})
    with pytest.raises(errors.ClientError):
        await llm.generate("q")
    assert models == ["main"]


async def test_all_models_failing_raises(models: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    _fake(monkeypatch, models, {"main": "hang", "backup-1": _server_error(503), "backup-2": "hang"})
    with pytest.raises(llm.LLMUnavailable):
        await llm.generate("q")
    assert models == ["main", "backup-1", "backup-2"]
