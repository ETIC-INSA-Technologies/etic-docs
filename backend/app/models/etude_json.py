"""Table `etudes_json` — JSON d'étude, source de vérité de suivi (DATABASE.md §4.2)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, JSONBType, TimestampMixin, bigint_pk

if TYPE_CHECKING:
    from app.models.etude import Etude


class EtudeJson(TimestampMixin, Base):
    """Document JSON complet d'une étude (§5.4 du cahier, DATA-01).

    Table séparée de `etudes` pour isoler un document volumineux et fréquemment réécrit.
    La base ne garantit que la forme minimale (objet JSON non nul) : la validation
    normative — schéma Pydantic versionné, rejet des écritures invalides, recalcul des
    champs calculés — est **applicative** (MET-06, MET-07).
    """

    __tablename__ = "etudes_json"
    __table_args__ = (
        # `jsonb_typeof` est propre à PostgreSQL : la contrainte n'est pas émise sur
        # SQLite (tests), où le type `JSON` générique accepte n'importe quelle valeur.
        sa.CheckConstraint("jsonb_typeof(payload) = 'object'", name="payload_objet").ddl_if(
            dialect="postgresql"
        ),
    )

    id: Mapped[int] = bigint_pk()

    etude_id: Mapped[int] = mapped_column(
        sa.BigInteger().with_variant(sa.Integer, "sqlite"),
        sa.ForeignKey("etudes.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )

    #: JSON d'étude complet, conforme au schéma Pydantic versionné.
    payload: Mapped[dict[str, Any]] = mapped_column(JSONBType, nullable=False)

    #: Dénormalisé depuis `payload.schema_version`, maintenu par l'application : la relecture
    #: valide chaque payload avec le schéma de **sa** version (MET-07). Sans index : aucune
    #: requête ne filtre dessus, et il coûterait à chaque réécriture de la table (`0007`).
    schema_version: Mapped[int] = mapped_column(sa.Integer, nullable=False)

    #: Horodatage de la dernière synchronisation HubSpot (MET-08), recopié de
    #: `payload.sync.synchronise_le` — **pas** de la dernière écriture : une édition le conserve,
    #: sans quoi elle rajeunirait des données HubSpot qu'elle n'a pas relues. Nul tant qu'aucune
    #: synchronisation n'a eu lieu (bloc `sync` absent).
    sync_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)

    etude: Mapped[Etude] = relationship("Etude", back_populates="json_etude")

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<EtudeJson id={self.id!r} etude_id={self.etude_id!r}>"
