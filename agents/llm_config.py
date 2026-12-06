"""
SmartCampus AI - Configuration officielle du service LLM (Tâches SA-4, SA-33, SA-36)
Responsable sélection : Amina Kallel (SA-33)
Consommateurs : Roua (SA-36/SA-37 - Backend & Mémoire), Tasnime (SA-34 - Dialecte)
"""

from agents.client import LLMConfig, OllamaClient
from agents.prompts import build_chat_messages

llm_settings = LLMConfig()
_default_client = OllamaClient(llm_settings)


def generate_chat_response(messages: list[dict[str, str]]) -> str:
    """Fonction utilitaire prête à être appelée par le service chat (SA-36)."""
    full_messages = build_chat_messages(
        messages=messages,
        system_prompt=llm_settings.system_prompt,
    )
    return _default_client.chat(full_messages)
