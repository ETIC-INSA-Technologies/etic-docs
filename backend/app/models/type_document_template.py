"""Table `types_document_templates` — template d'un type selon le contrat (DATABASE.md §4.19)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import TYPES_CONTRAT
from app.models.base import Base, TimestampMixin, check_in

if TYPE_CHECKING:
    from app.models.type_document import TypeDocument


class TypeDocumentTemplate(TimestampMixin, Base):
    """Template propre à un **type de contrat d'étude** (CE, CC ou BC), en plus du template du
    type (MET-04 amendée, « Template selon le contrat » ; ADM-03).

    À la génération, celui du type de contrat de l'étude est retenu s'il existe, sinon le
    template du type (`services/types_document.py::template_pour`). Le type de contrat reste
    distinct des types de document : il ne fait que choisir le template. Une ligne par type et
    par type de contrat ; pas de ligne, pas de template propre. `CASCADE` : un type supprimé
    emporte ses templates — les fichiers restent sur le Drive.
    """

    __tablename__ = "types_document_templates"
    __table_args__ = (
        sa.CheckConstraint(check_in("type_contrat", TYPES_CONTRAT), name="type_contrat"),
        sa.CheckConstraint("template_drive_file_id <> ''", name="template_drive_file_id"),
    )

    type_document_id: Mapped[int] = mapped_column(
        sa.BigInteger().with_variant(sa.Integer, "sqlite"),
        sa.ForeignKey("types_document.id", ondelete="CASCADE"),
        primary_key=True,
    )
    type_contrat: Mapped[str] = mapped_column(sa.Text, primary_key=True)
    #: Fichier template dans `ETIC Docs/Templates`, vérifié comme celui du type (ADM-03).
    template_drive_file_id: Mapped[str] = mapped_column(sa.Text, nullable=False)

    type_document: Mapped[TypeDocument] = relationship(
        "TypeDocument", back_populates="templates_par_contrat"
    )

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<TypeDocumentTemplate {self.type_document_id!r} {self.type_contrat!r}>"
