"""JSON d'étude v7 : le prix du JEH d'une phase devient facultatif (cahier GEN-16).

Revision ID: 0051
Revises: 0050
Create Date: 2026-11-07

La version 6 posait `phases[].prix_jeh = 0` par défaut : un prix inconnu — une ligne de
transaction sans prix, reprise à la resynchronisation — et un prix nul se confondaient, et la
génération lisait tout 0 comme une donnée manquante. En version 7, un prix vide n'est pas connu
et 0 veut dire 0 : une phase à 0 € s'imprime « OFFERT ».

Chaque payload en version 6 passe en version 7, colonne `schema_version` comprise
(`app/schemas/etude_json/__init__.py`, procédure de montée de version). Ses prix du JEH à 0,
ambigus, deviennent vides : la règle d'avant interdisait un prix nul, un 0 enregistré était un
prix inconnu. Une ligne de transaction qui porte vraiment 0 le redonne à la resynchronisation
suivante. Les champs calculés (`prix_phase`, `prix_total`) sont recalculés à la lecture.

`downgrade` : la conversion inverse — un prix vide redevient 0, la version 6 n'en connaissant
pas d'autre.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0051"
down_revision: str | None = "0050"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
_ETUDES_JSON = sa.table(
    "etudes_json",
    sa.column("id", sa.BigInteger),
    sa.column("payload", _JSON),
    sa.column("schema_version", sa.Integer),
)


def _phases(payload: dict[str, Any], prix: Callable[[Any], Any], version: int) -> dict[str, Any]:
    """`payload` en `version`, chaque prix du JEH écrit passé par `prix`. Un prix absent le
    reste : il prend le défaut de la version — 0 en v6, vide en v7."""
    converti = dict(payload)
    phases = converti.get("phases")
    if isinstance(phases, list):
        converti["phases"] = [
            {**phase, "prix_jeh": prix(phase["prix_jeh"])}
            if isinstance(phase, dict) and "prix_jeh" in phase
            else phase
            for phase in phases
        ]
    converti["schema_version"] = version
    return converti


def convertir_v6_v7(payload: dict[str, Any]) -> dict[str, Any]:
    """Payload v7 : chaque prix du JEH à 0 devient vide, rien d'autre.

    Pure — aucun accès base, aucun import de `app.*` — pour être testée seule.
    """
    return _phases(payload, lambda prix: None if prix == 0 else prix, 7)


def convertir_v7_v6(payload: dict[str, Any]) -> dict[str, Any]:
    return _phases(payload, lambda prix: 0.0 if prix is None else prix, 6)


def _etudes_json(depuis: int, vers: int, conversion: Callable[[Any], Any]) -> None:
    connexion = op.get_bind()
    lignes = connexion.execute(
        sa.select(_ETUDES_JSON.c.id, _ETUDES_JSON.c.payload).where(
            _ETUDES_JSON.c.schema_version == depuis
        )
    )
    for identifiant, payload in list(lignes):
        connexion.execute(
            sa.update(_ETUDES_JSON)
            .where(_ETUDES_JSON.c.id == identifiant)
            .values(payload=conversion(payload), schema_version=vers)
        )


def upgrade() -> None:
    _etudes_json(6, 7, convertir_v6_v7)


def downgrade() -> None:
    _etudes_json(7, 6, convertir_v7_v6)
