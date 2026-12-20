"""Client Ollama (synchrone et asynchrone) pour le module Agents SmartCampus AI."""

from __future__ import annotations

import os
from dataclasses import dataclass

import httpx
import requests

from agents.prompts import SYSTEM_PROMPT


class OllamaClientError(RuntimeError):
    """Erreur réseau ou protocole lors de l'appel à Ollama."""


class OllamaTimeoutError(OllamaClientError):
    """Dépassement du délai d'attente lors de l'appel à Ollama."""


@dataclass(frozen=True)
class LLMConfig:
    """Configuration centralisée du fournisseur LLM local (SA-33 / SA-36)."""

    provider: str = "ollama"
    base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    model_name: str = os.getenv(
        "LLM_MODEL_NAME",
        os.getenv("OLLAMA_MODEL", "mistral:instruct"),
    )
    temperature: float = 0.2
    top_p: float = 0.9
    max_tokens: int = 350
    num_ctx: int = int(os.getenv("LLM_CONTEXT_WINDOW_TOKENS", "2048"))
    timeout_seconds: int = int(os.getenv("LLM_TIMEOUT_SECONDS", "90"))
    system_prompt: str = SYSTEM_PROMPT

    def build_payload(self, messages: list[dict[str, str]]) -> dict:
        """Construit la requête JSON attendue par /api/chat d'Ollama."""
        return {
            "model": self.model_name,
            "messages": messages,
            "stream": False,
            "keep_alive": "10m",
            "options": {
                "temperature": self.temperature,
                "top_p": self.top_p,
                "num_predict": self.max_tokens,
                "num_ctx": self.num_ctx,
            },
        }


class OllamaClient:
    """Encapsule les appels HTTP vers Ollama (/api/chat et /api/tags)."""

    def __init__(self, config: LLMConfig | None = None):
        self.config = config or LLMConfig()

    @property
    def _chat_url(self) -> str:
        return f"{self.config.base_url.rstrip('/')}/api/chat"

    @property
    def _tags_url(self) -> str:
        return f"{self.config.base_url.rstrip('/')}/api/tags"

    @staticmethod
    def _extract_reply(data: dict) -> str:
        message = data.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise OllamaClientError("Invalid or empty reply from Ollama")
        return content

    def chat(self, messages: list[dict[str, str]]) -> str:
        """Appel synchrone à Ollama /api/chat."""
        try:
            response = requests.post(
                self._chat_url,
                json=self.config.build_payload(messages),
                timeout=self.config.timeout_seconds,
            )
            response.raise_for_status()
        except requests.Timeout as exc:
            raise OllamaTimeoutError("Ollama request timed out") from exc
        except requests.RequestException as exc:
            raise OllamaClientError("Ollama request failed") from exc
        return self._extract_reply(response.json())

    async def achat(self, messages: list[dict[str, str]]) -> str:
        """Appel asynchrone à Ollama /api/chat."""
        try:
            async with httpx.AsyncClient(timeout=float(self.config.timeout_seconds)) as client:
                response = await client.post(
                    self._chat_url,
                    json=self.config.build_payload(messages),
                )
                response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise OllamaTimeoutError("Ollama request timed out") from exc
        except httpx.HTTPError as exc:
            raise OllamaClientError("Ollama request failed") from exc
        return self._extract_reply(response.json())

    async def health_check(self) -> bool:
        """Vérifie la joignabilité d'Ollama sans lever d'exception."""
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                response = await client.get(self._tags_url)
                return response.status_code == 200
        except httpx.HTTPError:
            return False
