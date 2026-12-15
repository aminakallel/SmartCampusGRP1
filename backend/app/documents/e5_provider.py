"""Lazy Hugging Face adapter for intfloat/multilingual-e5-base."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

from app.documents.embeddings import EmbeddingError


class ChunkTooLongError(EmbeddingError):
    """Raised when a passage exceeds the model's 512-token input limit."""


class E5EmbeddingProvider:
    provider_id = "huggingface-transformers"
    model_id = "intfloat/multilingual-e5-base"
    dimension = 768
    max_tokens = 512

    def __init__(self, *, tokenizer: Any = None, model: Any = None, torch_module: Any = None) -> None:
        self._tokenizer = tokenizer
        self._model = model
        self._torch = torch_module

    def _load_tokenizer(self) -> None:
        if self._tokenizer is not None:
            return
        try:
            from transformers import AutoTokenizer
            self._tokenizer = AutoTokenizer.from_pretrained(self.model_id)
        except Exception:
            raise EmbeddingError("E5 tokenizer could not be loaded") from None

    def _load_model(self) -> None:
        if self._model is not None and self._torch is not None:
            return
        try:
            from transformers import AutoModel
            import torch

            self._model = self._model or AutoModel.from_pretrained(self.model_id)
            self._torch = self._torch or torch
            self._model.eval()
        except Exception:
            raise EmbeddingError("E5 model could not be loaded") from None

    @staticmethod
    def _format_input(text: str, prefix: str) -> str:
        return f"{prefix}: {text}"

    def _count_formatted_tokens(self, text: str) -> int:
        self._load_tokenizer()
        assert self._tokenizer is not None
        token_ids = self._tokenizer.encode(
            text,
            add_special_tokens=True,
            truncation=False,
        )
        return len(token_ids)

    def count_document_tokens(self, text: str) -> int:
        """Count the exact E5 document input, including prefix and special tokens."""
        if not isinstance(text, str):
            raise EmbeddingError("E5 document input must be a string")
        try:
            return self._count_formatted_tokens(self._format_input(text, "passage"))
        except Exception:
            raise EmbeddingError("E5 tokenization failed") from None

    def _embed(self, texts: Sequence[str], prefix: str) -> list[list[float]]:
        if not texts:
            return []
        self._load_tokenizer()
        assert self._tokenizer is not None
        prepared = [self._format_input(text, prefix) for text in texts]
        try:
            for index, text in enumerate(prepared):
                token_count = self._count_formatted_tokens(text)
                if token_count > self.max_tokens:
                    raise ChunkTooLongError(
                        f"E5 input at batch index {index} has {token_count} tokens; "
                        f"the {self.max_tokens}-token limit was exceeded. Reduce the chunk size explicitly."
                    )
        except ChunkTooLongError:
            raise
        except Exception:
            raise EmbeddingError("E5 tokenization failed") from None
        self._load_model()
        assert self._model is not None and self._torch is not None
        try:
            encoded = self._tokenizer(
                prepared, padding=True, truncation=False, return_tensors="pt"
            )
            with self._torch.no_grad():
                output = self._model(**encoded)
                hidden = output.last_hidden_state
                mask = encoded["attention_mask"].unsqueeze(-1).expand(hidden.size()).float()
                pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-9)
                normalized = self._torch.nn.functional.normalize(pooled, p=2, dim=1)
            vectors = normalized.cpu().tolist()
        except ChunkTooLongError:
            raise
        except Exception:
            raise EmbeddingError("E5 embedding request failed") from None
        if len(vectors) != len(texts) or any(
            len(vector) != self.dimension
            or any(
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                for value in vector
            )
            for vector in vectors
        ):
            raise EmbeddingError("E5 model returned an unexpected vector shape")
        return [[float(value) for value in vector] for vector in vectors]

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return self._embed(texts, "passage")

    def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        return self._embed(texts, "query")
