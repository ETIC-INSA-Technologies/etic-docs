"""Table `types_document` — référentiel configurable (DATABASE.md §4.3)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import FAMILLES_DOCUMENT, ROLES_METIER
from app.models.base import Base, TimestampMixin, bigint_pk, check_in

if TYPE_CHECKING:
    from app.models.balise import Balise
    from app.models.document import Document


class TypeDocument(TimestampMixin, Base):
    """Type de document (`PC`, `NDA`, `CE`, `CC`, `BC`, `AV`, `RM`, `ARM`, `FA`, `FI`, `FS`,
    `PT`, …) — MET-04, MET-05, §8.3.

    La `famille` classe le type et **décide de son comportement** : seuls les types de la
    famille `intervenant` (RM, ARM) portent un intervenant sur leurs documents (MET-16).
    Elle est administrable (ADM-03) : le code d'un type ne présume de rien.
    """

    __tablename__ = "types_document"
    __table_args__ = (
        sa.CheckConstraint(check_in("famille", FAMILLES_DOCUMENT), name="famille"),
        sa.CheckConstraint(check_in("role_destinataire", ROLES_METIER), name="role_destinataire"),
    )

    id: Mapped[int] = bigint_pk()

    code: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)
    libelle: Mapped[str] = mapped_column(sa.Text, nullable=False)
    famille: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: **Clé de rôle métier** (DATABASE.md §2) — jamais le nom interne HubSpot
    #: (`signataire_decideur`, …) : la résolution passe par le module de mapping unique
    #: du code (MET-03, MET-05).
    role_destinataire: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Fichier template dans `ETIC Docs/Templates` (ADM-03) ; nul tant qu'aucun template
    #: n'est associé.
    template_drive_file_id: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    #: Désactivation logique (ADM-03) — jamais de suppression d'un type référencé.
    actif: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=sa.true())

    balises: Mapped[list[Balise]] = relationship(
        "Balise",
        back_populates="type_document",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Balise.ordre",
    )

    documents: Mapped[list[Document]] = relationship(
        "Document",
        back_populates="type_document",
        passive_deletes="all",
    )

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<TypeDocument id={self.id!r} code={self.code!r}>"
