"""Table `types_document_avenants` — quel type d'avenant complète quel type (DATABASE.md §4.17)."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class TypeDocumentAvenant(Base):
    """Lien « un document de type `type_avenant_id` complète un document de type
    `type_parent_id` » (§5.3, décision §15.14) : AV → CE, CC, BC ; ARM → RM.

    C'est le lien, et non la famille, qui fait d'un type un **type d'avenant** : AV reste
    `contractuel` et ARM `intervenant`. Configurable par l'admin (`services/avenants.py`) ; les
    deux clés étrangères sont `CASCADE` — un type supprimé emporte ses liens, qui ne disent rien
    sans lui.

    Les règles qui portent sur plusieurs lignes — un type n'est pas à la fois avenant et parent,
    un lien ne se retire pas tant qu'un document l'emploie — sont applicatives
    (`services/avenants.py::configurer_avenants`) : un `CHECK` ne franchit pas la ligne.
    """

    __tablename__ = "types_document_avenants"
    __table_args__ = (
        # Un type ne se complète pas lui-même : un avenant se rattache au document d'origine.
        sa.CheckConstraint("type_avenant_id <> type_parent_id", name="distincts"),
    )

    type_avenant_id: Mapped[int] = mapped_column(
        sa.BigInteger().with_variant(sa.Integer, "sqlite"),
        sa.ForeignKey("types_document.id", ondelete="CASCADE"),
        primary_key=True,
    )

    #: Indexé : « quels avenants ce type peut-il recevoir ? » se lit par le parent, à chaque
    #: document servi ; la clé primaire, qui commence par l'avenant, ne le couvre pas.
    type_parent_id: Mapped[int] = mapped_column(
        sa.BigInteger().with_variant(sa.Integer, "sqlite"),
        sa.ForeignKey("types_document.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<TypeDocumentAvenant {self.type_avenant_id!r} → {self.type_parent_id!r}>"
