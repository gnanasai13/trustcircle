import math

from openai import OpenAI

from app.core.config import settings

EMBEDDING_DIMENSIONS = 1536
NORMALIZATION_VERSION = "sanitized-text-v1"


def create_message_embedding(sanitized_content: str) -> dict:
    provider = settings.embedding_provider.lower()
    base = {
        "status": "disabled",
        "provider": provider,
        "model": None,
        "dimensions": None,
        "embedding": None,
        "normalization_version": NORMALIZATION_VERSION,
        "failure_type": None,
    }
    if provider == "disabled":
        return base
    if provider != "openai" or not settings.openai_api_key:
        return {**base, "status": "unavailable", "failure_type": "provider_not_configured"}
    if not sanitized_content.strip():
        return {**base, "status": "unavailable", "failure_type": "empty_input"}

    try:
        with OpenAI(api_key=settings.openai_api_key, timeout=settings.embedding_timeout_seconds, max_retries=1) as client:
            response = client.embeddings.create(
                model=settings.openai_embedding_model,
                input=sanitized_content,
                dimensions=EMBEDDING_DIMENSIONS,
                encoding_format="float",
            )
        vector = response.data[0].embedding
        if len(vector) != EMBEDDING_DIMENSIONS or not all(math.isfinite(value) for value in vector):
            return {**base, "status": "unavailable", "provider": provider, "model": settings.openai_embedding_model, "failure_type": "invalid_vector"}
        if not any(value != 0 for value in vector):
            return {**base, "status": "unavailable", "provider": provider, "model": settings.openai_embedding_model, "failure_type": "zero_vector"}
        return {
            **base,
            "status": "completed",
            "provider": provider,
            "model": response.model,
            "dimensions": len(vector),
            "embedding": vector,
        }
    except Exception as exc:
        return {**base, "status": "unavailable", "provider": provider, "model": settings.openai_embedding_model, "failure_type": type(exc).__name__}
