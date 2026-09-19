"""Table `balises` — définition des balises d'un type de document (DATABASE.md §4.4)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAtMixin, bigint_pk

if TYPE_CHECKING:
    from app.models.type_document import TypeDocument


class Balise(CreatedAtMixin, Base):
    """Balise d'un template (§8.3).

    Le Lot 1 stocke la **définition** dans un format stable ; la sémantique d'exécution
    (résolution balise → valeur à la génération) relève du Lot 2 (GEN-02, §5.5).
    TODO(Lot 2 — ADM-03, §8.3) : source et format de chaque balise.
    """

    __tablename__ = "balises"
    __table_args__ = (
        # Nommée explicitement : la convention automatique produirait
        # `uq_balises_type_document_id_cle`, alors que `DATABASE.md` §5 fait foi.
        sa.UniqueConstraint("type_document_id", "cle", name="uq_balises_type_cle"),
    )

    id: Mapped[int] = bigint_pk()

    type_document_id: Mapped[int] = mapped_column(
        sa.BigInteger().with_variant(sa.Integer, "sqlite"),
        sa.ForeignKey("types_document.id", ondelete="CASCADE"),
        nullable=False,
    )

    #: Nom de la balise tel qu'il figure dans le template.
    cle: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Aide à la saisie / documentation de la balise.
    description: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    #: Ordre d'affichage dans l'admin.
    ordre: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default=sa.text("0"))

    type_document: Mapped[TypeDocument] = relationship("TypeDocument", back_populates="balises")

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<Balise id={self.id!r} cle={self.cle!r}>"
