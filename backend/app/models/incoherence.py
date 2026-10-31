"""Table `incoherences` — écarts entre une étude et sa transaction HubSpot (DATABASE.md §4.9)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import NATURES_INCOHERENCE
from app.models.base import Base, JSONBType, bigint_pk, check_in


class Incoherence(Base):
    """Incohérence constatée entre ETIC Docs et HubSpot (cahier §5.1.1).

    Une ligne par **épisode** : elle naît à la détection et reçoit `levee_at` quand la cause
    disparaît. Une ligne levée n'est jamais rouverte — une nouvelle détection crée un nouvel
    épisode, pour que l'historique dise *quand* chaque écart a existé.

    La correction se fait dans HubSpot, et la ligne se lève d'elle-même à la vérification
    suivante — ou quand l'étude est alignée sur sa transaction ou rattachée à une autre
    (`services/alignement_hubspot.py`).
    """

    __tablename__ = "incoherences"
    __table_args__ = (
        sa.CheckConstraint(check_in("nature", NATURES_INCOHERENCE), name="nature"),
        # Au plus un épisode **ouvert** par nature et par transaction. Index partiel, porté par
        # les deux dialectes : c'est la base qui tranche entre deux détections concurrentes.
        sa.Index(
            "uq_incoherences_ouverte",
            "nature",
            "hubspot_deal_id",
            unique=True,
            postgresql_where=sa.text("levee_at IS NULL"),
            sqlite_where=sa.text("levee_at IS NULL"),
        ),
        sa.Index("ix_incoherences_levee_at", "levee_at"),
    )

    id: Mapped[int] = bigint_pk()

    #: `identifiant_en_double` | `numero_divergent` | `type_contradictoire` |
    #: `transaction_introuvable` | `json_divergent` | `phasage_incoherent` |
    #: `livrables_a_rattacher` | `montant_incoherent`.
    nature: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Transaction HubSpot concernée — celle dont le nom ou le type pose problème.
    hubspot_deal_id: Mapped[str] = mapped_column(sa.Text, nullable=False, index=True)

    #: Étude concernée : l'étude de la transaction, ou, pour un identifiant en double, l'étude
    #: qui détient déjà l'identifiant.
    etude_id: Mapped[int | None] = mapped_column(
        sa.BigInteger().with_variant(sa.Integer, "sqlite"),
        sa.ForeignKey("etudes.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )

    #: Ce qui a été constaté (identifiants, types, nom de transaction cité). Pas d'e-mail, pas
    #: de donnée de contact (NFR-05).
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONBType, nullable=True)

    detectee_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    #: Dernière vérification ayant confirmé l'écart.
    verifiee_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    #: Date à laquelle la cause a disparu ; `NULL` tant que l'incohérence est ouverte.
    levee_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<Incoherence id={self.id!r} nature={self.nature!r} deal={self.hubspot_deal_id!r}>"
