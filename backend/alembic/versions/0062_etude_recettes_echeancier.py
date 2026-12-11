"""Étude : les lignes de recette de l'échéancier, choisies à la génération.

Revision ID: 0062
Revises: 0061
Create Date: 2026-12-11

La fenêtre de génération d'un document dont le template porte un échéancier demande s'il
dessine les lignes « Recette » ; le dernier choix vaut pour l'étude et pré-remplit le suivant.

- `etudes.recettes_echeancier` : `BOOLEAN` nullable ; `NULL` tant que rien n'est choisi, ce qui
  vaut « avec les recettes ».

`downgrade` : la colonne est supprimée ; chaque étude revient à l'échéancier avec recettes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0062"
down_revision: str | None = "0061"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("etudes") as lot:
        lot.add_column(sa.Column("recettes_echeancier", sa.Boolean(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("etudes") as lot:
        lot.drop_column("recettes_echeancier")
