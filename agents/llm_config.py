import os
import requests
from dataclasses import dataclass

@dataclass(frozen=True)
class LLMConfig:
    provider: str = "ollama"
    base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    model_name: str = os.getenv("LLM_MODEL_NAME", "qwen2.5:1.5b")
    temperature: float = 0.2
    top_p: float = 0.9
    max_tokens: int = 350
    timeout_seconds: int = 60

    system_prompt: str = (
        "Tu es l'assistant officiel d'orientation universitaire de SmartCampus AI "
        "pour l'IIT (Institut International de Technologie) et l'ISB (International School of Business) à Sfax. "
        "Réponds dans la langue du candidat (Français, Dialecte tunisien ou Arabizi). "
        "Base-toi uniquement sur les données officielles IIT/ISB sans inventer de filières ni de tarifs."
    )

llm_settings = LLMConfig()

def generate_chat_response(messages: list[dict]) -> str:
    """Fonction utilitaire prête à être appelée par le service chat (SA-36)."""
    full_messages = [{"role": "system", "content": llm_settings.system_prompt}] + messages
    payload = {
        "model": llm_settings.model_name,
        "messages": full_messages,
        "stream": False,
        "options": {
            "temperature": llm_settings.temperature,
            "top_p": llm_settings.top_p,
            "num_predict": llm_settings.max_tokens,
        },
    }
    response = requests.post(
        f"{llm_settings.base_url}/api/chat",
        json=payload,
        timeout=llm_settings.timeout_seconds,
    )
    response.raise_for_status()
    return response.json()["message"]["content"]