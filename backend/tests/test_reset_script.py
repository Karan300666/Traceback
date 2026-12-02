"""Safety checks of scripts/reset_ai_data.py.

The deletion itself is not run here: it removes ALL memories and conversations, which other
tests running at the same time may still be using.
"""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest


def _load() -> ModuleType:
    path = Path(__file__).resolve().parents[1] / "scripts" / "reset_ai_data.py"
    spec = importlib.util.spec_from_file_location("reset_ai_data", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


reset_ai_data = _load()


def test_runs_only_with_yes_outside_production() -> None:
    assert reset_ai_data.refuse_reason(True, "development", None) is None


def test_refuses_without_yes() -> None:
    assert "--yes" in reset_ai_data.refuse_reason(False, "development", None)


@pytest.mark.parametrize(("environment", "env_var"), [("production", None), ("development", "production"),
                                                      (" Production ", None), ("dev", "PRODUCTION")])
def test_refuses_in_production_even_with_yes(environment: str, env_var: str | None) -> None:
    assert "production" in reset_ai_data.refuse_reason(True, environment, env_var)


def test_production_is_checked_before_yes() -> None:
    assert "production" in reset_ai_data.refuse_reason(False, "production", None)
