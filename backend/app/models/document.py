"""Table `documents` — référence d'un fichier du Drive partagé (DATABASE.md §4.5)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import ORIGINE_DOCUMENT_IMPORTE, ORIGINES_DOCUMENT, STATUTS_DOCUMENT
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
        # Un identifiant de contact vide ne désigne personne : il vaudrait `NULL`, et le
        # filtre de l'explorateur (ADM-01) comme l'invariant de MET-16 auraient deux formes
        # de « pas d'intervenant » à distinguer. La base n'en admet qu'une.
        sa.CheckConstraint(
            "hubspot_contact_id IS NULL OR hubspot_contact_id <> ''", name="hubspot_contact_id"
        ),
        sa.CheckConstraint(check_in("origine", ORIGINES_DOCUMENT), name="origine"),
        # Même raison que ci-dessus : « pas de PDF exporté » n'a qu'une forme, `NULL`.
        sa.CheckConstraint(
            "pdf_drive_file_id IS NULL OR pdf_drive_file_id <> ''", name="pdf_drive_file_id"
        ),
        # Un fichier du Drive n'est le PDF que d'un seul document : un second export met
        # l'ancien à la corbeille (GEN-05), il ne le laisse pas référencé deux fois.
        sa.UniqueConstraint("pdf_drive_file_id", name="uq_documents_pdf_drive_file_id"),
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

    #: Intervenant désigné par un **document intervenant** (MET-16) : identifiant de contact
    #: HubSpot, et rien d'autre — ni nom, ni adresse, ni date de naissance, ni numéro de
    #: sécurité sociale (MET-18, NFR-05). Ces données se lisent dans HubSpot au moment où
    #: elles servent, et ne sont jamais écrites ici.
    #:
    #: **Invariant applicatif** (`services/documents.py::_verifier_intervenant`) : renseigné
    #: exactement pour les documents dont le type appartient à la famille `intervenant`, nul
    #: pour tous les autres. La base ne peut pas le dire — la famille vit sur `types_document`,
    #: et un `CHECK` ne franchit pas la table ; elle garantit seulement que la valeur, quand
    #: elle existe, n'est pas vide.
    hubspot_contact_id: Mapped[str | None] = mapped_column(sa.Text, nullable=True, index=True)

    #: Identifiant Drive du **PDF exporté** du document (GEN-05), produit à la demande, à côté
    #: de lui et rattaché à lui. Une colonne plutôt qu'une seconde ligne : le PDF n'est pas un
    #: document de plus dans l'explorateur ni dans la carte, c'est une autre forme du même
    #: document, qui partage son type, son étude, son intervenant et son statut. Nul tant
    #: qu'aucun export n'a été demandé ; un second export met l'ancien PDF à la corbeille et
    #: réécrit cette colonne, Drive tolérant les homonymes.
    pdf_drive_file_id: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    #: `importe` (ADM-02) | `genere` (GEN-03) — ce qui a fait entrer le fichier dans ETIC Docs.
    #:
    #: Deux usages, et aucun autre : GEN-06 ne remplace un brouillon que si ETIC Docs l'a
    #: **produit** — un fichier déposé par un membre ne part pas à la corbeille parce qu'on
    #: régénère son type —, et GEN-05 n'exporte que ce qui est exportable, un `.docx` ou un PDF
    #: importé n'étant pas un document natif Google.
    origine: Mapped[str] = mapped_column(
        sa.Text, nullable=False, server_default=sa.text(f"'{ORIGINE_DOCUMENT_IMPORTE}'")
    )

    etude: Mapped[Etude] = relationship("Etude", back_populates="documents")
    type_document: Mapped[TypeDocument] = relationship("TypeDocument", back_populates="documents")

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<Document id={self.id!r} statut={self.statut!r}>"
