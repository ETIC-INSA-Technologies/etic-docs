"""Frais de l'étude fixés depuis la carte — frais de gestion et éco-participation (HUB-11).

Les frais sont des **montants** en euros, portés par la transaction HubSpot comme les autres
montants de l'étude (§15.39) : un pourcentage n'est qu'une façon de les saisir. Le commercial dit
« 15 % du prix total signé » ou « 2 000 € » pour chacun des deux frais ; ce module les traduit
en euros **au moment de la saisie**, puis les **écrit dans HubSpot** avec le montant de la
transaction recalculé (`services/montants_hubspot.py`). ETIC Docs n'en garde aucune copie : le
JSON d'étude les relit à la resynchronisation qui suit l'écriture.

Les pourcentages par défaut des Paramètres (ADM-04) ne font que **pré-remplir** la saisie d'un
frais que la transaction ne porte pas encore : ils ne s'appliquent jamais d'eux-mêmes.

Comme la confirmation de la rétribution (GEN-08), la lecture et l'écriture sont précédées d'une
resynchronisation (MET-10) : le prix sur lequel porte un pourcentage est celui du CRM à l'instant
de la saisie, et une étude incohérente avec sa transaction est refusée — sauf d'un montant
incohérent, que la fixation des frais répare.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core.errors import AppError, champ_refuse
from app.integrations.hubspot import HubSpotClient
from app.schemas.etude_json import EtudeJsonV5
from app.schemas.frais import FraisOut, LigneFraisOut, SaisieFraisIn
from app.services import audit, coherence_json, montants_hubspot, parametres, synchronisation_action
from app.services.acompte import prix_sans_frais

#: Champ du corps de la requête → champ du bloc `transaction`.
CHAMPS_SAISIE: Final[dict[str, str]] = {
    "frais_gestion": "montant_frais_gestion",
    "eco_participation": "montant_eco_participation",
}


def montants_saisis(modele: EtudeJsonV5, saisies: Mapping[str, SaisieFraisIn]) -> dict[str, float]:
    """Montants en euros des frais saisis, par champ du bloc `transaction` — ou `422`.

    Refus : les pourcentages atteignent 100 % ensemble (le total n'a pas de solution), ou un
    pourcentage est demandé alors que le prix de l'étude n'est pas connu.
    """
    fixes: dict[str, float] = {}
    pourcentages: dict[str, float] = {}
    for nom, saisie in saisies.items():
        champ = CHAMPS_SAISIE[nom]
        (pourcentages if saisie.mode == "pourcentage" else fixes)[champ] = saisie.valeur
    if sum(pourcentages.values()) >= 100:
        raise champ_refuse(
            "frais_gestion",
            "Ensemble, les frais en pourcentage doivent rester sous 100 % du prix total.",
            type_="pourcentages_excessifs",
        )
    base = prix_sans_frais(modele)
    if pourcentages and base is None:
        raise champ_refuse(
            "frais_gestion",
            "Le prix de l'étude n'est pas encore connu : saisissez les frais en euros, ou "
            "renseignez le total signé sans frais dans HubSpot.",
            type_="prix_inconnu",
        )
    montants = coherence_json.montants_frais(base, fixes=fixes, pourcentages=pourcentages)
    return {champ: montant for champ, montant in montants.items() if montant is not None}


async def lire(
    db: Session, *, etude_id: int, principal: Principal, request: Any = None
) -> EtudeJsonV5:
    """Frais de l'étude après resynchronisation (MET-10) : ceux de la transaction HubSpot."""
    resynchronisation = await synchronisation_action.resynchroniser_avant(
        db,
        etude_id=etude_id,
        action=synchronisation_action.ACTION_FRAIS,
        principal=principal,
        request=request,
    )
    return resynchronisation.modele


async def fixer(
    db: Session,
    *,
    etude_id: int,
    saisies: Mapping[str, SaisieFraisIn],
    principal: Principal,
    request: Any = None,
) -> EtudeJsonV5:
    """Traduit les frais saisis en euros, les écrit dans HubSpot avec le montant recalculé,
    resynchronise et journalise (NFR-04).

    Refus : `502` / `409` de MET-10 ; `422` de `montants_saisis` ; `502` si HubSpot refuse
    l'écriture — rien n'est alors écrit. La resynchronisation qui précède un refus est validée,
    comme pour la rétribution : elle n'a rien de faux.
    """
    client = HubSpotClient()
    resynchronisation = await synchronisation_action.resynchroniser_avant(
        db,
        etude_id=etude_id,
        action=synchronisation_action.ACTION_FRAIS,
        principal=principal,
        hubspot=client,
        request=request,
    )
    try:
        montants = montants_saisis(resynchronisation.modele, saisies)
    except AppError:
        await run_in_threadpool(db.commit)
        raise
    ecrite = await montants_hubspot.ecrire(
        db,
        client,
        etude_id=etude_id,
        proprietes=montants_hubspot.ecriture_frais(resynchronisation.modele, montants),
        action=audit.ACTION_FRAIS_FIXATION,
        # « 15 % » et « 182,93 € » ne disent pas la même intention : la saisie est gardée.
        details={"saisies": {nom: saisie.model_dump() for nom, saisie in saisies.items()}},
        principal=principal,
        request=request,
    )
    return ecrite.modele


def pourcentages_defauts(db: Session) -> dict[str, float]:
    """Pourcentages par défaut des frais (ADM-04), en % du prix total signé : ils pré-remplissent
    la saisie d'un frais que la transaction ne porte pas. Indexés par champ du bloc."""
    lus = parametres.valeurs(
        db,
        (
            parametres.CLE_POURCENTAGE_FRAIS_GESTION_DEFAUT,
            parametres.CLE_POURCENTAGE_ECO_PARTICIPATION_DEFAUT,
        ),
    )
    return {
        "montant_frais_gestion": parametres.pourcentage_frais_gestion_defaut(db, lus=lus),
        "montant_eco_participation": parametres.pourcentage_eco_participation_defaut(db, lus=lus),
    }


def frais_out(db: Session, modele: EtudeJsonV5) -> FraisOut:
    """Frais servis à la carte : ceux de la transaction, la base du calcul, le montant de la
    transaction et les défauts qui pré-remplissent un frais absent.

    La part du prix total signé que représente chaque frais n'est pas servie : la carte la
    recalcule à chaque saisie, avec la même formule (`montants_frais`).
    """
    defauts = pourcentages_defauts(db)
    return FraisOut(
        prix_sans_frais=prix_sans_frais(modele),
        montant_transaction=modele.transaction.montant,
        frais_gestion=LigneFraisOut(
            montant=modele.transaction.montant_frais_gestion,
            pourcentage_defaut=defauts["montant_frais_gestion"],
        ),
        eco_participation=LigneFraisOut(
            montant=modele.transaction.montant_eco_participation,
            pourcentage_defaut=defauts["montant_eco_participation"],
        ),
    )
