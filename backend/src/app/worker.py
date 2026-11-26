import asyncio
import sys

import structlog

from app.db.session import engine
from app.jobs.queue import queue

log = structlog.get_logger()


async def main() -> None:
    log.info("worker_starting")
    try:
        async with queue.open_async():
            await queue.run_worker_async(
                concurrency=4,
                # Linux servers stop the worker gracefully on SIGTERM. Windows uses Ctrl+C.
                install_signal_handlers=sys.platform != "win32",
            )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    # psycopg's async mode on Windows needs the selector event loop.
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())