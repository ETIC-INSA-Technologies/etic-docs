"""Journal d'audit — NFR-04, **lecture seule**.

Ce module ne déclare **que** des routes `GET` : le journal et ses auteurs. C'est un invariant,
pas un oubli : le journal n'est pas modifiable via l'API (`ARCHITECTURE.md` §10). Aucun
`POST`, `PUT`, `PATCH` ni `DELETE` ne doit apparaître ici — la garantie est doublée au niveau
des droits PostgreSQL (`eticdocs_app` : `INSERT`/`SELECT` seulement sur `evenements_audit`,
`DATABASE.md` §9), mais l'absence d'endpoint est la première ligne de défense.

La consultation exige `eticdocs.manage` : le journal porte des identifiants d'acteurs et le
détail des actions, ce n'est pas une donnée de lecture courante.
"""

from __future__ import annotations

import unicodedata
from typing import Annotated

from fastapi import APIRouter, Query
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Gestion
from app.core.db import SessionDb
from app.schemas.audit import ActeurAuditOut, ActeurType, EvenementAuditOut, TriAudit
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
    acteur_type: Annotated[
        ActeurType | None,
        Query(description="Nature de l'acteur (`systeme` : actions automatiques)."),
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
        acteur_type=acteur_type,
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


def _cle_alphabetique(nom: str | None) -> str:
    """Clé de tri d'un nom, sans casse ni accents : `casefold` seul rangerait « É » après « Z »."""
    decompose = unicodedata.normalize("NFKD", nom or "")
    return "".join(c for c in decompose if not unicodedata.combining(c)).casefold()


@router.get("/acteurs", summary="Auteurs présents au journal d'audit (NFR-04)")
async def lister_acteurs(db: SessionDb, principal: Gestion) -> list[ActeurAuditOut]:
    """Les choix du filtre par auteur : chaque membre qui a au moins une entrée, nommé par
    l'annuaire comme dans le journal, puis l'acteur système s'il en a une. Liste complète, non
    paginée : la recherche dans les noms se fait à l'écran."""
    membres, systeme = await run_in_threadpool(audit.acteurs, db)
    noms = await noms_membres.lire(membres)
    acteurs = sorted(
        (
            ActeurAuditOut(
                acteur_type="membre", acteur_id=membre_id, acteur_nom=noms.get(membre_id)
            )
            for membre_id in membres
        ),
        # Les membres nommés d'abord, par ordre alphabétique (« Émile » avant « Zoé ») ; ceux que
        # l'annuaire ne nomme pas ensuite, par identifiant.
        key=lambda a: (a.acteur_nom is None, _cle_alphabetique(a.acteur_nom), a.acteur_id),
    )
    if systeme:
        acteurs.append(ActeurAuditOut(acteur_type="systeme"))
    return acteurs
