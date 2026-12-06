"""Service métier d'orchestration conversationnelle SmartCampus AI."""

from __future__ import annotations

from agents.client import LLMConfig, OllamaClient
from agents.prompts import build_chat_messages


class OrientationAgentService:
    """Prépare le contexte conversationnel et interroge le modèle Ollama retenu."""

    def __init__(self, client: OllamaClient | None = None, config: LLMConfig | None = None):
        self.config = config or (client.config if client else LLMConfig())
        self.client = client or OllamaClient(self.config)

    async def reply(
        self,
        *,
        prompt: str | None = None,
        messages: list[dict[str, str]] | None = None,
    ) -> str:
        """Génère une réponse d'orientation à partir d'un prompt ou d'un historique."""
        chat_messages = build_chat_messages(
            prompt=prompt,
            messages=messages,
            system_prompt=self.config.system_prompt,
        )
        return await self.client.achat(chat_messages)

    async def health(self) -> dict[str, object]:
        """Retourne l'état du service Agents et la disponibilité d'Ollama."""
        ollama_ok = await self.client.health_check()
        return {
            "status": "ok",
            "provider": self.config.provider,
            "model": self.config.model_name,
            "ollama_reachable": ollama_ok,
        }
