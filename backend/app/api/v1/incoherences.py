"""Incohérences entre les études et leurs transactions HubSpot — cahier §5.1.1.

Écran d'administration en **lecture seule** : une incohérence se corrige dans HubSpot, et se
lève d'elle-même à la vérification suivante (synchronisation, ouverture de la carte). Aucune
route d'écriture n'existe ici — l'alignement ou le rattachement d'une étude se font depuis la carte.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from app.auth.deps import Gestion
from app.core.db import SessionDb
from app.schemas.common import Paginated, SensTri
from app.schemas.incoherence import IncoherenceOut, TriIncoherences
from app.services import incoherences

router = APIRouter(prefix="/incoherences", tags=["incoherences"])


@router.get("", summary="Incohérences entre études et transactions HubSpot (§5.1.1)")
def lister_incoherences(
    db: SessionDb,
    principal: Gestion,
    ouvertes_seulement: Annotated[
        bool, Query(description="N'inclure que les incohérences non levées.")
    ] = True,
    etude_id: Annotated[int | None, Query(alias="etude", ge=1)] = None,
    hubspot_deal_id: Annotated[str | None, Query(max_length=128)] = None,
    tri: Annotated[TriIncoherences, Query(description="Colonne de tri.")] = "detectee_at",
    sens: Annotated[SensTri, Query(description="Sens du tri.")] = "desc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Paginated[IncoherenceOut]:
    """Les plus récentes d'abord par défaut. Chaque message dit quoi corriger dans HubSpot."""
    lignes, total = incoherences.lister(
        db,
        ouvertes_seulement=ouvertes_seulement,
        etude_id=etude_id,
        hubspot_deal_id=hubspot_deal_id,
        tri=tri,
        sens=sens,
        limit=limit,
        offset=offset,
    )
    return Paginated[IncoherenceOut](
        items=incoherences.incoherences_out(db, lignes), total=total, limit=limit, offset=offset
    )
