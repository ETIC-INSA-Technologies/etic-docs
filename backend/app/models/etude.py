"""Table `etudes` — unité de travail ETIC (DATABASE.md §4.1)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import TYPES_CONTRAT
from app.models.base import Base, TimestampMixin, bigint_pk, check_in

if TYPE_CHECKING:
    from app.models.document import Document
    from app.models.etude_json import EtudeJson


class Etude(TimestampMixin, Base):
    """Une étude ↔ une transaction HubSpot (relation 1 ↔ 1, MET-02)."""

    __tablename__ = "etudes"
    __table_args__ = (
        # Forme de l'identifiant selon le type de contrat (§5.1.1) : 4 chiffres pour une CE ou
        # une CC, numéro de CC suivi du numéro de BC pour un BC. L'opérateur `~` est propre à
        # PostgreSQL : la contrainte n'est pas émise sur SQLite (tests), où la forme reste
        # garantie par la fonction unique de dérivation (`services/numero_etude.py`).
        sa.CheckConstraint(
            "(type_contrat IN ('CE', 'CC') AND numero ~ '^[0-9]{4}$') "
            "OR (type_contrat = 'BC' AND numero ~ '^[0-9]{4}[1-9][0-9]*$')",
            name="numero_format",
        ).ddl_if(dialect="postgresql"),
        sa.CheckConstraint(check_in("type_contrat", TYPES_CONTRAT), name="type_contrat"),
        # Un BC a toujours sa convention cadre ; une CE ou une CC n'en a jamais.
        sa.CheckConstraint(
            "(type_contrat = 'BC') = (convention_cadre_id IS NOT NULL)",
            name="convention_cadre",
        ),
    )

    id: Mapped[int] = bigint_pk()

    #: Identifiant unique de l'étude, dérivé du `dealname` et du type de contrat (§5.1.1) :
    #: `3732` (CE), `4117` (CC), `41171` (BC 1 de la CC 4117). Stocké en `text` pour préserver
    #: les zéros de tête (« 0421 »). Jamais modifié automatiquement (MET-15) : seul un alignement
    #: explicite sur la transaction le redérive (`services/alignement_hubspot.py`).
    numero: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)

    #: `CE` | `CC` | `BC` — valeur de la propriété HubSpot `type_de_contrat` à la création, ou au
    #: dernier alignement sur HubSpot (`services/alignement_hubspot.py`).
    #: Permet de trier et d'exclure certains types dans les recherches.
    type_contrat: Mapped[str] = mapped_column(sa.Text, nullable=False, index=True)

    #: Nom de la transaction privé de son identifiant (`4123 - BC 3 - Refonte` → `Refonte`),
    #: repris de HubSpot à chaque resynchronisation. Libellé d'affichage seulement : `None` tant
    #: que l'étude n'a pas été resynchronisée, ou si le nom ne porte que l'identifiant.
    titre: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    #: Pour un BC : l'étude de sa convention cadre. `ON DELETE RESTRICT` : une CC qui encadre
    #: des BC ne disparaît pas sous eux.
    convention_cadre_id: Mapped[int | None] = mapped_column(
        sa.BigInteger().with_variant(sa.Integer, "sqlite"),
        sa.ForeignKey("etudes.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    #: Identifiant de la transaction HubSpot, tel que fourni par le service émetteur,
    #: sans interprétation de format (DATABASE.md §2).
    hubspot_deal_id: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)

    #: L'échéancier d'un document généré dessine-t-il les lignes « Recette » (GEN-13) ? Dernier
    #: choix de la fenêtre de génération (`generation/recettes.py`) ; `None` tant que rien
    #: n'est choisi, ce qui vaut « avec ».
    recettes_echeancier: Mapped[bool | None] = mapped_column(sa.Boolean, nullable=True)

    #: JSON d'étude (1 ↔ 1). `ON DELETE CASCADE` côté base ; `passive_deletes` évite que
    #: l'ORM double la suppression déjà assurée par PostgreSQL.
    #: Relation **non parcourue** par l'application, et c'est délibéré : le contexte d'étude
    #: (GEN-01) comme la carte lisent le JSON par requête (`etudes_json.chercher`), une étude
    #: n'en ayant qu'un. Elle est déclarée pour ce qu'elle **documente et fait faire à l'ORM** :
    #: la cascade de suppression que porte la base.
    json_etude: Mapped[EtudeJson | None] = relationship(
        "EtudeJson",
        back_populates="etude",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    #: Documents rattachés. `ON DELETE RESTRICT` : la suppression d'une étude encore
    #: référencée est refusée par la base (DATABASE.md §4.5).
    #: Relation **non parcourue** par l'application : les documents sont lus par requête
    #: filtrée — l'explorateur pagine (`services/documents.py::lister`) et la régénération ne
    #: cherche qu'un document précis, de même type et de même intervenant
    #: (`services/generation/preparation.py::_document_de_meme_type`). Charger tous les
    #: documents d'une étude pour en garder un se paierait à chaque génération. Déclarée pour
    #: le `RESTRICT` de la base.
    documents: Mapped[list[Document]] = relationship(
        "Document",
        back_populates="etude",
        passive_deletes="all",
    )

    convention_cadre: Mapped[Etude | None] = relationship(
        "Etude", remote_side="Etude.id", back_populates="bons_de_commande"
    )
    bons_de_commande: Mapped[list[Etude]] = relationship(
        "Etude", back_populates="convention_cadre", order_by="Etude.numero"
    )

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<Etude id={self.id!r} numero={self.numero!r} type={self.type_contrat!r}>"
