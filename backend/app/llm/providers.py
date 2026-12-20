
from abc import ABC, abstractmethod
from typing import Literal, TypedDict


class LLMMessage(TypedDict):
    role: Literal["system", "user", "assistant"]
    content: str


class LLMProvider(ABC):
    """Interface commune pour tous les fournisseurs LLM."""

    supports_structured_messages = False

    @abstractmethod
    async def generate(self, prompt: str) -> str:
        """
        Générer une réponse à partir d'un prompt.

        Args:
            prompt: Le message envoyé au modèle.

        Returns:
            La réponse générée par le modèle.
        """
        pass

    async def generate_messages(self, messages: list[LLMMessage]) -> str:
        """Legacy text-only fallback; role-aware providers should override this."""
        rendered = "\n\n".join(
            f"[{message['role'].upper()}]\n{message['content']}"
            for message in messages
        )
        return await self.generate(rendered)
