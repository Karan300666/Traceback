from typing import TypeVar

from google import genai
from pydantic import BaseModel

from app.core.config import get_settings

_settings = get_settings()
_client = genai.Client(api_key=_settings.gemini_api_key.get_secret_value())

T = TypeVar("T", bound=BaseModel)


async def generate(prompt: str, system: str | None = None) -> str:
    config = {"system_instruction": system} if system else None
    response = await _client.aio.models.generate_content(
        model=_settings.gemini_model,
        contents=prompt,
        config=config,
    )
    return response.text or ""


async def generate_structured(
    prompt: str, schema: type[T], system: str | None = None
) -> T:
    config: dict[str, object] = {
        "response_mime_type": "application/json",
        "response_schema": schema,
        "temperature": 0,
    }
    if system:
        config["system_instruction"] = system
    response = await _client.aio.models.generate_content(
        model=_settings.gemini_model,
        contents=prompt,
        config=config,
    )
    parsed = response.parsed
    if not isinstance(parsed, schema):
        raise ValueError("Model returned no structured output")
    return parsed