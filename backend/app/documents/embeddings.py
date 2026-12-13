"""Provider-neutral embedding contracts and a test-only deterministic provider."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.documents.chunking.models import DocumentChunk


class EmbeddingError(RuntimeError):
    """Base exception for safe, provider-neutral embedding failures."""


class EmbeddingProviderFailure(EmbeddingError):
    """The configured provider failed while embedding a batch."""


class EmbeddingContractError(EmbeddingError):
    """The provider response did not match its declared contract."""


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Synchronous batch interface; model/provider choices remain injectable."""

    provider_id: str
    model_id: str
    dimension: int

    def embed_documents(self, texts: Sequence[str]) -> Sequence[Sequence[float]]:
        """Return one vector per input text, preserving input order."""


class ChunkEmbedding(BaseModel):
    """An embedding tied explicitly to the chunk that produced its input text."""

    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    provider_id: str = Field(min_length=1)
    model_id: str = Field(min_length=1)
    dimension: int = Field(ge=1)
    vector: list[float] = Field(min_length=1)

    @field_validator("vector", mode="before")
    @classmethod
    def require_numeric_values(cls, value):
        if not isinstance(value, (list, tuple)) or any(
            isinstance(item, bool) or not isinstance(item, (int, float))
            for item in value
        ):
            raise ValueError("embedding vector must contain numeric values")
        return value

    @model_validator(mode="after")
    def validate_vector(self) -> "ChunkEmbedding":
        if len(self.vector) != self.dimension:
            raise ValueError("embedding vector dimension does not match the declared dimension")
        if any(not math.isfinite(value) for value in self.vector):
            raise ValueError("embedding vector values must be finite")
        return self


def embed_chunks(
    chunks: Sequence[DocumentChunk],
    provider: EmbeddingProvider,
) -> list[ChunkEmbedding]:
    """Embed chunks in order and validate cardinality, dimensions and finiteness."""
    if not chunks:
        return []
    provider_id = getattr(provider, "provider_id", None)
    model_id = getattr(provider, "model_id", None)
    dimension = getattr(provider, "dimension", None)
    if (
        not isinstance(provider_id, str)
        or not provider_id.strip()
        or not isinstance(model_id, str)
        or not model_id.strip()
        or isinstance(dimension, bool)
        or not isinstance(dimension, int)
        or dimension < 1
    ):
        raise EmbeddingContractError("embedding provider metadata is invalid")
    if len({chunk.chunk_id for chunk in chunks}) != len(chunks):
        raise EmbeddingContractError("chunk IDs must be unique within an embedding batch")

    try:
        vectors = provider.embed_documents([chunk.text for chunk in chunks])
    except Exception:
        raise EmbeddingProviderFailure("embedding provider request failed") from None

    if not isinstance(vectors, Sequence) or isinstance(vectors, (str, bytes)):
        raise EmbeddingContractError("embedding provider returned an invalid batch")
    if len(vectors) != len(chunks):
        raise EmbeddingContractError("embedding provider returned an unexpected vector count")

    records: list[ChunkEmbedding] = []
    for chunk, vector in zip(chunks, vectors):
        try:
            records.append(
                ChunkEmbedding(
                    chunk_id=chunk.chunk_id,
                    provider_id=provider_id,
                    model_id=model_id,
                    dimension=dimension,
                    vector=vector,
                )
            )
        except Exception:
            raise EmbeddingContractError("embedding provider returned an invalid vector") from None
    return records


@dataclass(frozen=True)
class MockEmbeddingProvider:
    """Deterministic, non-semantic vectors for unit tests only."""

    dimension: int = 8
    provider_id: str = "mock"
    model_id: str = "mock-sha256-v1"

    def __post_init__(self) -> None:
        if isinstance(self.dimension, bool) or not isinstance(self.dimension, int) or self.dimension < 1:
            raise ValueError("mock embedding dimension must be a positive integer")


    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []

        for text in texts:
            vector: list[float] = []

            for index in range(self.dimension):
                digest = hashlib.sha256(
                    f"{self.model_id}\0{text}\0{index}".encode("utf-8")
                ).digest()

                integer = int.from_bytes(digest[:8], "big", signed=False)
                vector.append((integer / (2**64 - 1)) * 2.0 - 1.0)

            vectors.append(vector)

        return vectors
