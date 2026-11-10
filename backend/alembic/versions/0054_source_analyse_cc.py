"""Source d'une analyse : la convention cadre (cahier §5.6, §15.55, PHA-08).

Revision ID: 0054
Revises: 0053
Create Date: 2026-11-04

Le `CHECK` de `analyses_phasage.source` admet `CC` : une étude CC s'analyse à partir de sa
convention cadre. Aucune donnée ne change — aucune analyse existante n'a cette source, une étude
CC n'en recevant aucune jusqu'ici. Le champ `source` du bloc `phasage` du JSON d'étude admet la
même valeur, une valeur de plus qu'aucun payload ne porte encore : sans nouvelle version ni
migration de données (`DATABASE.md` §8).

`downgrade` : les analyses de source `CC` sont supprimées — l'ancien `CHECK` les refuserait, et
aucune autre source ne dit ce qu'elles ont lu —, puis le `CHECK` est rétabli. Le fichier qu'une
analyse supprimée avait déposé reste sur le Drive. Un JSON d'étude dont le bloc `phasage` dit
`CC` n'est pas touché : le code d'avant ne le relit plus (retour arrière non supporté après un
ajout, `DATABASE.md` §8).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0054"
down_revision: str | None = "0053"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Recopiées de `core/constants.SOURCES_ANALYSE` : une migration n'importe pas `app.*`.
_SOURCES: tuple[str, ...] = ("phasage", "PC", "CE", "CC", "BC")
_SOURCES_AVANT: tuple[str, ...] = ("phasage", "PC", "CE", "BC")


def _check(sources: tuple[str, ...]) -> str:
    return "source IN (" + ", ".join(f"'{source}'" for source in sources) + ")"


def upgrade() -> None:
    with op.batch_alter_table("analyses_phasage") as lot:
        lot.drop_constraint(op.f("ck_analyses_phasage_source"), type_="check")
        lot.create_check_constraint(op.f("ck_analyses_phasage_source"), _check(_SOURCES))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM analyses_phasage WHERE source = 'CC'"))
    with op.batch_alter_table("analyses_phasage") as lot:
        lot.drop_constraint(op.f("ck_analyses_phasage_source"), type_="check")
        lot.create_check_constraint(op.f("ck_analyses_phasage_source"), _check(_SOURCES_AVANT))
