from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Sequence

import httpx

from services.async_http import async_http


DEFAULT_LOCAL_DIMENSIONS = 256
TOKEN_RE = re.compile(r"[\w\u00C0-\u1EF9]+", re.UNICODE)


class EmbeddingError(RuntimeError):
    pass


def parse_embedding_payload(value):
    if isinstance(value, list):
        return validate_embedding_vector(value)

    try:
        parsed = json.loads(str(value or "[]"))
    except (TypeError, json.JSONDecodeError) as error:
        raise EmbeddingError("Stored embedding is not valid JSON.") from error

    if not isinstance(parsed, list):
        raise EmbeddingError("Stored embedding must be a list.")

    return validate_embedding_vector(parsed)


def serialize_embedding(embedding):
    return json.dumps(validate_embedding_vector(embedding), separators=(",", ":"))


def validate_embedding_vector(vector, expected_dimensions=None):
    """Reject malformed provider vectors before they reach a vector index."""
    if isinstance(vector, (str, bytes)) or not isinstance(vector, Sequence):
        raise EmbeddingError("Embedding must be a numeric vector.")
    if not vector:
        raise EmbeddingError("Embedding vector must not be empty.")
    if expected_dimensions is not None and len(vector) != int(expected_dimensions):
        raise EmbeddingError("Embedding dimension does not match the configured index.")

    normalized = []
    for value in vector:
        if isinstance(value, (str, bytes, Sequence)):
            raise EmbeddingError("Embedding vector contains a non-numeric value.")
        try:
            number = float(value)
        except (TypeError, ValueError) as error:
            raise EmbeddingError("Embedding vector contains a non-numeric value.") from error
        if not math.isfinite(number):
            raise EmbeddingError("Embedding vector contains a non-finite value.")
        normalized.append(number)
    return normalized


def validate_embedding_batch(vectors, expected_count, expected_dimensions=None):
    if isinstance(vectors, (str, bytes)) or not isinstance(vectors, Sequence):
        raise EmbeddingError("Embedding provider returned an invalid batch.")
    if len(vectors) != int(expected_count):
        raise EmbeddingError("Embedding provider returned an unexpected vector count.")
    return [validate_embedding_vector(vector, expected_dimensions) for vector in vectors]


def normalize_vector(vector):
    magnitude = math.sqrt(sum(float(value) * float(value) for value in vector))

    if magnitude <= 0:
        return [0.0 for _value in vector]

    return [float(value) / magnitude for value in vector]


def local_hash_embedding(text, dimensions=DEFAULT_LOCAL_DIMENSIONS):
    vector = [0.0] * dimensions
    tokens = TOKEN_RE.findall(str(text or "").lower())

    if not tokens:
        return vector

    for token in tokens:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:4], "big") % dimensions
        sign = -1.0 if digest[4] % 2 else 1.0
        vector[index] += sign

    return normalize_vector(vector)


class EmbeddingService:
    def __init__(self, provider="local", model="local-hash-embedding", api_key="", base_url="https://api.openai.com/v1", timeout=30, dimensions=DEFAULT_LOCAL_DIMENSIONS):
        self.provider = (provider or "local").strip().lower()
        self.model = (model or "local-hash-embedding").strip()
        self.api_key = str(api_key or "").strip()
        self.base_url = str(base_url or "https://api.openai.com/v1").rstrip("/")
        self.timeout = int(timeout or 30)
        self.dimensions = max(1, int(dimensions or DEFAULT_LOCAL_DIMENSIONS))

    @classmethod
    def from_settings(cls, settings):
        return cls(
            provider=getattr(settings, "embedding_provider", "local"),
            model=getattr(settings, "embedding_model", "local-hash-embedding"),
            api_key=getattr(settings, "embedding_api_key", ""),
            base_url=getattr(settings, "embedding_base_url", "https://api.openai.com/v1"),
            timeout=getattr(settings, "ai_request_timeout", 30),
            dimensions=getattr(settings, "embedding_dimensions", DEFAULT_LOCAL_DIMENSIONS),
        )

    def create_embedding(self, text):
        if self.provider in {"", "local", "hash", "simple"}:
            return local_hash_embedding(text, dimensions=self.dimensions)

        if self.provider in {"openai", "openai-compatible"}:
            return self._openai_embedding(text)

        raise EmbeddingError(
            f"Embedding provider '{self.provider}' is not supported. Set EMBEDDING_PROVIDER=local or openai."
        )

    def create_embeddings(self, texts, batch_size=None):
        values = [str(text or "") for text in texts or []]
        if not values:
            return []
        size = max(1, int(batch_size or 1))
        vectors = []
        for start in range(0, len(values), size):
            batch = values[start:start + size]
            if self.provider in {"openai", "openai-compatible"}:
                batch_vectors = self._openai_embeddings(batch)
            else:
                # Compatibility fallback for providers that expose only a
                # one-input operation (including the built-in local provider).
                batch_vectors = [self.create_embedding(value) for value in batch]
            vectors.extend(validate_embedding_batch(batch_vectors, len(batch), self.dimensions))
        return vectors

    def _openai_embedding(self, text):
        return self._openai_embeddings([text])[0]

    def _openai_embeddings(self, texts):
        if not self.api_key:
            raise EmbeddingError("EMBEDDING_API_KEY is required for OpenAI-compatible embeddings.")

        payload = {
            "model": self.model or "text-embedding-3-small",
            "input": [str(text or "") for text in texts],
        }

        try:
            body = async_http.request_json(
                "POST",
                f"{self.base_url}/embeddings",
                json_body=payload,
                headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                },
                timeout=self.timeout,
            )
        except httpx.TimeoutException as error:
            raise EmbeddingError("Embedding request timed out.") from error
        except httpx.HTTPStatusError as error:
            raise EmbeddingError(f"Embedding request failed with status {error.response.status_code}.") from error
        except httpx.HTTPError as error:
            raise EmbeddingError("Embedding request could not be completed.") from error
        except (TimeoutError, OSError) as error:
            raise EmbeddingError("Embedding request could not be completed.") from error
        except (TypeError, ValueError, json.JSONDecodeError) as error:
            raise EmbeddingError("Embedding provider returned invalid JSON.") from error

        try:
            records = body["data"]
            ordered = sorted(records, key=lambda item: int(item.get("index", 0)))
            vectors = [record["embedding"] for record in ordered]
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise EmbeddingError("Embedding provider response did not contain valid embeddings.") from error

        validated = validate_embedding_batch(vectors, len(texts), self.dimensions)
        return [normalize_vector(vector) for vector in validated]


def create_embedding(text, settings=None):
    service = EmbeddingService.from_settings(settings) if settings else EmbeddingService()
    return service.create_embedding(text)
