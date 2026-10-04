"""Paramètres : frais par défaut en pourcentage du prix total signé, et non plus en euros.

Revision ID: 0016
Revises: 0015
Create Date: 2026-10-04

Décision du 2026-10-04 (§15.8, amendée) : le **défaut** des frais de gestion et de
l'éco-participation se règle en **pourcentage du prix total signé** de l'étude (15 % et 3 %),
le JSON d'étude continuant de porter des **montants** en euros. Les clés
`pourcentage.frais_gestion_defaut` et `pourcentage.eco_participation_defaut` remplacent
`montant.frais_gestion_defaut` et `montant.eco_participation_defaut` ; elles sont posées par
le seed (*create-only*), joué après les migrations à chaque déploiement.

Les anciennes lignes sont **supprimées** : un montant en euros ne se convertit pas en
pourcentage sans le prix de l'étude, et laissé en base il apparaîtrait dans la page Paramètres
comme un réglage sans effet.

`downgrade` : ne restaure rien. Les montants supprimés ne sont pas reconstructibles, et une
base en `0015` sans eux est l'état d'une base neuve — la génération y refuse le montant
manquant au lieu d'en inventer un.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Clés retirées — **instantané** (`DATABASE.md` §8) : une migration ne lit jamais
#: `app.services.parametres`, qui évolue.
_CLES_RETIREES: tuple[str, ...] = (
    "montant.frais_gestion_defaut",
    "montant.eco_participation_defaut",
)


def upgrade() -> None:
    table = sa.table("parametres", sa.column("cle", sa.Text))
    op.execute(table.delete().where(table.c.cle.in_(_CLES_RETIREES)))


def downgrade() -> None:
    pass
