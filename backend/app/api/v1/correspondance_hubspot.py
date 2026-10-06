"""Correspondance HubSpot — noms propres au portail (ADM-04, décision §15.12 du cahier)."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.auth.deps import Gestion
from app.core.db import SessionDb
from app.schemas.correspondance_hubspot import CorrespondanceHubSpotIn, CorrespondanceHubSpotOut
from app.services import correspondance_hubspot

router = APIRouter(prefix="/correspondance-hubspot", tags=["correspondance-hubspot"])


@router.get("", summary="Lit la correspondance des noms HubSpot (ADM-04)")
def lire_correspondance(db: SessionDb, principal: Gestion) -> CorrespondanceHubSpotOut:
    return CorrespondanceHubSpotOut.model_validate(correspondance_hubspot.lire(db))


@router.put("", summary="Enregistre la correspondance des noms HubSpot (ADM-04)")
async def enregistrer_correspondance(
    db: SessionDb, principal: Gestion, request: Request, donnees: CorrespondanceHubSpotIn
) -> CorrespondanceHubSpotOut:
    """Seules les entrées modifiées sont vérifiées sur le portail puis écrites, chacune
    journalisée (`parametre.modification`). Forme, doublon ou nom inconnu du portail : `422`,
    une erreur par champ (`details.errors[].loc = ["body", "valeurs", <clé>]`), rien n'est
    écrit. Accès refusé à la vérification (scope manquant) : enregistré, avec un
    avertissement. HubSpot injoignable : `502`."""
    resultat = await correspondance_hubspot.enregistrer(
        db, valeurs=donnees.valeurs, principal=principal, request=request
    )
    return CorrespondanceHubSpotOut.model_validate(resultat)
