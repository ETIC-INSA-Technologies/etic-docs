"""Table `balises` — définition des balises d'un type de document (DATABASE.md §4.4)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import FORMAT_BALISE_TEXTE, FORMATS_BALISE
from app.models.base import Base, CreatedAtMixin, bigint_pk, check_in

if TYPE_CHECKING:
    from app.models.type_document import TypeDocument


class Balise(CreatedAtMixin, Base):
    """Balise d'un template (§8.3).

    Une balise s'écrit `{{cle}}` dans le template. Elle porte, depuis le Lot 2, les deux
    colonnes qu'exige la génération (GEN-02, ADM-03) : sa **source** — un chemin du contexte
    d'étude ou du contexte intervenant — et son **format** de rendu. La résolution
    source → valeur appartient à `services/resolution_balises.py`, seul module à connaître
    les chemins ; la base n'en garde que la chaîne, vérifiée à l'enregistrement.
    """

    __tablename__ = "balises"
    __table_args__ = (
        # Nommée explicitement : la convention automatique produirait
        # `uq_balises_type_document_id_cle`, alors que `DATABASE.md` §5 fait foi.
        sa.UniqueConstraint("type_document_id", "cle", name="uq_balises_type_cle"),
        sa.CheckConstraint(check_in("format", FORMATS_BALISE), name="format"),
        sa.CheckConstraint("source IS NULL OR source <> ''", name="source"),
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

    #: **Source** : chemin de la donnée dans le contexte d'étude ou le contexte intervenant
    #: (`dates.signature`, `phases[1].titre`, `intervenant.nom`). Nulle tant que la balise
    #: n'est pas configurée — c'est l'état des balises antérieures au Lot 2 ; la génération
    #: refuse alors le document en nommant la balise à configurer (GEN-04), plutôt que de
    #: laisser un `{{…}}` dans un document contractuel.
    source: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    #: **Format** de rendu (`texte`, `montant`, `date`, `liste`). Jamais nul : une balise
    #: configurée après coup hérite de `texte`, le format qui n'interprète rien.
    format: Mapped[str] = mapped_column(
        sa.Text, nullable=False, server_default=sa.text(f"'{FORMAT_BALISE_TEXTE}'")
    )

    #: Ordre d'affichage dans l'admin.
    ordre: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default=sa.text("0"))

    type_document: Mapped[TypeDocument] = relationship("TypeDocument", back_populates="balises")

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<Balise id={self.id!r} cle={self.cle!r}>"
