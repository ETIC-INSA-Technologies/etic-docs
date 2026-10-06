"""Balises centralisées, rattachées aux types qui les emploient ; types qui reçoivent des avenants.

Revision ID: 0024
Revises: 0023
Create Date: 2026-10-06

Décision du 2026-10-06 (cahier §15.15) :

- **`balises`** devient un référentiel **unique** : une balise se définit une fois — clé,
  source, format — et sa clé est unique (`uq_balises_cle`). Plus de `type_document_id` ni
  d'`ordre` ; `updated_at` s'ajoute (une balise se modifie) ; `source` devient `NOT NULL` — une
  balise se crée avec la donnée qu'elle affiche. La table est **recréée vide** : Lino a choisi de
  repartir de zéro (la production n'est pas encore en service), et aucune règle ne permettait de
  fusionner deux balises de même clé et de sources différentes.
- **`types_document_balises`** (`type_document_id`, `balise_id`) : quelles balises un type
  emploie. Clé primaire composite, deux FK `ON DELETE CASCADE`, index sur la balise.
- **`types_document.accepte_avenants`** : le type peut recevoir des avenants. Vrai pour les types
  qui en reçoivent déjà (`types_document_avenants`), faux pour les autres.

`downgrade` : supprime la colonne et la table de liens, recrée `balises` dans sa forme de `0014`,
**vide** — balises et rattachements sont perdus.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Instantané de `core/constants.FORMATS_BALISE` (une migration ne lit pas le paquet).
_CHECK_FORMAT: str = "format IN ('texte', 'montant', 'date', 'liste')"


def _id() -> sa.Column:
    return sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False)


def _horodatage(nom: str) -> sa.Column:
    return sa.Column(
        nom, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    op.drop_table("balises")
    op.create_table(
        "balises",
        _id(),
        sa.Column("cle", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("format", sa.Text(), server_default=sa.text("'texte'"), nullable=False),
        _horodatage("created_at"),
        _horodatage("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_balises")),
        sa.UniqueConstraint("cle", name=op.f("uq_balises_cle")),
        sa.CheckConstraint(_CHECK_FORMAT, name=op.f("ck_balises_format")),
        sa.CheckConstraint("source <> ''", name=op.f("ck_balises_source")),
    )

    op.create_table(
        "types_document_balises",
        sa.Column("type_document_id", sa.BigInteger(), nullable=False),
        sa.Column("balise_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["type_document_id"],
            ["types_document.id"],
            name=op.f("fk_types_document_balises_type_document_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["balise_id"],
            ["balises.id"],
            name=op.f("fk_types_document_balises_balise_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "type_document_id", "balise_id", name=op.f("pk_types_document_balises")
        ),
    )
    op.create_index(
        op.f("ix_types_document_balises_balise_id"), "types_document_balises", ["balise_id"]
    )

    with op.batch_alter_table("types_document") as lot:
        lot.add_column(
            sa.Column("accepte_avenants", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
    op.execute(
        "UPDATE types_document SET accepte_avenants = true "
        "WHERE id IN (SELECT type_parent_id FROM types_document_avenants)"
    )


def downgrade() -> None:
    with op.batch_alter_table("types_document") as lot:
        lot.drop_column("accepte_avenants")
    op.drop_index(op.f("ix_types_document_balises_balise_id"), table_name="types_document_balises")
    op.drop_table("types_document_balises")
    op.drop_table("balises")
    op.create_table(
        "balises",
        _id(),
        sa.Column("type_document_id", sa.BigInteger(), nullable=False),
        sa.Column("cle", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("ordre", sa.Integer(), server_default=sa.text("0"), nullable=False),
        _horodatage("created_at"),
        sa.Column("source", sa.Text(), nullable=True),
        sa.Column("format", sa.Text(), server_default=sa.text("'texte'"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_balises")),
        sa.ForeignKeyConstraint(
            ["type_document_id"],
            ["types_document.id"],
            name=op.f("fk_balises_type_document_id"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("type_document_id", "cle", name=op.f("uq_balises_type_cle")),
        sa.CheckConstraint(_CHECK_FORMAT, name=op.f("ck_balises_format")),
        sa.CheckConstraint("source IS NULL OR source <> ''", name=op.f("ck_balises_source")),
    )
