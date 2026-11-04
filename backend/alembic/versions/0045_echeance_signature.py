"""Échéance d'une demande de signature et son rappel (INT-12).

Revision ID: 0045
Revises: 0044
Create Date: 2026-11-04

Deux colonnes nullables sur `dossiers_signature` :

- `expire_le` — échéance de la demande, posée à l'envoi et à chaque relance ;
- `rappel_expiration_le` — instant du rappel posté dans le canal d'étude, remis à `NULL` par une
  relance.

Rien n'est déduit pour les dossiers déjà ouverts : leurs relances ne sont pas connues, et une
échéance fausse ferait partir un rappel à tort. Ils n'ont pas de rappel ; leur prochaine relance
pose l'échéance.

`downgrade` : supprime les deux colonnes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0045"
down_revision: str | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "dossiers_signature", sa.Column("expire_le", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "dossiers_signature",
        sa.Column("rappel_expiration_le", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("dossiers_signature", "rappel_expiration_le")
    op.drop_column("dossiers_signature", "expire_le")
