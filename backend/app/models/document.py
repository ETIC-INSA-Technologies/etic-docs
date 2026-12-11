"""Table `documents` — référence d'un fichier du Drive partagé (DATABASE.md §4.5)."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import (
    ORIGINE_DOCUMENT_GENERE,
    ORIGINE_DOCUMENT_IMPORTE,
    ORIGINES_DOCUMENT,
    STATUTS_DOCUMENT,
)
from app.models.base import Base, TimestampMixin, bigint_pk, check_in

if TYPE_CHECKING:
    from app.models.etude import Etude
    from app.models.type_document import TypeDocument

#: Index unique partiel d'un brouillon généré par cible (GEN-06) ; nommé dans le `409` qu'il
#: fait lever (`details.contrainte`).
INDEX_BROUILLON_GENERE = "uq_documents_brouillon_genere"
_BROUILLON_GENERE = f"statut = 'brouillon' AND origine = '{ORIGINE_DOCUMENT_GENERE}'"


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
        # Même raison pour le livrable désigné (MET-20) : « aucun livrable » vaut `NULL`.
        sa.CheckConstraint("livrable_id IS NULL OR livrable_id <> ''", name="livrable_id"),
        # Même raison pour le signataire retenu à la génération.
        sa.CheckConstraint(
            "signataire_contact_id IS NULL OR signataire_contact_id <> ''",
            name="signataire_contact_id",
        ),
        sa.CheckConstraint(check_in("origine", ORIGINES_DOCUMENT), name="origine"),
        # Même raison que ci-dessus : « pas de PDF exporté » n'a qu'une forme, `NULL`.
        sa.CheckConstraint(
            "pdf_drive_file_id IS NULL OR pdf_drive_file_id <> ''", name="pdf_drive_file_id"
        ),
        # Un fichier du Drive n'est le PDF que d'un seul document : un second export met
        # l'ancien à la corbeille (GEN-05), il ne le laisse pas référencé deux fois.
        sa.UniqueConstraint("pdf_drive_file_id", name="uq_documents_pdf_drive_file_id"),
        # Un document signé a une date de signature, et lui seul (§15.16).
        sa.CheckConstraint("(statut = 'signe') = (signe_le IS NOT NULL)", name="signe_le"),
        # Un numéro d'intervenant commence à 1 (§15.29).
        sa.CheckConstraint(
            "numero_intervenant IS NULL OR numero_intervenant >= 1", name="numero_intervenant"
        ),
        # « Auteur inconnu » n'a qu'une forme, `NULL`.
        sa.CheckConstraint("cree_par IS NULL OR cree_par <> ''", name="cree_par"),
        # Au plus un brouillon **généré** par étude, type et cible (GEN-06) : la régénération
        # le remplace, et la base tranche entre deux premières générations simultanées. Les
        # `coalesce` rendent « aucune cible » comparable (deux `NULL` ne se valent pas dans un
        # index unique). Index partiel, porté par les deux dialectes (`0035`).
        sa.Index(
            INDEX_BROUILLON_GENERE,
            "etude_id",
            "type_document_id",
            sa.text("coalesce(hubspot_contact_id, '')"),
            sa.text("coalesce(livrable_id, '')"),
            sa.text("coalesce(document_parent_id, 0)"),
            unique=True,
            postgresql_where=sa.text(_BROUILLON_GENERE),
            sqlite_where=sa.text(_BROUILLON_GENERE),
        ),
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
    #: **Invariant applicatif** (`services/documents.py::verifier_intervenant`) : renseigné
    #: exactement pour les documents dont le type a l'intervenant pour cible (`core/natures.py`),
    #: nul pour tous les autres. La base ne peut pas le dire — la cible se lit sur le type,
    #: et un `CHECK` ne franchit pas la table ; elle garantit seulement que la valeur, quand
    #: elle existe, n'est pas vide.
    hubspot_contact_id: Mapped[str | None] = mapped_column(sa.Text, nullable=True, index=True)

    #: Livrable désigné par un **document de livrable** (MET-20, le PVFR) : l'identifiant que
    #: porte le livrable dans le JSON d'étude (`livrables[].id`), stable au renommage comme au
    #: déplacement. Son numéro (L1, L2… : sa position) et son nom se lisent dans le JSON au
    #: moment où ils servent.
    #:
    #: **Invariant applicatif** (`services/documents.py::verifier_livrable`), tenu à l'import et
    #: à la génération : renseigné exactement pour les documents dont le type a le livrable pour
    #: cible (`core/natures.py`), avec un livrable présent dans le JSON à ce moment ; nul pour
    #: tous les autres. Un livrable qui disparaît ensuite du JSON laisse le document **orphelin** :
    #: signalé (`livrable_pvfr_orphelin`), pas effacé.
    livrable_id: Mapped[str | None] = mapped_column(sa.Text, nullable=True, index=True)

    #: Contact « Signataire » de la transaction retenu à la génération : identifiant de contact
    #: HubSpot seul (MET-18). Choisi dans la fenêtre quand plusieurs contacts portent le
    #: libellé, sinon le seul qui le porte ; nul pour un document qui ne lit pas le signataire,
    #: ou importé. L'envoi en signature l'adresse à ce contact (SIG-02).
    signataire_contact_id: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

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

    #: Date de signature (§15.16) : renseignée exactement pour un document `signe`, ce que la
    #: base garantit. Saisie à l'import d'un document déjà signé (`services/documents.py`) ;
    #: **présumée** au passage manuel à `signe` — date du jour, pas celle portée par le
    #: document ; réelle par la signature électronique. Citée par les avenants
    #: (`avenant.date_origine`).
    signe_le: Mapped[date | None] = mapped_column(sa.Date, nullable=True)

    #: Document d'origine qu'un **avenant** complète (§5.3, décision §15.14) : toujours le
    #: document d'origine, jamais un autre avenant. `ON DELETE NO ACTION` : un document qui a des
    #: avenants ne disparaît pas sans eux, mais la vérification attend la fin de l'instruction —
    #: un `DELETE` qui emporte le parent **et** ses avenants passe d'un coup (suppression d'une
    #: étude), un parent supprimé seul est refusé.
    #:
    #: **Invariant applicatif** (`services/avenants.py::verifier_parent`), tenu **à l'écriture**
    #: — import et génération : renseigné exactement pour les documents dont le type est un type
    #: d'avenant (`types_document_avenants`), avec un parent de la même étude, signé, d'un type
    #: lié et qui n'est pas lui-même un avenant ; nul pour tous les autres. Non rétroactif : un
    #: document référencé avant que son type ne devienne un type d'avenant reste sans parent.
    document_parent_id: Mapped[int | None] = mapped_column(
        sa.BigInteger().with_variant(sa.Integer, "sqlite"),
        sa.ForeignKey("documents.id", ondelete="NO ACTION"),
        nullable=True,
        index=True,
    )

    #: **Numéro d'intervenant** que porte un RM (§15.29) : le rang du premier RM de son
    #: intervenant dans l'étude, repris par les RM suivants de la même personne et lu par ses
    #: avenants (référence `3732/RM2/AV1`, nom `3732 - RM2 AV1 - …`). Posé à la création du
    #: RM, généré ou importé (`services/nommage.py::attribuer`), jamais changé ensuite : une
    #: régénération garde la ligne (GEN-06). Nul pour tout autre document.
    numero_intervenant: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)

    #: Membre ETIC Members qui a fait entrer le **fichier actuel** : son import (ADM-02) ou sa
    #: génération (GEN-03). Une régénération qui garde la ligne (GEN-06) le remplace par son
    #: propre auteur ; le précédent reste dans le journal d'audit. Le `membre_id` seul, jamais
    #: un nom (NFR-05) : le nom est lu dans l'annuaire au moment de l'afficher
    #: (`services/noms_membres.py`). Nul pour un document antérieur dont le journal d'audit ne
    #: nommait pas l'auteur (migration `0049`).
    cree_par: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    etude: Mapped[Etude] = relationship("Etude", back_populates="documents")
    type_document: Mapped[TypeDocument] = relationship("TypeDocument", back_populates="documents")

    document_parent: Mapped[Document | None] = relationship(
        "Document", remote_side="Document.id", back_populates="avenants"
    )
    #: Avenants de ce document, dans l'ordre de leur création ; chaque type se numérote à part
    #: (`services/avenants.py::rang`) — par `id`, pas `created_at` (DATABASE.md §4.5).
    avenants: Mapped[list[Document]] = relationship(
        "Document",
        back_populates="document_parent",
        order_by="Document.id",
        passive_deletes="all",
    )

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<Document id={self.id!r} statut={self.statut!r}>"
