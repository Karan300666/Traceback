import asyncio
import json
import sys
import time
from pathlib import Path

# Add 'src' directory to Python path before importing app modules
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import httpx
import websockets
from authlib.jose import jwt

from app.core.config import get_settings

API = "http://localhost:8000"
WS_URL = "ws://localhost:8000/ws/chat"


async def main(user_id: str, question: str, count: int) -> None:
    settings = get_settings()
    now = int(time.time())
    bearer = jwt.encode(
        {"alg": "HS256"},
        {"sub": user_id, "iat": now, "exp": now + 3600},
        settings.auth_secret.get_secret_value(),
    ).decode()

    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{API}/ws/ticket", headers={"Authorization": f"Bearer {bearer}"}
        )
        response.raise_for_status()
        ticket = response.json()["ticket"]

    try:
        async with websockets.connect(
            f"{WS_URL}?ticket={ticket}",
            additional_headers={"Origin": settings.frontend_origin},
        ) as ws:
            if question != "-":
                for _ in range(count):
                    await ws.send(json.dumps({"type": "ask", "question": question}))
            while True:
                raw = await asyncio.wait_for(ws.recv(), timeout=90)
                event = json.loads(raw)
                print(event["type"], json.dumps(event)[:300], flush=True)
    except websockets.ConnectionClosed as exc:
        print("closed with code", exc.rcvd.code if exc.rcvd else None)
    except TimeoutError:
        print("no events for 90 seconds, stopping")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python scripts/test_ws.py <user_id> <question> [count]")
        sys.exit(1)
    asyncio.run(main(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 1))
