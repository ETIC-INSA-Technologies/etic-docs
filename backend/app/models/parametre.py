"""Table `parametres` — paramètres applicatifs persistés (DATABASE.md §4.8)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, JSONBType


class Parametre(Base):
    """Paramètre applicatif (ADM-04).

    Seule table à **clé naturelle** : la clé du paramètre est son identifiant
    (`DATABASE.md` §2), il n'y a donc ni `id` technique ni `created_at`.
    """

    __tablename__ = "parametres"

    cle: Mapped[str] = mapped_column(sa.Text, primary_key=True)

    #: Valeur typée (scalaire ou objet).
    valeur: Mapped[Any] = mapped_column(JSONBType, nullable=False)

    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
        onupdate=sa.func.now(),
    )

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<Parametre cle={self.cle!r}>"
