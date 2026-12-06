"""Fournisseur LLM direct vers Ollama (SA-33 : qwen2.5:1.5b)."""

from __future__ import annotations

import httpx

from app.llm.providers import LLMProvider

DEFAULT_SYSTEM_PROMPT = (
    "Tu es l'assistant officiel d'orientation universitaire de SmartCampus AI "
    "pour l'IIT (Institut International de Technologie) et l'ISB "
    "(International School of Business) à Sfax, Tunisie. "
    "Réponds de façon concise et structurée dans la langue du candidat "
    "(Français, Dialecte tunisien ou Arabizi) en t'appuyant uniquement "
    "sur les parcours officiels IIT/ISB."
)


class OllamaLLMProvider(LLMProvider):
    """Provider qui communique directement avec le serveur Ollama (/api/chat)."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        model: str = "qwen2.5:1.5b",
        temperature: float = 0.2,
        top_p: float = 0.9,
        max_tokens: int = 350,
        timeout_seconds: float = 90.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.url = f"{base_url.rstrip('/')}/api/chat"
        self.model = model
        self.temperature = temperature
        self.top_p = top_p
        self.max_tokens = max_tokens
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    async def generate(self, prompt: str) -> str:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": DEFAULT_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            "stream": False,
            "keep_alive": "10m",
            "options": {
                "temperature": self.temperature,
                "top_p": self.top_p,
                "num_predict": self.max_tokens,
            },
        }
        async with httpx.AsyncClient(
            timeout=self.timeout_seconds,
            transport=self.transport,
        ) as client:
            response = await client.post(self.url, json=payload)
            response.raise_for_status()

        data = response.json()
        message = data.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Invalid response from Ollama")
        return content
