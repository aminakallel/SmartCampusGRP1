from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, CheckConstraint, DateTime, String, Text, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class OfficialDocument(Base):
    __tablename__ = "documents_officiels"
    __table_args__ = (
        CheckConstraint("length(trim(titre)) > 0", name="ck_documents_officiels_titre"),
        CheckConstraint("taille_octets BETWEEN 1 AND 20971520", name="ck_documents_officiels_taille"),
        CheckConstraint("statut IN ('BROUILLON', 'PUBLIE')", name="ck_documents_officiels_statut"),
        CheckConstraint("version >= 1", name="ck_documents_officiels_version"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    titre: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=True)
    categorie: Mapped[str] = mapped_column(String(80), nullable=False)
    nom_fichier: Mapped[str] = mapped_column(String(255), nullable=False)
    cle_stockage: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    type_mime: Mapped[str] = mapped_column(String(100), nullable=False, default="application/pdf")
    version: Mapped[int] = mapped_column(nullable=False, default=1, server_default=text("1"))
    taille_octets: Mapped[int] = mapped_column(BigInteger, nullable=False)
    empreinte_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    statut: Mapped[str] = mapped_column(String(20), nullable=False, default="BROUILLON")
    # The SQL migration enforces this FK; the user table is not mapped in this ORM metadata.
    cree_par: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False
    )
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    modifie_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    publie_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
