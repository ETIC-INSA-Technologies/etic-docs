"""Correspondance HubSpot — noms propres au portail (ADM-04, décision §15.12 du cahier)."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.auth.deps import Gestion
from app.core.db import SessionDb
from app.schemas.correspondance_hubspot import (
    CorrespondanceHubSpotIn,
    CorrespondanceHubSpotOut,
    EcartCorrespondanceOut,
    ListeOptionsOut,
    OptionPortailOut,
    OptionsCorrespondanceOut,
    VerificationCorrespondanceOut,
)
from app.services import correspondance_hubspot

router = APIRouter(prefix="/correspondance-hubspot", tags=["correspondance-hubspot"])


@router.get("", summary="Lit la correspondance des noms HubSpot (ADM-04)")
def lire_correspondance(db: SessionDb, principal: Gestion) -> CorrespondanceHubSpotOut:
    return CorrespondanceHubSpotOut.model_validate(correspondance_hubspot.lire(db))


@router.get(
    "/options", summary="Lit sur le portail les options des listes de choix réglables (ADM-04)"
)
async def options_correspondance(db: SessionDb, principal: Gestion) -> OptionsCorrespondanceOut:
    """Options de chaque liste de choix dont des valeurs se règlent (type de contrat, type de
    contact, civilité), lues sur le portail sous le nom de propriété en vigueur ; rien n'est
    écrit. Chaque liste dit le nom sous lequel elle a été lue. Propriété inconnue ou sans
    options : absente. Accès refusé : `avertissements`. HubSpot injoignable : `502`."""
    options, avertissements = await correspondance_hubspot.options(db)
    return OptionsCorrespondanceOut(
        options={
            cle: ListeOptionsOut(
                propriete=lues.propriete,
                options=[
                    OptionPortailOut(valeur=valeur, libelle=libelle)
                    for valeur, libelle in lues.options.items()
                ],
            )
            for cle, lues in options.items()
        },
        avertissements=avertissements,
    )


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


@router.post(
    "/verification", summary="Vérifie toute la correspondance sur le portail HubSpot (ADM-04)"
)
async def verifier_correspondance(
    db: SessionDb, principal: Gestion
) -> VerificationCorrespondanceOut:
    """Toutes les valeurs en vigueur, défauts compris, sont vérifiées sur le portail ; rien
    n'est écrit. Une entrée inconnue du portail est un écart (`200`), pas un refus. Accès
    refusé à une lecture : `avertissements`. HubSpot injoignable : `502`."""
    ecarts, avertissements = await correspondance_hubspot.verifier(db)
    return VerificationCorrespondanceOut(
        ecarts=[EcartCorrespondanceOut(cle=cle, message=texte) for cle, texte in ecarts.items()],
        avertissements=avertissements,
    )
