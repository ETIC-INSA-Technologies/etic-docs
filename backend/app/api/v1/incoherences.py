"""Incohérences entre les études et leurs transactions HubSpot — cahier §5.1.1.

Écran d'administration en **lecture seule** : une incohérence se corrige dans HubSpot, et se
lève d'elle-même à la vérification suivante (synchronisation, ouverture de la carte). Aucune
route d'écriture n'existe ici — l'alignement ou le rattachement d'une étude se font depuis la carte.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import Principal, require_permission
from app.core.constants import PERMISSION_MANAGE
from app.core.db import get_db
from app.models import Etude, Incoherence
from app.schemas.common import Paginated, SensTri
from app.schemas.incoherence import IncoherenceOut, TriIncoherences
from app.services import incoherences

router = APIRouter(prefix="/incoherences", tags=["incoherences"])

Gestion = Annotated[Principal, Depends(require_permission(PERMISSION_MANAGE))]
Db = Annotated[Session, Depends(get_db)]


def incoherences_out(db: Session, lignes: Sequence[Incoherence]) -> list[IncoherenceOut]:
    """Sérialisation, numéro d'étude résolu en **une** requête pour toute la liste."""
    ids = {ligne.etude_id for ligne in lignes if ligne.etude_id is not None}
    numeros = (
        dict(db.execute(select(Etude.id, Etude.numero).where(Etude.id.in_(ids))).all())
        if ids
        else {}
    )
    return [
        IncoherenceOut(
            id=ligne.id,
            nature=ligne.nature,  # type: ignore[arg-type]
            hubspot_deal_id=ligne.hubspot_deal_id,
            etude_id=ligne.etude_id,
            etude_numero=numeros.get(ligne.etude_id),
            message=incoherences.message(ligne),
            details=dict(ligne.details or {}),
            detectee_at=ligne.detectee_at,
            verifiee_at=ligne.verifiee_at,
            levee_at=ligne.levee_at,
        )
        for ligne in lignes
    ]


@router.get("", summary="Incohérences entre études et transactions HubSpot (§5.1.1)")
async def lister_incoherences(
    db: Db,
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
        items=incoherences_out(db, lignes), total=total, limit=limit, offset=offset
    )
