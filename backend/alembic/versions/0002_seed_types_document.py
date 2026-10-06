"""Ancien seed du référentiel des types de documents — sans effet.

Revision ID: 0002
Revises: 0001
Create Date: 2026-08-15

Cette migration semait les six types du Lot 1 (CE, CC, BC, FA, FI, FS). Depuis la décision du
2026-10-05 (cahier §15.13), aucun type n'est créé d'office : le référentiel est entièrement
administré (ADM-03). La révision reste pour la chaîne d'Alembic ; une base où elle a déjà été
jouée garde ses types, une base neuve n'en reçoit aucun.
"""

from __future__ import annotations

from collections.abc import Sequence

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
