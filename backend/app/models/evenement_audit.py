"""Table `evenements_audit` — journal d'audit append-only (DATABASE.md §4.7)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import ACTEUR_TYPES
from app.models.base import Base, JSONBType, bigint_pk, check_in


class EvenementAudit(Base):
    """Journal des actions sensibles (NFR-04).

    **Append-only** : jamais d'`UPDATE` ni de `DELETE`. L'immuabilité est garantie au
    niveau des droits PostgreSQL (`eticdocs_app` n'a que `INSERT`/`SELECT`,
    `DATABASE.md` §9), en complément de l'absence d'endpoint de modification.

    Pas de clé étrangère vers les tables métier : les entrées d'audit **survivent** à la
    suppression de leur cible.
    """

    __tablename__ = "evenements_audit"
    __table_args__ = (
        sa.CheckConstraint(check_in("acteur_type", ACTEUR_TYPES), name="acteur_type"),
        # Nommé explicitement : la convention produirait
        # `ix_evenements_audit_cible_type_cible_id`, alors que `DATABASE.md` §5 fait foi.
        sa.Index("ix_evenements_audit_cible", "cible_type", "cible_id"),
        # Pas d'index `(action, horodatage)` pour le filtre par action du journal : différé
        # tant que les volumes de production ne le justifient pas (à décider sur un `EXPLAIN`
        # de ce filtre, pas par anticipation).
    )

    id: Mapped[int] = bigint_pk()

    horodatage: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
        index=True,
    )

    #: `membre` | `systeme`.
    acteur_type: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: `membre_id` de l'acteur ; `NULL` pour une action système.
    acteur_id: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    #: Vocabulaire applicatif stable : `document.import`, `document.statut`,
    #: `json.edition`, `json.resynchronisation`, `type.modification`, `compte.liage`, …
    action: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Type d'entité visée (`etude`, `document`, `type_document`, `liaison_compte`, …).
    cible_type: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Identifiant de la cible, stocké en `text` (pas de FK, cf. docstring).
    cible_id: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Contexte complémentaire (avant/après, paramètres).
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONBType, nullable=True)

    #: Identifiant de corrélation de la requête (NFR-08).
    correlation_id: Mapped[str | None] = mapped_column(sa.Text, nullable=True, index=True)

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<EvenementAudit id={self.id!r} action={self.action!r}>"
