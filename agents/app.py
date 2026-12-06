"""Microservice FastAPI du module Agents (port 8001) consommé par le Backend."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field, model_validator

from agents.client import OllamaClientError, OllamaTimeoutError
from agents.service import OrientationAgentService


class ChatMessageInput(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class AgentChatRequest(BaseModel):
    """Contrat compatible avec AgentsServiceProvider (prompt) et appels multi-tours."""

    prompt: str | None = Field(default=None, min_length=1, max_length=12000)
    messages: list[ChatMessageInput] | None = None

    @model_validator(mode="after")
    def ensure_payload(self) -> AgentChatRequest:
        if not self.prompt and not self.messages:
            raise ValueError("Either 'prompt' or 'messages' must be provided")
        return self


class AgentChatResponse(BaseModel):
    response: str
    model: str


@lru_cache
def get_agent_service() -> OrientationAgentService:
    return OrientationAgentService()


def create_agents_app() -> FastAPI:
    """Construit l'application FastAPI du service Agents."""
    application = FastAPI(
        title="SmartCampus AI Agents Service",
        version="0.1.0",
        description="Service conversationnel orienté Ollama (qwen2.5:1.5b) pour SmartCampus AI.",
    )

    @application.get("/health")
    async def health(service: OrientationAgentService = Depends(get_agent_service)) -> dict:
        return await service.health()

    @application.post("/agent/chat", response_model=AgentChatResponse)
    async def agent_chat(
        payload: AgentChatRequest,
        service: OrientationAgentService = Depends(get_agent_service),
    ) -> AgentChatResponse:
        raw_messages = (
            [{"role": m.role, "content": m.content} for m in payload.messages]
            if payload.messages
            else None
        )
        try:
            reply = await service.reply(prompt=payload.prompt, messages=raw_messages)
        except OllamaTimeoutError as exc:
            raise HTTPException(status_code=504, detail=str(exc)) from exc
        except OllamaClientError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return AgentChatResponse(response=reply, model=service.config.model_name)

    return application


app = create_agents_app()
