"""Module Agents de SmartCampus AI : configuration LLM, microservice Ollama et évaluation."""

from agents.client import LLMConfig, OllamaClient
from agents.llm_config import generate_chat_response, llm_settings
from agents.service import OrientationAgentService

__all__ = [
    "LLMConfig",
    "OllamaClient",
    "OrientationAgentService",
    "generate_chat_response",
    "llm_settings",
]
