import asyncio
import sys
from pathlib import Path

# Add 'src' directory to Python path before importing app modules
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from app.core import ratelimit
from app.core.ratelimit import Rule

RULE = Rule("selftest", 3, 10)



async def main() -> None:
    print("ping:", await ratelimit._redis().ping())
    for i in range(1, 5):
        print(i, await ratelimit.consume(RULE, "demo"))
    await asyncio.sleep(11)
    print("after window:", await ratelimit.consume(RULE, "demo"))
    await ratelimit.reset(RULE, "demo")


asyncio.run(main())