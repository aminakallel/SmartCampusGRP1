import pytest

from app.documents.e5_provider import ChunkTooLongError, E5EmbeddingProvider


class _Tokenizer:
    def __init__(self, length):
        self.length = length
        self.calls = []

    def encode(self, text, **kwargs):
        self.calls.append((text, kwargs))
        return [1] * self.length


def test_provider_is_lazy_until_first_use():
    provider = E5EmbeddingProvider()
    assert provider._tokenizer is None
    assert provider._model is None


def test_too_long_passage_fails_explicitly_before_model_load():
    tokenizer = _Tokenizer(513)
    provider = E5EmbeddingProvider(tokenizer=tokenizer)

    with pytest.raises(ChunkTooLongError, match="513 tokens"):
        provider.embed_documents(["passage text"])

    assert tokenizer.calls[0][0] == "passage: passage text"
    assert tokenizer.calls[0][1] == {"add_special_tokens": True, "truncation": False}
    assert provider._model is None


def test_document_and_query_prefixes_are_distinct():
    class _RecordingProvider(E5EmbeddingProvider):
        def _embed(self, texts, prefix):
            self.seen = (list(texts), prefix)
            return []

    provider = _RecordingProvider()
    provider.embed_documents(["text"])
    assert provider.seen == (["text"], "passage")
    provider.embed_queries(["question"])
    assert provider.seen == (["question"], "query")
