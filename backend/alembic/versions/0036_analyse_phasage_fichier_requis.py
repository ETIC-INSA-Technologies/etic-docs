"""`analyses_phasage.drive_file_id` obligatoire : toute analyse désigne son PDF.

Revision ID: 0036
Revises: 0035
Create Date: 2026-10-27

La colonne n'était nullable que pour les analyses antérieures à la sortie du phasage des
documents (§15.11), dont le document avait disparu. La remise à zéro du 2026-10-19 les a
effacées, et toute analyse créée depuis porte son fichier (`services/analyse_phasage.py`) :
aucune ligne nulle n'est attendue. S'il y en avait une, `SET NOT NULL` échouerait sans rien
modifier — à résoudre à la main avant de rejouer.

`downgrade` : la colonne redevient nullable.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("analyses_phasage") as lot:
        lot.alter_column("drive_file_id", nullable=False)


def downgrade() -> None:
    with op.batch_alter_table("analyses_phasage") as lot:
        lot.alter_column("drive_file_id", nullable=True)
