from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from typing import Annotated


Titre = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Categorie = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class DocumentMetadataUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titre: Titre | None = None
    description: str | None = Field(default=None, max_length=4000)
    categorie: Categorie | None = None


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    titre: str
    description: str | None
    categorie: str
    nom_fichier: str
    type_mime: str
    version: int
    taille_octets: int
    empreinte_sha256: str
    statut: str
    cree_par: UUID
    cree_le: datetime
    modifie_le: datetime
    publie_le: datetime | None
