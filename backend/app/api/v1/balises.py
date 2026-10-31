"""Référentiel des balises — ADM-03, décision §15.15.

Consultation et écriture réservées à un `manage`, comme toute l'admin (AUTH-08). Une balise se
définit ici une fois, puis se rattache aux types qui l'emploient
(`PUT /types-document/{id}/balises`).

Création, modification et liste des propriétés du portail attendent HubSpot, la suppression
Google (elle lit les templates qui pourraient encore l'écrire) : elles restent `async`, et
leurs accès base passent par l'exécuteur. Les autres routes sont `def`.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path, Request, status
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Gestion
from app.core.db import SessionDb
from app.schemas.balise import (
    BaliseIn,
    BaliseOut,
    ProprieteHubSpotOut,
    ProvenanceHubSpot,
    SourcesBalisesOut,
)
from app.services import balises

router = APIRouter(prefix="/balises", tags=["balises"])

IdBalise = Annotated[int, Path(ge=1, description="Identifiant de la balise.")]


@router.get("", summary="Liste les balises")
def lister_balises(db: SessionDb, principal: Gestion) -> list[BaliseOut]:
    """Toutes les balises, triées par clé, avec les types qui les emploient."""
    return [BaliseOut.model_validate(balise) for balise in balises.lister(db)]


@router.get("/sources", summary="Provenances et données proposables pour une balise")
def lister_sources(principal: Gestion) -> SourcesBalisesOut:
    """Provenances, données préparées par ETIC Docs, formats d'une propriété du portail.

    Déclarée **avant** `/{balise_id}` : ce segment n'est pas un identifiant. Aucun accès base —
    le catalogue vit dans le code (`services/resolution_balises.py`).
    """
    return balises.sources()


@router.get("/proprietes-hubspot/{provenance}", summary="Propriétés du portail pour une provenance")
async def lister_proprietes_hubspot(
    principal: Gestion, provenance: ProvenanceHubSpot
) -> list[ProprieteHubSpotOut]:
    """Propriétés du portail HubSpot qu'une balise de cette provenance peut afficher (§15.15).

    Lues sur le portail à chaque appel, triées par libellé. HubSpot indisponible : `502
    service=hubspot` (NFR-06) — l'écran le dit et garde le reste du formulaire.
    """
    return await balises.proprietes_hubspot(provenance)


@router.post("", status_code=status.HTTP_201_CREATED, summary="Crée une balise")
async def creer_balise(
    db: SessionDb, principal: Gestion, request: Request, donnees: BaliseIn
) -> BaliseOut:
    """Crée une balise, journalisée (`balise.creation`).

    Refus `422` sur le champ fautif : clé mal formée ou déjà prise, source inconnue, propriété
    absente du portail, format que la source n'admet pas."""
    balise = await balises.creer(db, donnees=donnees, principal=principal, request=request)
    return await run_in_threadpool(BaliseOut.model_validate, balise)


@router.put("/{balise_id}", summary="Modifie une balise")
async def modifier_balise(
    db: SessionDb, principal: Gestion, request: Request, balise_id: IdBalise, donnees: BaliseIn
) -> BaliseOut:
    """Remplace la définition d'une balise, journalisée (`balise.modification`) ; les types
    qui l'emploient suivent. Mêmes refus qu'à la création, plus `409`
    (`balise_employee_hors_famille`) si elle passe à l'intervenant alors qu'un type qui n'a pas
    l'intervenant pour cible l'emploie, `409` (`balise_employee_hors_avenant`) si elle passe au
    document d'origine d'un avenant (`avenant.*`) alors qu'un type qui n'en est pas un l'emploie."""
    balise = await balises.modifier(
        db, balise_id=balise_id, donnees=donnees, principal=principal, request=request
    )
    return await run_in_threadpool(BaliseOut.model_validate, balise)


@router.delete(
    "/{balise_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Supprime une balise"
)
async def supprimer_balise(
    db: SessionDb, principal: Gestion, request: Request, balise_id: IdBalise
) -> None:
    """Supprime la balise et la retire des types qui l'employaient (`balise.suppression`, qui
    les nomme). Refus `409` (`balise_ecrite_dans_template`, `details.types` : code → templates)
    tant qu'un template d'un de ces types l'écrit ; Google indisponible : `502 service=drive`."""
    await balises.supprimer(db, balise_id=balise_id, principal=principal, request=request)
