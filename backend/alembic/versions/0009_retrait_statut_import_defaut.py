"""Retrait du paramètre `documents.statut_import_defaut` (ADM-02, décision §15.3).

Revision ID: 0009
Revises: 0008
Create Date: 2026-09-23

Le statut d'un document importé est désormais **choisi obligatoirement** par l'utilisateur,
sans présélection : plus aucun code ne lit ce paramètre. Laissé en base, il resterait affiché
et modifiable sur la page Paramètres (ADM-04), en promettant un effet qu'il n'a plus.

Migration de **données** seule : le schéma ne change pas — `parametres` est à clé naturelle et
valeur JSON libre, ajouter ou retirer une clé n'y demande ni colonne ni contrainte.

Le `downgrade` repose la valeur d'origine (`brouillon`), *create-only* comme le seed : une
valeur réglée entre-temps par un administrateur n'est pas réécrite.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CLE: str = "documents.statut_import_defaut"
_VALEUR_0008: str = "brouillon"

#: Table décrite ici et non importée des modèles : une migration est un instantané du schéma,
#: elle ne suit pas les modèles qui, eux, continuent d'évoluer.
_PARAMETRES = sa.table(
    "parametres",
    sa.column("cle", sa.Text),
    sa.column("valeur", sa.JSON),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)


def upgrade() -> None:
    op.execute(_PARAMETRES.delete().where(_PARAMETRES.c.cle == _CLE))


def downgrade() -> None:
    connexion = op.get_bind()
    existe = connexion.execute(
        sa.select(_PARAMETRES.c.cle).where(_PARAMETRES.c.cle == _CLE)
    ).first()
    if existe is None:
        connexion.execute(
            _PARAMETRES.insert().values(cle=_CLE, valeur=_VALEUR_0008, updated_at=datetime.now(UTC))
        )
