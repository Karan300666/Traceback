import asyncio
import sys
from pathlib import Path

# Add 'src' directory to Python path before importing app modules
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from app.jobs.queue import queue
from procrastinate.exceptions import ConnectorException
from psycopg.errors import DuplicateObject


if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


async def main() -> None:
    async with queue.open_async():
        try:
            await queue.schema_manager.apply_schema_async()
        except ConnectorException as exc:
            if isinstance(exc.__cause__, DuplicateObject):
                print("Queue schema is already applied.")
                return
            raise
    print("Queue schema applied.")


asyncio.run(main())