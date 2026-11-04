"""Table `dossiers_signature` — un document envoyé en signature électronique (DATABASE.md §4.20)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Final

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.horloge import en_utc, maintenant
from app.integrations.signature.base import StatutSignature
from app.models.base import Base, JSONBType, TimestampMixin, bigint_pk, check_in

if TYPE_CHECKING:
    from app.models.document import Document

#: Statuts d'un dossier : ceux de l'interface neutre du fournisseur (INT-06), lus sur l'énumération
#: plutôt que recopiés — le `CHECK` de la base et le vocabulaire du fournisseur ne divergent pas.
STATUTS_DOSSIER_SIGNATURE: Final[tuple[str, ...]] = tuple(
    statut.value for statut in StatutSignature
)

#: Le seul statut **ouvert** : la demande est chez le prestataire, le document attend ses
#: signatures. Tous les autres sont terminaux (`StatutSignature.est_terminal`), sauf `brouillon`,
#: qu'aucun dossier d'ETIC Docs ne porte en pratique — il est créé déjà envoyé.
STATUT_DOSSIER_OUVERT: Final[str] = StatutSignature.ENVOYE.value

#: Au-delà de ce délai après `envoye_le`, un dossier ouvert **sans** `dossier_externe_id` n'est
#: plus « en train de partir » : son envoi a été interrompu (arrêt du service, compensation en
#: échec). Le balayage le reprend, et l'annulation l'accepte (`services/signature/suivi.py`). Un
#: envoi dure au plus quelques dizaines de secondes : dix minutes ne coupent aucun envoi vivant.
DELAI_REPRISE_ENVOI: Final[timedelta] = timedelta(minutes=10)


def envoi_interrompu(statut: str, dossier_externe_id: str | None, envoye_le: datetime) -> bool:
    """Le dossier est-il ouvert sans identifiant externe depuis plus de `DELAI_REPRISE_ENVOI` ?"""
    return (
        statut == STATUT_DOSSIER_OUVERT
        and not dossier_externe_id
        and en_utc(envoye_le) <= maintenant() - DELAI_REPRISE_ENVOI
    )


#: Statuts qui closent un dossier, et seuls à porter `termine_le`.
STATUTS_DOSSIER_TERMINES: Final[tuple[str, ...]] = tuple(
    statut.value for statut in StatutSignature if statut.est_terminal
)

#: Index unique partiel « un dossier ouvert par document ». Cité tel quel dans le `409` qu'il fait
#: lever : deux envois simultanés du même document se départagent dessus.
INDEX_DOSSIER_OUVERT: Final[str] = "uq_dossiers_signature_ouvert"
_OUVERT: Final[str] = f"statut = '{STATUT_DOSSIER_OUVERT}'"


class DossierSignature(TimestampMixin, Base):
    """Une demande de signature électronique d'un document, de son envoi à sa fin (Lot 3).

    **Un dossier ouvert par document**, tenu par la base : l'index unique **partiel**
    `uq_dossiers_signature_ouvert` sur `document_id`, restreint à `statut = 'envoye'`. Les dossiers
    clos (signé, refusé, expiré, annulé) s'accumulent : un document refusé, revenu en brouillon,
    peut être renvoyé, et l'historique de ses envois reste lisible.

    **Ce qui n'est pas ici : une donnée de contact** (MET-18, NFR-05). `suivi` porte, pour chaque
    signataire, son ordre, son rôle métier, son statut et la date de ce statut — jamais son nom,
    son e-mail ni son téléphone, lus au moment de l'envoi et transmis au prestataire seulement.
    Le jeton de l'adresse de rappel n'est pas stocké non plus : son empreinte SHA-256 seule.

    Le dossier part avec son document (`ON DELETE CASCADE`), donc avec son étude
    (`services/suppression_etude.py`) : il ne dit rien sans lui. Une étude dont un dossier est
    encore ouvert, elle, ne se supprime pas : l'envoi s'annule d'abord.
    """

    __tablename__ = "dossiers_signature"
    __table_args__ = (
        sa.CheckConstraint(check_in("statut", STATUTS_DOSSIER_SIGNATURE), name="statut"),
        # Un dossier clos a une date de fin, et lui seul (comme `ck_documents_signe_le`).
        sa.CheckConstraint(
            f"({check_in('statut', STATUTS_DOSSIER_TERMINES)}) = (termine_le IS NOT NULL)",
            name="termine_le",
        ),
        sa.CheckConstraint(
            "dossier_externe_id IS NULL OR dossier_externe_id <> ''", name="dossier_externe_id"
        ),
        # Un identifiant du prestataire ne désigne qu'un dossier : le balayage et le rappel
        # retrouvent la ligne par lui.
        sa.UniqueConstraint("fournisseur", "dossier_externe_id"),
        # Index partiel, porté par les deux dialectes : sans `sqlite_where`, la suite de tests
        # n'exercerait pas l'invariant.
        sa.Index(
            INDEX_DOSSIER_OUVERT,
            "document_id",
            unique=True,
            postgresql_where=sa.text(_OUVERT),
            sqlite_where=sa.text(_OUVERT),
        ),
    )

    id: Mapped[int] = bigint_pk()

    #: Le document envoyé. `ON DELETE CASCADE` : le dossier part avec lui, y compris dans le
    #: `DELETE` unique de la suppression d'une étude.
    document_id: Mapped[int] = mapped_column(
        sa.BigInteger().with_variant(sa.Integer, "sqlite"),
        sa.ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    #: Nom du fournisseur qui porte la demande (`factice` en développement) — jamais interprété :
    #: le service de signature le pose, le balayage le relit pour retrouver son client.
    fournisseur: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Identifiant de la demande chez le fournisseur ; `NULL` tant qu'il n'a pas répondu — ou,
    #: au-delà de `DELAI_REPRISE_ENVOI`, si l'envoi a été interrompu (`envoi_interrompu`).
    dossier_externe_id: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    #: Statut chez le fournisseur (`StatutSignature`) ; `envoye` tant que le dossier est ouvert.
    statut: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Suivi par signataire, dans l'ordre : `[{"ordre", "role", "statut", "horodatage"}]`.
    #: Aucune donnée de contact (MET-18).
    suivi: Mapped[list[Any]] = mapped_column(JSONBType, nullable=False, default=list)

    #: SHA-256 (hex) du jeton de l'adresse de rappel donnée au fournisseur — jamais le jeton.
    jeton_retour_empreinte: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)

    #: Membre qui a envoyé le document (`membre_id` d'ETIC Members, jamais un nom — NFR-05).
    envoye_par: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Instant de l'envoi au fournisseur.
    envoye_le: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)

    #: Instant où ETIC Docs a constaté la fin du dossier ; `NULL` tant qu'il est ouvert.
    termine_le: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)

    #: Motif d'un refus, d'une expiration ou d'une annulation, rédigé pour l'utilisateur.
    motif_fin: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    #: PDF signé et certificat de preuve, déposés sur le Drive à côté du document (INT-04).
    pdf_signe_drive_file_id: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    certificat_drive_file_id: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    #: Échéance de la demande (INT-12) : celle que donne le prestataire, sinon l'envoi ou la
    #: dernière relance plus la validité réglée (`signature.validite_jours`). `NULL` : inconnue.
    expire_le: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)

    #: Instant du rappel d'expiration posté dans le canal d'étude ; `NULL` tant qu'aucun n'est
    #: parti depuis l'envoi ou la dernière relance — un seul rappel par échéance.
    rappel_expiration_le: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )

    document: Mapped[Document] = relationship("Document")

    @property
    def envoi_interrompu(self) -> bool:
        """Ouvert, sans identifiant externe, depuis plus de `DELAI_REPRISE_ENVOI`."""
        return envoi_interrompu(self.statut, self.dossier_externe_id, self.envoye_le)

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return (
            f"<DossierSignature id={self.id!r} document_id={self.document_id!r} "
            f"statut={self.statut!r}>"
        )
