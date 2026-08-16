"""Table `etudes` — unité de travail ETIC (DATABASE.md §4.1)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, bigint_pk

if TYPE_CHECKING:
    from app.models.document import Document
    from app.models.etude_json import EtudeJson


class Etude(TimestampMixin, Base):
    """Une étude ↔ une transaction HubSpot (relation 1 ↔ 1, MET-02)."""

    __tablename__ = "etudes"
    __table_args__ = (
        # Format « 4 chiffres » du numéro d'étude (MET-01, MET-13). L'opérateur `~` est
        # propre à PostgreSQL : la contrainte n'est pas émise sur SQLite (tests), où le
        # format reste garanti par la fonction unique de dérivation et la validation
        # Pydantic (MET-13/MET-14).
        sa.CheckConstraint(r"numero ~ '^[0-9]{4}$'", name="numero_format").ddl_if(
            dialect="postgresql"
        ),
    )

    id: Mapped[int] = bigint_pk()

    #: Numéro à 4 chiffres, dérivé des 4 premiers caractères du `dealname` (MET-13).
    #: Stocké en `text` pour préserver les zéros de tête (« 0421 »).
    numero: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)

    #: Identifiant de la transaction HubSpot, tel que fourni par le service émetteur,
    #: sans interprétation de format (DATABASE.md §2).
    hubspot_deal_id: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)

    #: JSON d'étude (1 ↔ 1). `ON DELETE CASCADE` côté base ; `passive_deletes` évite que
    #: l'ORM double la suppression déjà assurée par PostgreSQL.
    json_etude: Mapped[EtudeJson | None] = relationship(
        "EtudeJson",
        back_populates="etude",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    #: Documents rattachés. `ON DELETE RESTRICT` : la suppression d'une étude encore
    #: référencée est refusée par la base (DATABASE.md §4.5).
    documents: Mapped[list[Document]] = relationship(
        "Document",
        back_populates="etude",
        passive_deletes="all",
    )

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<Etude id={self.id!r} numero={self.numero!r}>"
