"""Table `types_document_balises` — quelles balises un type emploie (DATABASE.md §4.18)."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class TypeDocumentBalise(Base):
    """Lien « les documents de ce type remplissent cette balise » (§15.15).

    Les deux clés étrangères sont `CASCADE` : un type supprimé emporte ses liens, et une balise
    supprimée est retirée des types qui l'employaient — la suppression le dit avant d'agir
    (`services/balises.py::supprimer`).
    """

    __tablename__ = "types_document_balises"

    type_document_id: Mapped[int] = mapped_column(
        sa.BigInteger().with_variant(sa.Integer, "sqlite"),
        sa.ForeignKey("types_document.id", ondelete="CASCADE"),
        primary_key=True,
    )

    #: Indexé : « quels types emploient cette balise ? » se lit par la balise, à chaque liste du
    #: référentiel ; la clé primaire, qui commence par le type, ne le couvre pas.
    balise_id: Mapped[int] = mapped_column(
        sa.BigInteger().with_variant(sa.Integer, "sqlite"),
        sa.ForeignKey("balises.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<TypeDocumentBalise {self.type_document_id!r} → {self.balise_id!r}>"
