"""`analyses_phasage` : début et fin de la dernière analyse, pour en afficher la durée (NFR-10).

Revision ID: 0037
Revises: 0036
Create Date: 2026-10-27

`analyse_lancee_le` est l'instant où le dépôt ou « compléter » a commencé ;
`analyse_terminee_le`, celui où la tâche de fond a posé l'état qui suit `en_cours`. Leur écart
est la durée que l'admin et la carte affichent (`services/analyse_phasage.py`). Les lignes
existantes restent nulles : aucune durée n'est inventée pour une analyse passée.

`downgrade` : les deux colonnes sont retirées.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0037"
down_revision: str | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("analyses_phasage") as lot:
        lot.add_column(sa.Column("analyse_lancee_le", sa.DateTime(timezone=True), nullable=True))
        lot.add_column(sa.Column("analyse_terminee_le", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("analyses_phasage") as lot:
        lot.drop_column("analyse_terminee_le")
        lot.drop_column("analyse_lancee_le")
