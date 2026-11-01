"""JSON d'étude v5 : le bloc `frais_saisis` disparaît (cahier §15.39).

Revision ID: 0041
Revises: 0040
Create Date: 2026-11-01

HubSpot devient le seul stockage des montants de l'étude : les frais fixés depuis la carte sont
écrits dans la transaction, et le JSON d'étude n'en garde plus de copie. Chaque payload en
version 4 perd sa clé `frais_saisis` et passe en version 5, colonne `schema_version` comprise ;
rien d'autre ne change (`app/schemas/etude_json/__init__.py`, procédure de montée de version).

Les frais qu'une étude avait fixés depuis la carte ne sont pas écrits dans HubSpot par cette
migration — elle n'a pas accès au CRM. Ils sont **journalisés**, étude par étude, au niveau
`WARNING` : la resynchronisation suivante reprend les frais de la transaction, et un frais qui
n'y figurait pas est à refixer depuis la carte, qui l'écrit désormais dans HubSpot. La saisie
d'origine reste dans le journal d'audit (`frais.fixation`).

`downgrade` : chaque payload repasse en version 4, sans `frais_saisis` (son défaut, vide) — les
frais fixés avant la montée de version ne reviennent pas, ils vivent dans HubSpot.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger("alembic.runtime.migration")

_ETUDES_JSON = sa.table(
    "etudes_json",
    sa.column("id", sa.BigInteger),
    sa.column("payload", sa.JSON().with_variant(postgresql.JSONB(), "postgresql")),
    sa.column("schema_version", sa.Integer),
)


def convertir_v4_v5(payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Payload v5 et frais qui étaient fixés depuis la carte (vide s'il n'y en avait pas).

    Pure — aucun accès base, aucun import de `app.*` — pour être testée seule.
    """
    converti = {cle: valeur for cle, valeur in payload.items() if cle != "frais_saisis"}
    converti["schema_version"] = 5
    saisis = payload.get("frais_saisis") or {}
    fixes = {cle: valeur for cle, valeur in saisis.items() if valeur is not None}
    return converti, fixes


def convertir_v5_v4(payload: dict[str, Any]) -> dict[str, Any]:
    return {**payload, "schema_version": 4}


def _lignes(version: int) -> list[Any]:
    requete = sa.select(_ETUDES_JSON.c.id, _ETUDES_JSON.c.payload).where(
        _ETUDES_JSON.c.schema_version == version
    )
    return list(op.get_bind().execute(requete))


def _ecrire(identifiant: int, payload: dict[str, Any], version: int) -> None:
    op.get_bind().execute(
        sa.update(_ETUDES_JSON)
        .where(_ETUDES_JSON.c.id == identifiant)
        .values(payload=payload, schema_version=version)
    )


def upgrade() -> None:
    for identifiant, payload in _lignes(4):
        converti, fixes = convertir_v4_v5(payload)
        if fixes:
            logger.warning(
                "étude %s : frais fixés depuis la carte, à refixer s'ils ne sont pas dans "
                "HubSpot : %s",
                (payload.get("etude") or {}).get("numero"),
                fixes,
            )
        _ecrire(identifiant, converti, 5)


def downgrade() -> None:
    for identifiant, payload in _lignes(5):
        _ecrire(identifiant, convertir_v5_v4(payload), 4)
