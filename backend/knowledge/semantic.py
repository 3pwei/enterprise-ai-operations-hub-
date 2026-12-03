"""Multilingual embeddings shared by the indexer and the retrieval process."""

import math

from openai import APIError, OpenAI, omit

from backend.config import Settings


class EmbeddingUnavailable(RuntimeError):
    pass


def embed_texts(texts: list[str], config: Settings, *, query: bool = False) -> list[list[float]]:
    model = config.knowledge_embedding_model
    endpoint = config.knowledge_embedding_base_url
    key = config.knowledge_embedding_api_key
    if not endpoint and not config.public_demo_mode:
        key = key or config.openai_api_key
    if not key and not endpoint:
        raise EmbeddingUnavailable("Set KNOWLEDGE_EMBEDDING_API_KEY")
    if model == "intfloat/multilingual-e5-small":
        prefix = "query: " if query else "passage: "
        texts = [prefix + value for value in texts]
    try:
        with OpenAI(
            api_key=key or "local-embedding-service", base_url=endpoint or "https://api.openai.com/v1",
            timeout=config.knowledge_embedding_timeout, max_retries=0,
        ) as client:
            result = client.embeddings.create(
                input=texts, model=model, encoding_format="float",
                dimensions=(config.knowledge_embedding_dimensions
                            if model.startswith("text-embedding-3-") else omit),
            )
    except (APIError, ValueError) as exc:
        raise EmbeddingUnavailable(f"Embedding request failed ({type(exc).__name__})") from exc

    data = sorted(result.data, key=lambda item: item.index)
    if [item.index for item in data] != list(range(len(texts))):
        raise EmbeddingUnavailable("Embedding response has missing or duplicate entries")
    vectors = []
    for item in data:
        values = item.embedding
        if len(values) != config.knowledge_embedding_dimensions or not all(map(math.isfinite, values)):
            raise EmbeddingUnavailable("Embedding response has invalid dimensions or values")
        norm = math.hypot(*values)
        if norm == 0 or not math.isfinite(norm):
            raise EmbeddingUnavailable("Embedding response has an invalid norm")
        vectors.append([value / norm for value in values])
    return vectors
