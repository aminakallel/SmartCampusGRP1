

import asyncio
import logging
from collections.abc import Sequence

from app.core.errors import AppError
from app.llm.providers import LLMMessage, LLMProvider

logger = logging.getLogger(__name__)


class LLMService:
    """Service responsable de la génération des réponses LLM."""

    def __init__(
        self,
        provider: LLMProvider,
        timeout_seconds: float = 30.0,
        *,
        tokenizer_name: str | None = None,
        context_window_tokens: int | None = None,
    ):
        self.provider = provider
        self.timeout_seconds = timeout_seconds
        self.tokenizer_name = tokenizer_name.strip() if tokenizer_name else None
        self.context_window_tokens = context_window_tokens or getattr(
            provider, "context_window_tokens", getattr(provider, "num_ctx", 2048)
        )
        self._tokenizer = None
        self._tokenizer_attempted = False

    async def generate_response(self, prompt: str) -> str:
        return await self._generate(lambda: self.provider.generate(prompt))

    async def generate_messages(self, messages: Sequence[LLMMessage]) -> str:
        """Generate from structured roles where the provider supports them.

        Legacy text-only providers receive explicit role delimiters. This is a
        compatibility fallback, not an equivalent security boundary to roles.
        """
        normalized = _validate_messages(messages)
        if getattr(self.provider, "supports_structured_messages", False):
            return await self._generate(
                lambda: self.provider.generate_messages(normalized)
            )

        logger.warning(
            "LLM provider %s does not support structured messages; using delimited text fallback",
            type(self.provider).__name__,
        )
        rendered = "\n\n".join(
            f"[{message['role'].upper()}]\n{message['content']}"
            for message in normalized
        )
        return await self.generate_response(rendered)

    def count_message_tokens(self, messages: Sequence[LLMMessage]) -> int | None:
        """Count with the configured chat tokenizer when locally available.

        A missing or unavailable tokenizer returns ``None`` so the RAG budget
        can use its documented conservative byte-based fallback.
        """
        normalized = _validate_messages(messages)
        if not self.tokenizer_name:
            return None
        if not self._tokenizer_attempted:
            self._tokenizer_attempted = True
            try:
                from transformers import AutoTokenizer

                self._tokenizer = AutoTokenizer.from_pretrained(
                    self.tokenizer_name,
                    local_files_only=True,
                )
            except Exception:
                logger.warning(
                    "Configured LLM tokenizer %s is unavailable locally; using fallback estimate",
                    self.tokenizer_name,
                )
                self._tokenizer = None
        if self._tokenizer is None:
            return None
        try:
            template = getattr(self._tokenizer, "apply_chat_template", None)
            if callable(template):
                token_ids = template(
                    normalized,
                    tokenize=True,
                    add_generation_prompt=True,
                )
                return len(token_ids)
            serialized = "\n".join(
                f"{message['role']}: {message['content']}" for message in normalized
            )
            return len(self._tokenizer.encode(serialized, add_special_tokens=True))
        except Exception:
            logger.warning("Configured LLM tokenizer could not count messages; using fallback")
            return None

    async def _generate(self, call) -> str:
        try:
            return await asyncio.wait_for(
                call(),
                timeout=self.timeout_seconds,
            )

        except asyncio.TimeoutError as exc:
            raise AppError(
                504,
                "LLM_TIMEOUT",
                "Le fournisseur LLM n'a pas répondu à temps",
            ) from exc
        except Exception as exc:
            raise AppError(
                502,
                "LLM_PROVIDER_ERROR",
                "Une erreur est survenue lors de la communication avec le fournisseur LLM",
            ) from exc


def _validate_messages(messages: Sequence[LLMMessage]) -> list[LLMMessage]:
    if isinstance(messages, (str, bytes)) or not isinstance(messages, Sequence) or not messages:
        raise ValueError("At least one structured LLM message is required")
    normalized: list[LLMMessage] = []
    for message in messages:
        if (
            not isinstance(message, dict)
            or message.get("role") not in {"system", "user", "assistant"}
            or not isinstance(message.get("content"), str)
            or not message["content"].strip()
        ):
            raise ValueError("Structured LLM messages have an invalid shape")
        normalized.append({"role": message["role"], "content": message["content"]})
    if normalized[0]["role"] != "system" or normalized[-1]["role"] != "user":
        raise ValueError("Structured RAG messages must start with system and end with user")
    return normalized
