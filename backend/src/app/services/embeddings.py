from google import genai
from google.genai import types

from app.core.config import get_settings
from app.db.models import EMBEDDING_DIMENSIONS

_settings = get_settings()
_client = genai.Client(api_key=_settings.gemini_api_key.get_secret_value())


async def _embed(text: str, task_type: str) -> list[float]:
    response = await _client.aio.models.embed_content(
        model=_settings.embedding_model,
        contents=text,
        config=types.EmbedContentConfig(
            task_type=task_type,
            output_dimensionality=EMBEDDING_DIMENSIONS,
        ),
    )
    if not response.embeddings or not response.embeddings[0].values:
        raise ValueError("Embedding response was empty")
    return list(response.embeddings[0].values)


async def embed_document(text: str) -> list[float]:
    return await _embed(text, "RETRIEVAL_DOCUMENT")


async def embed_query(text: str) -> list[float]:
    return await _embed(text, "RETRIEVAL_QUERY")