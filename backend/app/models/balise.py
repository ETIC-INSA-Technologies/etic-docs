"""Table `balises` — référentiel des balises de template (DATABASE.md §4.4)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import FORMAT_BALISE_TEXTE, FORMATS_BALISE
from app.models.base import Base, TimestampMixin, bigint_pk, check_in

if TYPE_CHECKING:
    from app.models.type_document import TypeDocument


class Balise(TimestampMixin, Base):
    """Balise de template, définie **une fois** et rattachée aux types qui l'emploient (§15.15).

    Une balise s'écrit `{{cle}}` dans un template ; sa clé est donc **unique** dans tout le
    référentiel : `{{date_signature}}` veut dire la même chose dans une convention et dans son
    avenant. Elle porte ce qu'exige la génération (GEN-02, ADM-03) : sa **source** — un chemin du
    catalogue ou une propriété du portail HubSpot — et son **format** de rendu. La résolution
    source → valeur appartient à `services/resolution_balises.py`, seul module à connaître les
    chemins ; la base n'en garde que la chaîne, vérifiée à l'enregistrement.
    """

    __tablename__ = "balises"
    __table_args__ = (
        sa.CheckConstraint(check_in("format", FORMATS_BALISE), name="format"),
        sa.CheckConstraint("source <> ''", name="source"),
        sa.CheckConstraint("titre <> ''", name="titre"),
    )

    id: Mapped[int] = bigint_pk()

    #: Nom de la balise tel qu'il figure dans le template, sans accolades.
    cle: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)

    #: Nom lisible de la balise (« Acompte — montant HT »), sous lequel l'admin la présente.
    titre: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Explication facultative : ce que la balise affiche, où l'employer.
    description: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    #: **Source** : chemin du catalogue (`dates.signature`, `phases[1].titre`) ou propriété du
    #: portail (`hubspot.entreprise.name`). Toujours renseignée : une balise se crée avec la
    #: donnée qu'elle affiche.
    source: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: **Format** de rendu (`texte`, `montant`, `date`, `liste`).
    format: Mapped[str] = mapped_column(
        sa.Text, nullable=False, server_default=sa.text(f"'{FORMAT_BALISE_TEXTE}'")
    )

    #: Types de documents qui emploient cette balise (`types_document_balises`).
    types_document: Mapped[list[TypeDocument]] = relationship(
        "TypeDocument",
        secondary="types_document_balises",
        back_populates="balises",
        order_by="TypeDocument.code",
        passive_deletes=True,
    )

    @property
    def types_document_ids(self) -> list[int]:
        """Identifiants des types qui emploient la balise (lus par `BaliseOut`)."""
        return [type_document.id for type_document in self.types_document]

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<Balise id={self.id!r} cle={self.cle!r}>"
