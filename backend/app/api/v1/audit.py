"""Journal d'audit — NFR-04, **lecture seule**.

Ce module ne déclare **qu'une** route, en `GET`. C'est un invariant, pas un oubli : le
journal n'est pas modifiable via l'API (`ARCHITECTURE.md` §10). Aucun `POST`, `PUT`, `PATCH`
ni `DELETE` ne doit apparaître ici — la garantie est doublée au niveau des droits PostgreSQL
(`eticdocs_app` : `INSERT`/`SELECT` seulement sur `evenements_audit`, `DATABASE.md` §9),
mais l'absence d'endpoint est la première ligne de défense.

La consultation exige `eticdocs.manage` : le journal porte des identifiants d'acteurs et le
détail des actions, ce n'est pas une donnée de lecture courante.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Gestion
from app.core.db import SessionDb
from app.schemas.audit import EvenementAuditOut, TriAudit
from app.schemas.common import Paginated, SensTri
from app.services import audit, noms_membres

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", summary="Consulte le journal d'audit (NFR-04)")
async def lister_evenements(
    db: SessionDb,
    principal: Gestion,
    action: Annotated[
        str | None,
        Query(max_length=100, description="Action exacte (`document.import`, `json.edition`…)."),
    ] = None,
    cible_type: Annotated[
        str | None, Query(max_length=100, description="Type d'entité visée.")
    ] = None,
    cible_id: Annotated[
        str | None, Query(max_length=128, description="Identifiant de la cible.")
    ] = None,
    acteur_id: Annotated[
        str | None, Query(max_length=128, description="`membre_id` de l'acteur.")
    ] = None,
    correlation_id: Annotated[
        str | None,
        Query(max_length=128, description="Suivi de bout en bout d'une requête (NFR-08)."),
    ] = None,
    tri: Annotated[TriAudit, Query(description="Colonne de tri.")] = "horodatage",
    sens: Annotated[SensTri, Query(description="Sens du tri.")] = "desc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Paginated[EvenementAuditOut]:
    """Chaque entrée porte le nom de son acteur, lu dans l'annuaire ETIC Members entre la
    lecture de la page et sa sortie (`noms_membres`, jamais levant) : la base n'en garde que
    l'identifiant (NFR-05)."""
    lignes, total = await run_in_threadpool(
        audit.lister,
        db,
        action=action,
        cible_type=cible_type,
        cible_id=cible_id,
        acteur_id=acteur_id,
        correlation_id=correlation_id,
        tri=tri,
        sens=sens,
        limit=limit,
        offset=offset,
    )
    noms = await noms_membres.lire(ligne.acteur_id for ligne in lignes)
    return Paginated[EvenementAuditOut](
        items=[
            EvenementAuditOut.model_validate(ligne).model_copy(
                update={"acteur_nom": noms.get(ligne.acteur_id or "")}
            )
            for ligne in lignes
        ],
        total=total,
        limit=limit,
        offset=offset,
    )
