"""Paramètres : deux durées de recette, livrable intermédiaire et livrable final.

Revision ID: 0031
Revises: 0030
Create Date: 2026-10-20

Décision de Lino du 2026-10-20 (GEN-13, ADM-04) : la recette d'un livrable **intermédiaire**
dure 1 semaine par défaut, celle d'un livrable **final** — rattaché à la dernière phase non
optionnelle de l'étude — 2 semaines. Les clés `duree_recette_intermediaire_semaines` et
`duree_recette_finale_semaines` remplacent la durée unique `duree_recette_semaines`.

La ligne existante est **renommée** en durée finale, valeur comprise : la durée unique valait
pour toutes les recettes, et son défaut (2) est celui de la recette finale ; un réglage d'un
administrateur n'est pas perdu. La durée intermédiaire est posée par le seed (*create-only*),
joué après les migrations à chaque déploiement. Si la clé finale existe déjà, l'ancienne est
seulement supprimée : laissée en base, elle apparaîtrait dans la page Paramètres comme un
réglage sans effet.

`downgrade` : la durée finale reprend l'ancien nom, la durée intermédiaire est supprimée — la
durée unique ne distinguait pas les deux.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Clés — **instantané** (`DATABASE.md` §8) : une migration ne lit jamais
#: `app.services.parametres`, qui évolue.
_CLE_UNIQUE = "duree_recette_semaines"
_CLE_FINALE = "duree_recette_finale_semaines"
_CLE_INTERMEDIAIRE = "duree_recette_intermediaire_semaines"

_TABLE = sa.table("parametres", sa.column("cle", sa.Text))


def _existe(cle: str) -> bool:
    connexion = op.get_bind()
    return connexion.execute(sa.select(_TABLE.c.cle).where(_TABLE.c.cle == cle)).first() is not None


def _renommer(ancienne: str, nouvelle: str) -> None:
    if _existe(nouvelle):
        op.execute(_TABLE.delete().where(_TABLE.c.cle == ancienne))
    else:
        op.execute(_TABLE.update().where(_TABLE.c.cle == ancienne).values(cle=nouvelle))


def upgrade() -> None:
    _renommer(_CLE_UNIQUE, _CLE_FINALE)


def downgrade() -> None:
    op.execute(_TABLE.delete().where(_TABLE.c.cle == _CLE_INTERMEDIAIRE))
    _renommer(_CLE_FINALE, _CLE_UNIQUE)
