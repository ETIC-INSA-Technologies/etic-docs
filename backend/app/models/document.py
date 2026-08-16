"""Table `documents` — référence d'un fichier du Drive partagé (DATABASE.md §4.5)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import STATUTS_DOCUMENT
from app.models.base import Base, TimestampMixin, bigint_pk, check_in

if TYPE_CHECKING:
    from app.models.etude import Etude
    from app.models.type_document import TypeDocument


class Document(TimestampMixin, Base):
    """Métadonnées d'un fichier stocké sur le Drive partagé (§8.1, §8.2, INT-03/INT-04).

    **Aucune colonne de contenu binaire** : les fichiers vivent sur le Drive, la base ne
    porte que la référence (INT-04).
    """

    __tablename__ = "documents"
    __table_args__ = (
        # Domaine de valeurs garanti par la base ; les **transitions** sont contrôlées par
        # la machine à états applicative (DATA-03, DATABASE.md §6).
        sa.CheckConstraint(check_in("statut", STATUTS_DOCUMENT), name="statut"),
    )

    id: Mapped[int] = bigint_pk()

    #: `ON DELETE RESTRICT` : on ne supprime pas une étude encore référencée — la
    #: suppression de documents est un acte explicite, journalisé.
    etude_id: Mapped[int] = mapped_column(
        sa.BigInteger().with_variant(sa.Integer, "sqlite"),
        sa.ForeignKey("etudes.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    type_document_id: Mapped[int] = mapped_column(
        sa.BigInteger().with_variant(sa.Integer, "sqlite"),
        sa.ForeignKey("types_document.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    #: Identifiant du fichier sur le Drive partagé — l'ouverture passe par le lien Drive,
    #: jamais par un contenu en base.
    drive_file_id: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)

    #: Nom du fichier au moment du référencement.
    nom_fichier: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: `brouillon` | `envoye` | `signe` (DATA-03, INT-06).
    statut: Mapped[str] = mapped_column(sa.Text, nullable=False, index=True)

    etude: Mapped[Etude] = relationship("Etude", back_populates="documents")
    type_document: Mapped[TypeDocument] = relationship("TypeDocument", back_populates="documents")

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<Document id={self.id!r} statut={self.statut!r}>"
