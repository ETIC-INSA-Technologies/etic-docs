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
    …) — MET-04, MET-05, §8.3. Le phasage technique n'en est pas un (§15.11).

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

    #: Archivage (ADM-03) : un type archivé n'est plus proposé à la génération ni à l'import,
    #: mais reste lisible et filtrable. Un type que des documents utilisent ne se supprime
    #: pas : il s'archive.
    archive: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=sa.false())

    #: Le type **peut recevoir des avenants** (§15.15) : seuls ces types sont proposés comme
    #: document d'origine à un type d'avenant. Faux pour un type d'avenant lui-même — un avenant
    #: complète le document d'origine, jamais un autre avenant (`services/avenants.py`).
    accepte_avenants: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, server_default=sa.false()
    )

    #: Balises que les documents de ce type remplissent (`types_document_balises`, §15.15) :
    #: définies une fois dans le référentiel des balises, triées par clé.
    balises: Mapped[list[Balise]] = relationship(
        "Balise",
        secondary="types_document_balises",
        back_populates="types_document",
        order_by="Balise.cle",
        passive_deletes=True,
    )

    documents: Mapped[list[Document]] = relationship(
        "Document",
        back_populates="type_document",
        passive_deletes="all",
    )

    #: Types que ce type **complète** (`types_document_avenants`, §5.3) : non vide, c'est un
    #: type d'avenant — AV → CE, CC, BC ; ARM → RM. Triés par code.
    types_parents: Mapped[list[TypeDocument]] = relationship(
        "TypeDocument",
        secondary="types_document_avenants",
        primaryjoin="TypeDocument.id == TypeDocumentAvenant.type_avenant_id",
        secondaryjoin="TypeDocument.id == TypeDocumentAvenant.type_parent_id",
        order_by="TypeDocument.code",
        back_populates="types_avenant",
        passive_deletes=True,
    )

    #: Types d'avenant qui complètent ce type — l'inverse de `types_parents`.
    types_avenant: Mapped[list[TypeDocument]] = relationship(
        "TypeDocument",
        secondary="types_document_avenants",
        primaryjoin="TypeDocument.id == TypeDocumentAvenant.type_parent_id",
        secondaryjoin="TypeDocument.id == TypeDocumentAvenant.type_avenant_id",
        order_by="TypeDocument.code",
        back_populates="types_parents",
        passive_deletes=True,
    )

    @property
    def types_parents_ids(self) -> list[int]:
        """Identifiants des types que ce type complète (lus par `TypeDocumentOut`)."""
        return [parent.id for parent in self.types_parents]

    @property
    def types_avenant_ids(self) -> list[int]:
        """Identifiants des types d'avenant qui complètent ce type (lus par `TypeDocumentOut`)."""
        return [avenant.id for avenant in self.types_avenant]

    @property
    def balises_ids(self) -> list[int]:
        """Identifiants des balises que ce type emploie (lus par `TypeDocumentOut`)."""
        return [balise.id for balise in self.balises]

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<TypeDocument id={self.id!r} code={self.code!r}>"
