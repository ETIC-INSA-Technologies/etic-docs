"""Table `erreurs` — journal des erreurs (DATABASE.md §4.21, cahier ADM-07)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import DOMAINES_ERREUR, NIVEAUX_ERREUR, SERVICES_ERREUR
from app.models.base import Base, JSONBType, bigint_pk, check_in

_ERREUR_OUVERTE = sa.text("traitee_le IS NULL")


class Erreur(Base):
    """Une erreur du journal, et ses occurrences tant qu'elle n'est pas traitée.

    Distincte du journal d'audit, qui ne consigne que des actions qui ont eu lieu : ici, tout ce
    que le backend journalise au niveau `WARNING` ou plus. Une ligne par **épisode** : la même
    erreur (même `empreinte`) répétée incrémente `occurrences` ; une fois traitée, sa récidive
    ouvre une ligne neuve. Purgée `CONSERVATION_ERREURS_JOURS` après sa dernière occurrence.
    """

    __tablename__ = "erreurs"
    __table_args__ = (
        sa.CheckConstraint(check_in("niveau", NIVEAUX_ERREUR), name="niveau"),
        sa.CheckConstraint(check_in("domaine", DOMAINES_ERREUR), name="domaine"),
        sa.CheckConstraint(
            f"service IS NULL OR {check_in('service', SERVICES_ERREUR)}", name="service"
        ),
        # Au plus une erreur **ouverte** par empreinte : la cible de l'`INSERT … ON CONFLICT`
        # qui regroupe les occurrences (`services/journal_erreurs.py::enregistrer`).
        sa.Index(
            "uq_erreurs_ouverte",
            "empreinte",
            unique=True,
            postgresql_where=_ERREUR_OUVERTE,
            sqlite_where=_ERREUR_OUVERTE,
        ),
        sa.Index("ix_erreurs_derniere_occurrence", "derniere_occurrence"),
    )

    id: Mapped[int] = bigint_pk()

    #: Condensé de ce qui fait « la même erreur » : logger, gabarit du message, niveau, service,
    #: code et type d'exception — jamais les valeurs propres à une occurrence.
    empreinte: Mapped[str] = mapped_column(sa.Text, nullable=False)

    niveau: Mapped[str] = mapped_column(sa.Text, nullable=False)
    domaine: Mapped[str] = mapped_column(sa.Text, nullable=False)
    service: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    #: Code de l'erreur quand le log en porte un (`code` d'une `IntegrationError`, `AppError`).
    code: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    #: Logger émetteur (`app.services.notifications_slack`) et emplacement (`module:ligne`).
    logger: Mapped[str] = mapped_column(sa.Text, nullable=False)
    source: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    #: Message et contexte de la **dernière** occurrence, masqués comme les logs (NFR-08).
    message: Mapped[str] = mapped_column(sa.Text, nullable=False)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONBType, nullable=True)
    trace: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    occurrences: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="1")
    premiere_occurrence: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False
    )
    derniere_occurrence: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False
    )

    #: Marquage « traitée » par un administrateur ; nul tant que l'erreur est ouverte.
    traitee_le: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    #: `membre_id` ETIC Members de qui l'a marquée traitée.
    traitee_par: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<Erreur id={self.id!r} logger={self.logger!r} occurrences={self.occurrences!r}>"
