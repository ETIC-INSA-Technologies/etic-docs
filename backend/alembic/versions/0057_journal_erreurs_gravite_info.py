"""Journal des erreurs : gravité « info », un fait à relire qui n'est pas un incident.

Revision ID: 0057
Revises: 0056
Create Date: 2026-11-27

Cahier ADM-07 : un choix confirmé par l'utilisateur (taux de rétribution inhabituels) entre au
journal en gravité `info`, sous l'avertissement.

- `ck_erreurs_niveau` est remplacé par la liste des quatre niveaux (instantané de
  `core/constants.NIVEAUX_ERREUR`).

`downgrade` : les lignes `info`, que l'ancienne liste ne connaît pas, sont supprimées — le journal
est purgeable, et les logs du conteneur les gardent.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0057"
down_revision: str | None = "0056"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Instantanés de `core/constants.NIVEAUX_ERREUR` avant et après (`DATABASE.md` §8) : une
#: migration ne lit jamais `app.*`.
_AVANT: tuple[str, ...] = ("warning", "error", "critical")
_INFO = "info"
NIVEAUX: tuple[str, ...] = (_INFO, *_AVANT)

_ERREURS = sa.table("erreurs", sa.column("niveau", sa.Text))


def _remplacer_check_niveau(niveaux: tuple[str, ...]) -> None:
    """Remplace le `CHECK` de liste des niveaux par celui de `niveaux`."""
    with op.batch_alter_table("erreurs") as lot:
        lot.drop_constraint(op.f("ck_erreurs_niveau"), type_="check")
        lot.create_check_constraint(
            op.f("ck_erreurs_niveau"),
            "niveau IN (" + ", ".join(f"'{niveau}'" for niveau in niveaux) + ")",
        )


def upgrade() -> None:
    _remplacer_check_niveau(NIVEAUX)


def downgrade() -> None:
    op.execute(_ERREURS.delete().where(_ERREURS.c.niveau == _INFO))
    _remplacer_check_niveau(_AVANT)
