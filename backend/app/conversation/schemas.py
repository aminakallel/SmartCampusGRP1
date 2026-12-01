from pydantic import BaseModel, ConfigDict, Field


class ConversationRequest(BaseModel):
    """Données reçues pour envoyer un message dans une conversation."""

    model_config = ConfigDict(str_strip_whitespace=True)

    session_id: str = Field(min_length=1)
    message: str = Field(min_length=1, max_length=4000)


class ConversationResponse(BaseModel):
    """Réponse retournée après le traitement du message."""

    session_id: str
    response: str