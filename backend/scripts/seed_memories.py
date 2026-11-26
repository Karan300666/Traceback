import asyncio
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

# Add 'src' directory to Python path before importing app modules
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from app.db.models import Memory, MemoryType
from app.db.session import SessionLocal, engine
from app.services.embeddings import embed_document

USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")

SAMPLES = [
    (MemoryType.ROLE, "User is the product manager", None),
    (MemoryType.PROJECT, "User works on Project X", 90),
    (MemoryType.PREFERENCE, "User prefers short bullet-point summaries", None),
    (MemoryType.ALIAS, "Project X is also called Traceback", None),
]


async def main() -> None:
    async with SessionLocal() as session:
        for mem_type, text, expires_in_days in SAMPLES:
            expires_at = (
                datetime.now(UTC) + timedelta(days=expires_in_days)
                if expires_in_days
                else None
            )
            session.add(
                Memory(
                    user_id=USER_ID,
                    text=text,
                    type=mem_type,
                    embedding=await embed_document(text),
                    source_text="seed script",
                    expires_at=expires_at,
                )
            )
        await session.commit()
    await engine.dispose()

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
asyncio.run(main())