from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, UUID4


class ConversationHistoryMessage(BaseModel):
    """Unpersisted conversation context supplied by the client."""

    model_config = ConfigDict(str_strip_whitespace=True)

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ConversationRequest(BaseModel):
    """Données reçues pour envoyer un message dans une conversation."""

    model_config = ConfigDict(str_strip_whitespace=True)

    session_id: UUID4 | None = None
    message: str = Field(min_length=1, max_length=4000)
    history: list[ConversationHistoryMessage] = Field(
        default_factory=list,
        max_length=20,
    )


class ConversationResponse(BaseModel):
    """Réponse retournée après le traitement du message."""

    session_id: str | None
    response: str