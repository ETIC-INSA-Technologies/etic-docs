"""Types de documents : l'archivage remplace la désactivation.

Revision ID: 0022
Revises: 0021
Create Date: 2026-10-05

Décision du 2026-10-05 (cahier §15.13) : un type de document s'**archive** au lieu de se
désactiver, et se supprime tant qu'aucun document ne l'utilise. `types_document.actif` devient
`types_document.archive`, de sens inverse : un type inactif est un type archivé. Aucune donnée
perdue, dans un sens comme dans l'autre.

La migration ne touche que cette colonne : elle ne dépend d'aucune autre révision que de la
présence de `actif`, posée par `0001`.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "types_document",
        sa.Column("archive", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.execute("UPDATE types_document SET archive = NOT actif")
    op.drop_column("types_document", "actif")


def downgrade() -> None:
    op.add_column(
        "types_document",
        sa.Column("actif", sa.Boolean(), server_default=sa.true(), nullable=False),
    )
    op.execute("UPDATE types_document SET actif = NOT archive")
    op.drop_column("types_document", "archive")
