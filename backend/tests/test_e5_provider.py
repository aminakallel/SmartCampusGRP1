import pytest

from app.documents.e5_provider import ChunkTooLongError, E5EmbeddingProvider


class _Tokenizer:
    def __init__(self, length):
        self.length = length
        self.calls = []

    def encode(self, text, **kwargs):
        self.calls.append((text, kwargs))
        return [1] * self.length


class _WhitespaceTokenizer:
    def __init__(self):
        self.calls = []

    def encode(self, text, **kwargs):
        self.calls.append((text, kwargs))
        return [0, *text.split(), 1]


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


def test_document_token_counter_uses_the_embedding_prefix_and_special_tokens():
    tokenizer = _WhitespaceTokenizer()
    provider = E5EmbeddingProvider(tokenizer=tokenizer)

    count = provider.count_document_tokens("Bonjour world مرحبا")

    assert count == 6
    assert tokenizer.calls == [
        (
            "passage: Bonjour world مرحبا",
            {"add_special_tokens": True, "truncation": False},
        )
    ]


def test_document_counter_and_embedding_preflight_share_the_same_formatted_input():
    tokenizer = _Tokenizer(513)
    provider = E5EmbeddingProvider(tokenizer=tokenizer)

    assert provider.count_document_tokens("page body") == 513
    with pytest.raises(ChunkTooLongError, match="513 tokens"):
        provider.embed_documents(["page body"])

    assert [call[0] for call in tokenizer.calls] == [
        "passage: page body",
        "passage: page body",
    ]
    assert all(
        call[1] == {"add_special_tokens": True, "truncation": False}
        for call in tokenizer.calls
    )


def test_embedding_preflight_accepts_exactly_512_tokens():
    class _InferenceReached(Exception):
        pass

    class _PreflightOnlyProvider(E5EmbeddingProvider):
        def _load_model(self):
            raise _InferenceReached

    tokenizer = _Tokenizer(512)
    provider = _PreflightOnlyProvider(tokenizer=tokenizer)

    with pytest.raises(_InferenceReached):
        provider.embed_documents(["raw document text"])

    assert tokenizer.calls == [
        (
            "passage: raw document text",
            {"add_special_tokens": True, "truncation": False},
        )
    ]
