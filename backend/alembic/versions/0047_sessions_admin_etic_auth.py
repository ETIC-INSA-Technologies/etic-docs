"""Sessions de l'admin tenues par `etic_auth` : les sessions ouvertes sont fermées.

Revision ID: 0047
Revises: 0046
Create Date: 2026-11-04

La table `sessions_admin` garde son schéma : ses colonnes sont exactement celles de
`etic_auth.sqlalchemy.ColonnesSession`. Mais les jetons y sont désormais chiffrés sous le
contexte HKDF de la bibliothèque (`etic-auth/sessions/jetons/v1`), et le cookie change de nom
(`__Host-etic_session` en HTTPS) : une ligne ouverte avant ne serait plus jamais relue ni
déchiffrée. Elles sont supprimées, et chaque utilisateur se reconnecte une fois.

Migration de données seulement ; `downgrade` ne rend rien (une session supprimée ne se
reconstitue pas) et n'a rien à défaire du schéma.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0047"
down_revision: str | None = "0046"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger("alembic.runtime.migration")


def upgrade() -> None:
    supprimees = op.get_bind().execute(sa.text("DELETE FROM sessions_admin")).rowcount
    logger.warning(
        "sessions de l'admin fermées (passage à etic_auth) : %s, reconnexion demandée",
        supprimees,
    )


def downgrade() -> None:
    """Rien à rétablir : le schéma n'a pas changé, et une session fermée ne revient pas."""
