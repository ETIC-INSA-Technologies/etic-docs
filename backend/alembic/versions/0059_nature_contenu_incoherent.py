"""Nature `phasage_incoherent` renommée `contenu_incoherent`.

Revision ID: 0059
Revises: 0058
Create Date: 2026-11-27

Les contrôles qu'elle regroupe portent sur les phases de l'étude, que le JSON tienne d'un
phasage, d'une PC, d'une CE ou d'un BC : le nom ne présume plus de leur source. Le `CHECK`
`ck_incoherences_nature` est levé, les épisodes de `incoherences` (ouverts comme levés) sont
renommés, puis le `CHECK` est remis avec la nouvelle liste. Le journal d'audit n'est pas
réécrit : il garde la nature sous le nom qu'elle avait à la détection.

`downgrade` : le renommage inverse, au même ordre.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0059"
down_revision: str | None = "0058"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ANCIEN = "phasage_incoherent"
_NOUVEAU = "contenu_incoherent"
#: Instantané des natures (DATABASE.md §8) : une migration ne lit jamais `app.core.constants`.
_NATURES: tuple[str, ...] = (
    "identifiant_en_double",
    "numero_divergent",
    "type_contradictoire",
    "transaction_introuvable",
    "json_divergent",
    _ANCIEN,
    "livrables_a_rattacher",
    "montant_incoherent",
)


def _check(natures: tuple[str, ...]) -> str:
    return "nature IN (" + ", ".join(f"'{nature}'" for nature in natures) + ")"


def _renommer(avant: str, apres: str) -> None:
    natures = tuple(apres if nature == avant else nature for nature in _NATURES)
    with op.batch_alter_table("incoherences") as lot:
        lot.drop_constraint(op.f("ck_incoherences_nature"), type_="check")
    op.execute(f"UPDATE incoherences SET nature = '{apres}' WHERE nature = '{avant}'")
    with op.batch_alter_table("incoherences") as lot:
        lot.create_check_constraint(op.f("ck_incoherences_nature"), _check(natures))


def upgrade() -> None:
    _renommer(_ANCIEN, _NOUVEAU)


def downgrade() -> None:
    _renommer(_NOUVEAU, _ANCIEN)
