from typing import Annotated, Literal
from uuid import UUID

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


class ConversationDocumentSource(BaseModel):
    """Public citation fields for an official document source."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["document"]
    document_id: UUID
    title: str | None = None
    document_version: int = Field(ge=1)
    page_start: int | None = Field(default=None, ge=1)
    page_end: int | None = Field(default=None, ge=1)
    section: str | None = None
    excerpt: str


class ConversationWebSource(BaseModel):
    """Public citation fields for an indexed official web source."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["web"]
    institution: Literal["IIT", "ISB"]
    title: str | None
    canonical_url: str
    domain: str
    section: str | None = None
    excerpt: str
    source_id: UUID
    source_version: int = Field(ge=1)


ConversationSource = Annotated[
    ConversationDocumentSource | ConversationWebSource,
    Field(discriminator="kind"),
]


class ConversationResponse(BaseModel):
    """Réponse retournée après le traitement du message."""

    session_id: str | None
    response: str
    sources: list[ConversationSource] = Field(default_factory=list)
