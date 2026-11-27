"""Table `types_document` — référentiel configurable (DATABASE.md §4.3)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core import natures, references
from app.core.constants import FAMILLES_DOCUMENT, ROLES_METIER
from app.core.natures import CODES_NATURE
from app.models.base import Base, TimestampMixin, bigint_pk, check_in

if TYPE_CHECKING:
    from app.models.balise import Balise
    from app.models.document import Document
    from app.models.type_document_template import TypeDocumentTemplate


class TypeDocument(TimestampMixin, Base):
    """Type de document — MET-04, MET-05, §8.3. Le phasage technique n'en est pas un (§15.11).

    Deux sortes de types (MET-04 amendée) : les **types de référence**, un par nature
    (`core/natures.py` : PC, NDA, CE, CC, BC, CEAV, CCAV, BCAV, CERU, BCRE, BCRU, PVFR, PVF,
    RM, RMAV, RMRU), semés au démarrage, dont la nature fixe le code, la famille et la
    cible ; et les **types libres** (FA, FI, FS…), créés dans l'admin, dont la famille décide de
    la cible.

    La **cible** (`cible`) décide du comportement : un document d'un type qui a l'intervenant
    pour cible désigne un intervenant (MET-16). La `famille` ne fait plus que classer le type à
    l'affichage.
    """

    __tablename__ = "types_document"
    __table_args__ = (
        sa.CheckConstraint(check_in("famille", FAMILLES_DOCUMENT), name="famille"),
        sa.CheckConstraint(check_in("role_destinataire", ROLES_METIER), name="role_destinataire"),
        sa.CheckConstraint(check_in("nature", CODES_NATURE), name="nature"),
        # Le code d'un type de référence est celui de sa nature : l'un ne va pas sans l'autre.
        sa.CheckConstraint("nature IS NULL OR nature = code", name="nature_code"),
    )

    id: Mapped[int] = bigint_pk()

    code: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)
    libelle: Mapped[str] = mapped_column(sa.Text, nullable=False)
    famille: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Nature du **type de référence** (`core/natures.py`, MET-04 amendée) ; nulle pour un type
    #: libre. Unique : un type de référence par nature.
    nature: Mapped[str | None] = mapped_column(sa.Text, nullable=True, unique=True)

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

    #: Templates propres à un type de contrat d'étude (`types_document_templates`, MET-04
    #: amendée). Une liste de types les charge d'avance (`types_document.lister`, types
    #: d'avenant des documents servis) : `est_proposable` les lit.
    templates_par_contrat: Mapped[list[TypeDocumentTemplate]] = relationship(
        "TypeDocumentTemplate",
        back_populates="type_document",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="TypeDocumentTemplate.type_contrat",
    )

    #: Types que ce type **complète** (`types_document_avenants`, §5.3) : non vide, c'est un
    #: type d'avenant — CEAV → CE ; RMAV, RMRU → RM. Triés par code.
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
    def reference(self) -> bool:
        """Type de référence (une nature) plutôt que type libre (lu par `TypeDocumentOut`)."""
        return self.nature is not None

    @property
    def code_affiche(self) -> str:
        """Code tel qu'un humain le lit (§15.29) : `CE AV` pour CEAV, l'origine et la sorte
        séparées d'une espace ; tout autre code tel quel (`core/references.py::code_affiche`).
        Lu par les schémas de sortie : l'admin et la carte ne le recalculent pas."""
        return references.code_affiche(self.code, self.nature)

    @property
    def cible(self) -> str:
        """Ce que ses documents désignent en plus de l'étude : rien (`etude`), un intervenant
        (MET-16) ou un livrable (MET-20) — par sa nature, ou par sa famille pour un type libre
        (`core/natures.py::cible`). Lu par `TypeDocumentOut`."""
        return natures.cible(nature=self.nature, famille=self.famille)

    @property
    def demande_acompte(self) -> bool:
        """Sa génération ouvre la fenêtre d'acompte (GEN-18) — par sa nature seule
        (`core/natures.py::demande_acompte`) : la PC, la CE et le BC."""
        return natures.demande_acompte(self.nature)

    @property
    def hors_categorie(self) -> bool:
        """L'autre document (§15.59) : importé seulement, sous le nom saisi, sans template ni
        lien d'avenant (`core/natures.py::hors_categorie`). Lu par `TypeDocumentOut`."""
        return natures.hors_categorie(self.nature)

    @property
    def templates_contrat(self) -> dict[str, str]:
        """Template propre à chaque type de contrat qui en a un (lu par `TypeDocumentOut`)."""
        return {
            ligne.type_contrat: ligne.template_drive_file_id for ligne in self.templates_par_contrat
        }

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
