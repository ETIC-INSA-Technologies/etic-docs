"""Nature « Autre document » : le document hors catégorie qu'un client fait signer.

Revision ID: 0056
Revises: 0055
Create Date: 2026-11-27

Décision §15.59 (cahier MET-04) : une dix-septième nature, `AUTRE`, accueille à l'import les
documents qu'aucune autre ne décrit, sans template ni lien d'avenant.

- `ck_types_document_nature` est remplacé par la liste des dix-sept natures (instantané de
  `core/natures.CODES_NATURE`, contrôlé par `tests/test_natures.py`).
- Le type `AUTRE` n'est **pas** créé ici : le seed le crée au démarrage, ou adopte un type libre
  qui porterait déjà ce code.

`downgrade` : le type `AUTRE`, que l'ancienne liste ne connaît pas, perd sa nature ; il reste,
devenu type libre, avec ses documents.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0056"
down_revision: str | None = "0055"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Instantanés de `core/natures.CODES_NATURE` avant et après (`DATABASE.md` §8) : une migration
#: ne lit jamais `app.core.natures`, qui évolue.
_AVANT: tuple[str, ...] = (
    "PC",
    "NDA",
    "CE",
    "CC",
    "BC",
    "CEAV",
    "CCAV",
    "BCAV",
    "CERU",
    "BCRE",
    "BCRU",
    "PVFR",
    "PVF",
    "RM",
    "RMAV",
    "RMRU",
)
_AUTRE = "AUTRE"
CODES_NATURE: tuple[str, ...] = (*_AVANT, _AUTRE)

_TYPES = sa.table("types_document", sa.column("nature", sa.Text))


def _remplacer_check_nature(codes: tuple[str, ...]) -> None:
    """Remplace le `CHECK` de liste des natures par celui de `codes`."""
    with op.batch_alter_table("types_document") as lot:
        lot.drop_constraint(op.f("ck_types_document_nature"), type_="check")
        lot.create_check_constraint(
            op.f("ck_types_document_nature"),
            "nature IN (" + ", ".join(f"'{code}'" for code in codes) + ")",
        )


def upgrade() -> None:
    _remplacer_check_nature(CODES_NATURE)


def downgrade() -> None:
    op.execute(_TYPES.update().where(_TYPES.c.nature == _AUTRE).values(nature=None))
    _remplacer_check_nature(_AVANT)
