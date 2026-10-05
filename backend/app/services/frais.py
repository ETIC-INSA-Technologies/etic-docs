"""Frais de l'étude fixés depuis la carte — frais de gestion et éco-participation (§5.4.4).

Le JSON d'étude porte des **montants** en euros ; un pourcentage n'est qu'une façon de les
saisir (décision §15.8, amendée le 2026-10-04). Le commercial dit « 15 % du prix total signé »
ou « 2 000 € » pour chacun des deux frais, et ce module les traduit en euros **au moment de la
saisie** : un montant fixé ne suit plus le prix de l'étude, c'est ce qui le distingue du défaut.

Comme la confirmation de la rétribution (GEN-08), la lecture et l'écriture sont précédées d'une
resynchronisation (MET-10) : le prix sur lequel porte un pourcentage est celui du CRM à l'instant
de la saisie, et une étude incohérente avec sa transaction est refusée.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core.errors import AppError, champ_refuse
from app.schemas.etude_json import EtudeJsonV4
from app.schemas.frais import FraisOut, LigneFraisOut, SaisieFraisIn
from app.services import coherence_json, etudes_json, synchronisation_action

#: Champ du corps de la requête → champ des blocs `transaction` et `frais_saisis`.
CHAMPS_SAISIE: Final[dict[str, str]] = {
    "frais_gestion": "montant_frais_gestion",
    "eco_participation": "montant_eco_participation",
}


def prix_sans_frais(modele: EtudeJsonV4) -> float | None:
    """Prix de l'étude sans les frais : le total signé de la transaction, à défaut le prix des
    phases — la même base que le défaut (`coherence_json.transaction_hubspot`)."""
    if modele.transaction.total_signe_sans_frais is not None:
        return modele.transaction.total_signe_sans_frais
    return modele.totaux.prix_total if modele.phases else None


def montants_saisis(modele: EtudeJsonV4, saisies: Mapping[str, SaisieFraisIn]) -> dict[str, float]:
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
) -> EtudeJsonV4:
    """Frais de l'étude après resynchronisation (MET-10) : le prix affiché est celui du CRM."""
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
) -> EtudeJsonV4:
    """Traduit les frais saisis en euros, les écrit dans le JSON d'étude et journalise (NFR-04).

    Refus : `502` / `409` de MET-10 ; `422` de `montants_saisis`. La resynchronisation qui
    précède un refus est validée, comme pour la rétribution : elle n'a rien de faux.
    """
    resynchronisation = await synchronisation_action.resynchroniser_avant(
        db,
        etude_id=etude_id,
        action=synchronisation_action.ACTION_FRAIS,
        principal=principal,
        request=request,
    )
    modele = resynchronisation.modele
    try:
        montants = montants_saisis(modele, saisies)
    except AppError:
        await run_in_threadpool(db.commit)
        raise
    _, ecrit = await run_in_threadpool(
        etudes_json.appliquer_frais,
        db,
        etude_id=etude_id,
        montants=montants,
        saisies={nom: saisie.model_dump() for nom, saisie in saisies.items()},
        principal=principal,
        request=request,
    )
    return ecrit


def frais_out(db: Session, modele: EtudeJsonV4) -> FraisOut:
    """Frais servis à la carte : montants enregistrés, base du calcul et défauts.

    La part du prix total signé que représente chaque frais n'est pas servie : la carte la
    recalcule à chaque saisie, avec la même formule (`montants_frais`).
    """
    defauts = etudes_json.pourcentages_defauts(db)
    return FraisOut(
        prix_sans_frais=prix_sans_frais(modele),
        frais_gestion=LigneFraisOut(
            montant=modele.transaction.montant_frais_gestion,
            pourcentage_defaut=defauts["montant_frais_gestion"],
        ),
        eco_participation=LigneFraisOut(
            montant=modele.transaction.montant_eco_participation,
            pourcentage_defaut=defauts["montant_eco_participation"],
        ),
    )
