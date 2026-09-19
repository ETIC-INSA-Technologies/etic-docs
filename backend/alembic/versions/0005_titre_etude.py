"""etudes.titre : nom de la transaction HubSpot privé de son identifiant.

Revision ID: 0005
Revises: 0004
Create Date: 2026-09-16

Libellé d'affichage de la liste des études (`4123 - BC 3 - Refonte` → `Refonte`), dérivé par
`services/numero_etude.py` et écrit à chaque resynchronisation du JSON d'étude, qui le recopie
dans son bloc `etude`.

Aucune reprise possible ici : le nom de transaction n'était pas stocké. Les études existantes
restent sans titre jusqu'à leur prochaine resynchronisation (« Rafraîchir la synchro »).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("etudes", sa.Column("titre", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("etudes", "titre")
