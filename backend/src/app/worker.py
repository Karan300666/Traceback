import asyncio
import sys
import time

import psycopg
import structlog
from procrastinate.exceptions import ConnectorException
from psycopg_pool import PoolTimeout

from app.core.observability import setup_observability
from app.db.session import engine
from app.jobs.queue import WORKER_CONCURRENCY, queue

log = structlog.get_logger()

RESTART_DELAY_SECONDS = 5.0
MAX_RESTART_DELAY_SECONDS = 60.0
HEALTHY_RUN_SECONDS = 300.0  # a run this long resets the restart delay

# The database being unreachable shows up as any of these, depending on whether it happens
# while running jobs (ConnectorException) or while reopening the pool (PoolTimeout and
# psycopg.OperationalError are raised directly by queue.open_async()).
DATABASE_ERRORS = (ConnectorException, PoolTimeout, psycopg.OperationalError)

_sleep = asyncio.sleep  # replaced in tests


async def run_once() -> None:
    async with queue.open_async():
        await queue.run_worker_async(
            concurrency=WORKER_CONCURRENCY,
            # Linux servers stop the worker gracefully on SIGTERM. Windows uses Ctrl+C.
            install_signal_handlers=sys.platform != "win32",
        )


async def main() -> None:
    """Run the worker, and restart it after database errors instead of exiting."""
    setup_observability("traceback-worker")
    log.info("worker_starting")
    delay = RESTART_DELAY_SECONDS
    try:
        while True:
            started = time.monotonic()
            try:
                await run_once()
                return  # stopped on purpose
            except DATABASE_ERRORS:
                if time.monotonic() - started >= HEALTHY_RUN_SECONDS:
                    delay = RESTART_DELAY_SECONDS
                log.exception("worker_database_error", restart_in_seconds=delay)
            await _sleep(delay)
            delay = min(delay * 2, MAX_RESTART_DELAY_SECONDS)
            log.info("worker_restarting")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    # psycopg's async mode on Windows needs the selector event loop.
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
