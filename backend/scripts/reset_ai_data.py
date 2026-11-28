"""One-off dev cleanup before switching embedding models (Gemini -> OpenAI).

Old memories were embedded with a different model, so their vectors cannot be compared with
new ones. Instead of re-embedding, this deletes ALL memories and ALL conversations (their
messages go with them through ON DELETE CASCADE). Users, sessions, refresh tokens, password
and verification tokens, connections and the job queue are not touched.

Not an Alembic migration on purpose: this is a one-time data cleanup, not a schema change.

Usage (from backend/):  uv run python scripts/reset_ai_data.py --yes
"""

import argparse
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sqlalchemy import delete, func, select
from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.db.models import Conversation, Memory, Message
from app.db.session import engine


def refuse_reason(confirmed: bool, environment: str, env_var: str | None) -> str | None:
    """Why the script must not run, or None. Pure, so it can be tested without a database."""
    if "production" in {environment.strip().lower(), (env_var or "").strip().lower()}:
        return "refusing to run: the environment is production (ENVIRONMENT or ENV)."
    if not confirmed:
        return "refusing to run without --yes: this deletes ALL memories and conversations."
    return None


async def reset() -> tuple[int, int, int]:
    """Delete everything in one transaction: it fully succeeds or changes nothing."""
    async with engine.begin() as conn:  # commits on success, rolls back on any error
        memories = (await conn.execute(select(func.count()).select_from(Memory))).scalar_one()
        conversations = (await conn.execute(select(func.count()).select_from(Conversation))).scalar_one()
        messages = (await conn.execute(select(func.count()).select_from(Message))).scalar_one()

        await conn.execute(delete(Memory))
        await conn.execute(delete(Conversation))  # messages: ON DELETE CASCADE

        left = (await conn.execute(select(func.count()).select_from(Message))).scalar_one()
        if left:
            raise RuntimeError(f"{left} messages survived the cascade; rolled back, nothing changed")
    return memories, conversations, messages


async def main() -> int:
    parser = argparse.ArgumentParser(description="Delete all memories and conversations (dev only).")
    parser.add_argument("--yes", action="store_true", help="confirm the deletion")
    args = parser.parse_args()

    settings = get_settings()
    reason = refuse_reason(args.yes, settings.environment, os.environ.get("ENV"))
    if reason:
        print(reason)
        return 2

    host = make_url(settings.database_url.get_secret_value()).host
    print(f"Database host: {host}")
    try:
        memories, conversations, messages = await reset()
    finally:
        await engine.dispose()
    print(f"Deleted {memories} memories, {conversations} conversations and {messages} messages.")
    print("Users, sessions, connections and the job queue were not touched.")
    return 0


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    sys.exit(asyncio.run(main()))
