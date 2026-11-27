"""Phase offerte à 0 JEH : une phase offerte est à 0 JEH, une phase à 0 est offerte (GEN-16).

Revision ID: 0058
Revises: 0057
Create Date: 2026-11-27

Règle resserrée sur des données déjà écrites (`DATABASE.md` §8) : chaque phase non optionnelle
de chaque `etudes_json.payload` qui est offerte, à 0 JEH ou à un prix du JEH nul devient offerte,
à 0 JEH et sans intervenant. Les champs calculés qu'elle change sont recalculés : `prix_phase`
de la phase (0), `totaux.nb_jeh_total`, et `totaux.nb_jeh_factures` pour une phase qui était
facturée. Le prix total et les JEH par intervenant n'en comptaient déjà aucune. Le JSON garde sa
version : le schéma v7 relit tel quel un payload d'avant, la règle s'appliquant à la lecture.

Les lignes de la transaction HubSpot ne sont pas touchées : à la resynchronisation, une ligne
remisée à 100 % ou à 0 JEH se lit comme une phase offerte à 0 JEH, et l'écriture suivante des
lignes la remet à 0 JEH.

`downgrade` : ne fait rien. Les JEH et les intervenants retirés ne se retrouvent pas.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0058"
down_revision: str | None = "0057"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
_ETUDES_JSON = sa.table(
    "etudes_json",
    sa.column("id", sa.BigInteger),
    sa.column("payload", _JSON),
)


def _gratuite(phase: dict[str, Any]) -> bool:
    if phase.get("optionnelle"):
        return False
    return bool(phase.get("offerte")) or phase.get("nb_jeh") == 0 or phase.get("prix_jeh") == 0


def normaliser(payload: dict[str, Any]) -> dict[str, Any] | None:
    """`payload` dont les phases gratuites sont offertes, à 0 JEH et sans intervenant, totaux
    retouchés — ou `None` s'il n'a rien à changer.

    Pure — aucun accès base, aucun import de `app.*` — pour être testée seule.
    """
    phases = payload.get("phases")
    if not isinstance(phases, list):
        return None
    retires_total = retires_factures = 0
    nouvelles: list[Any] = []
    for phase in phases:
        if not isinstance(phase, dict) or not _gratuite(phase):
            nouvelles.append(phase)
            continue
        jeh = phase.get("nb_jeh") if isinstance(phase.get("nb_jeh"), int) else 0
        retires_total += jeh
        if not phase.get("offerte"):
            retires_factures += jeh
        nouvelles.append(
            {**phase, "offerte": True, "nb_jeh": 0, "intervenants": [], "prix_phase": 0.0}
        )
    if nouvelles == phases:
        return None
    converti = {**payload, "phases": nouvelles}
    totaux = payload.get("totaux")
    if isinstance(totaux, dict):
        converti["totaux"] = {
            **totaux,
            "nb_jeh_total": max((totaux.get("nb_jeh_total") or 0) - retires_total, 0),
            "nb_jeh_factures": max((totaux.get("nb_jeh_factures") or 0) - retires_factures, 0),
        }
    return converti


def upgrade() -> None:
    connexion = op.get_bind()
    lignes = connexion.execute(sa.select(_ETUDES_JSON.c.id, _ETUDES_JSON.c.payload))
    for identifiant, payload in list(lignes):
        converti = normaliser(payload) if isinstance(payload, dict) else None
        if converti is None:
            continue
        connexion.execute(
            sa.update(_ETUDES_JSON).where(_ETUDES_JSON.c.id == identifiant).values(payload=converti)
        )


def downgrade() -> None:
    """Rien : les JEH et les intervenants retirés ne se retrouvent pas."""
