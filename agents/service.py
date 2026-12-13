"""Service métier d'orchestration conversationnelle SmartCampus AI."""

from __future__ import annotations

import re

from agents.client import LLMConfig, OllamaClient
from agents.prompts import build_chat_messages


_GREETING_MESSAGES = {"bonjour", "salut", "bonsoir", "hello", "aslema", "salam"}
_CHECK_IN_MESSAGES = {
    "cv",
    "ça va",
    "ca va",
    "comment ça va",
    "comment ca va",
}


def _normalized_short_message(content: str) -> str:
    return re.sub(r"[?!.,…]+$", "", content.casefold().strip()).strip()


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
        user_messages = [
            _normalized_short_message(message["content"])
            for message in chat_messages
            if message["role"] == "user"
        ]
        if user_messages and user_messages[-1] in _GREETING_MESSAGES:
            return (
                "Bonjour ! Comment puis-je vous aider pour votre orientation "
                "à l'IIT ou à l'ISB ?"
            )
        if (
            len(user_messages) >= 2
            and user_messages[-2] in _GREETING_MESSAGES
            and user_messages[-1] in _CHECK_IN_MESSAGES
        ):
            return (
                "Ça va bien, merci ! Et vous ? Je peux aussi vous aider à "
                "découvrir les formations de l'IIT ou de l'ISB."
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
