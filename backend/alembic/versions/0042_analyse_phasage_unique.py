"""Une seule analyse de phasage par étude, quel que soit son état (cahier §15.40).

Revision ID: 0042
Revises: 0041
Create Date: 2026-11-02

Les analyses closes ne sont plus conservées : un nouveau dépôt remplace l'analyse précédente
(`services/analyse_phasage.py`). Cette migration supprime l'historique déjà en base — chaque
étude ne garde que sa **dernière** analyse, celle que l'écran affichait — puis remplace l'index
unique partiel « une analyse ouverte par étude » (`uq_analyses_phasage_ouverte`) et l'index
simple sur `etude_id` par une contrainte d'unicité sur `etude_id`.

Les PDF des analyses supprimées restent sur le Drive : la migration n'y a pas accès. Leurs
identifiants sont **journalisés**, étude par étude, au niveau `WARNING`, pour les mettre à la
corbeille à la main ; le dépôt suivant ne met à la corbeille que le PDF de l'analyse qu'il
remplace.

`downgrade` : rétablit les deux index ; les analyses supprimées ne reviennent pas.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0042"
down_revision: str | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger("alembic.runtime.migration")

_ANALYSES = sa.table(
    "analyses_phasage",
    sa.column("id", sa.BigInteger),
    sa.column("etude_id", sa.BigInteger),
    sa.column("drive_file_id", sa.Text),
)


def upgrade() -> None:
    connexion = op.get_bind()
    derniere = (
        sa.select(sa.func.max(_ANALYSES.c.id)).group_by(_ANALYSES.c.etude_id).scalar_subquery()
    )
    anciennes = connexion.execute(
        sa.select(_ANALYSES.c.id, _ANALYSES.c.etude_id, _ANALYSES.c.drive_file_id)
        .where(_ANALYSES.c.id.not_in(derniere))
        .order_by(_ANALYSES.c.etude_id, _ANALYSES.c.id)
    ).all()
    for ancienne in anciennes:
        logger.warning(
            "analyse de phasage supprimée : son PDF reste sur le Drive (étude %s, fichier %s)",
            ancienne.etude_id,
            ancienne.drive_file_id,
        )
    if anciennes:
        connexion.execute(sa.delete(_ANALYSES).where(_ANALYSES.c.id.in_([a.id for a in anciennes])))

    with op.batch_alter_table("analyses_phasage") as lot:
        lot.drop_index("uq_analyses_phasage_ouverte")
        lot.drop_index(op.f("ix_analyses_phasage_etude_id"))
        lot.create_unique_constraint(op.f("uq_analyses_phasage_etude_id"), ["etude_id"])


def downgrade() -> None:
    with op.batch_alter_table("analyses_phasage") as lot:
        lot.drop_constraint(op.f("uq_analyses_phasage_etude_id"), type_="unique")
        lot.create_index(op.f("ix_analyses_phasage_etude_id"), ["etude_id"])
        lot.create_index(
            "uq_analyses_phasage_ouverte",
            ["etude_id"],
            unique=True,
            postgresql_where=sa.text("etat IN ('en_cours', 'incomplete', 'en_attente', 'prete')"),
        )
