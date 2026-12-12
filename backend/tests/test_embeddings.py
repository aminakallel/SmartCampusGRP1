import math

import pytest

from app.documents.chunking import chunk_extraction
from app.documents.embeddings import (
    EmbeddingContractError,
    EmbeddingProviderFailure,
    MockEmbeddingProvider,
    embed_chunks,
)
from app.documents.extraction.models import ExtractionResult, ExtractionSegment


def _chunks():
    extraction = ExtractionResult(
        schema_version="1.0",
        document_id="embedding-doc",
        filename="fake.pdf",
        title="Fictional guide",
        mime_type="application/pdf",
        status="complete",
        warnings=[],
        segments=[
            ExtractionSegment(
                page_number=1,
                section="Admission",
                block_index=0,
                block_type="paragraph",
                text="Fictional admission text.",
            ),
            ExtractionSegment(
                page_number=1,
                section="Admission",
                block_index=1,
                block_type="paragraph",
                text="Second fictional passage.",
            ),
        ],
    )
    return chunk_extraction(extraction).chunks


class _StaticProvider:
    provider_id = "test"
    model_id = "static-v1"
    dimension = 3

    def __init__(self, vectors):
        self.vectors = vectors

    def embed_documents(self, texts):
        return self.vectors


def test_mock_provider_is_deterministic_and_preserves_chunk_association():
    chunks = _chunks()
    provider = MockEmbeddingProvider(dimension=7)

    first = embed_chunks(chunks, provider)
    repeated = embed_chunks(chunks, provider)

    assert [record.chunk_id for record in first] == [chunk.chunk_id for chunk in chunks]
    assert [record.vector for record in first] == [record.vector for record in repeated]
    assert all(record.dimension == 7 and len(record.vector) == 7 for record in first)
    assert all(math.isfinite(value) for record in first for value in record.vector)


def test_embedding_provider_returning_wrong_dimension_is_rejected():
    with pytest.raises(EmbeddingContractError, match="invalid vector"):
        embed_chunks(_chunks()[:1], _StaticProvider([[0.1, 0.2]]))


def test_embedding_provider_returning_incomplete_batch_is_rejected():
    with pytest.raises(EmbeddingContractError, match="vector count"):
        embed_chunks(_chunks(), _StaticProvider([]))


@pytest.mark.parametrize("bad_value", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_embedding_values_are_rejected(bad_value):
    with pytest.raises(EmbeddingContractError, match="invalid vector"):
        embed_chunks(_chunks()[:1], _StaticProvider([[0.1, bad_value, 0.3]]))


def test_provider_exception_is_converted_to_generic_error():
    class FailingProvider:
        provider_id = "test"
        model_id = "failing"
        dimension = 3

        def embed_documents(self, texts):
            raise RuntimeError("private provider diagnostic")

    with pytest.raises(EmbeddingProviderFailure) as error:
        embed_chunks(_chunks(), FailingProvider())

    assert "private provider diagnostic" not in str(error.value)


def test_mock_embedding_dimension_must_be_positive():
    with pytest.raises(ValueError, match="positive"):
        MockEmbeddingProvider(dimension=0)
