"""The worker restarts after database outages instead of exiting."""

from collections.abc import Callable
from typing import Any

import pytest
from procrastinate.exceptions import ConnectorException
from psycopg_pool import PoolTimeout

from app import worker


def _scripted_runs(monkeypatch: pytest.MonkeyPatch, outcomes: list[BaseException | None]) -> list[float]:
    """run_once raises each outcome in turn (None = stops normally); returns recorded delays."""
    remaining = list(outcomes)
    delays: list[float] = []

    async def run_once() -> None:
        outcome = remaining.pop(0)
        if outcome is not None:
            raise outcome

    async def no_sleep(seconds: float) -> None:
        delays.append(seconds)

    noop: Callable[..., Any] = lambda *args, **kwargs: None
    monkeypatch.setattr(worker, "run_once", run_once)
    monkeypatch.setattr(worker, "_sleep", no_sleep)
    monkeypatch.setattr(worker, "setup_observability", noop)
    return delays


async def test_survives_outage_while_running_and_while_reopening(monkeypatch: pytest.MonkeyPatch) -> None:
    # Database drops during jobs, is still down when the pool reopens, then comes back.
    delays = _scripted_runs(
        monkeypatch, [ConnectorException(), PoolTimeout("pool initialization incomplete"), None]
    )
    await worker.main()
    assert delays == [5.0, 10.0]  # restarted twice, backing off


async def test_other_errors_still_stop_the_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    _scripted_runs(monkeypatch, [RuntimeError("a bug, not an outage")])
    with pytest.raises(RuntimeError):
        await worker.main()
