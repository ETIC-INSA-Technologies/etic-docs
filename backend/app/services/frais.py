"""Frais de l'étude fixés depuis la carte — frais de gestion et éco-participation (HUB-11).

Les frais sont des **montants** en euros, portés par la transaction HubSpot comme les autres
montants de l'étude (§15.39). Ce que le commercial fixe dans l'onglet Trésorerie, c'est leur
**règle** (§15.39) : « 15 % du montant total » ou « 2 000 € », pour chacun des deux frais. La
règle est enregistrée dans le JSON d'étude (`regles_frais`, sans montant), puis le calcul
unique des montants (`services/montants_hubspot.py`) écrit dans HubSpot les frais, le montant
total sans frais tiré du phasage et le montant total. Le même calcul s'applique ensuite de
lui-même à chaque import du phasage.

Sans règle enregistrée, la règle effective d'un frais est le montant de HubSpot s'il le porte,
sinon le pourcentage par défaut des Paramètres (`montants_hubspot.regles_effectives`).

Comme la confirmation de la rétribution (GEN-08), la lecture et l'écriture sont précédées d'une
resynchronisation (MET-10) : le prix sur lequel porte un pourcentage est celui du CRM à l'instant
de la saisie, et une étude incohérente avec sa transaction est refusée — sauf d'un montant
incohérent, que la fixation des frais répare.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core.errors import AppError, champ_refuse
from app.integrations.hubspot import HubSpotClient
from app.schemas.etude_json import EtudeJsonV6, RegleFrais, ReglesFrais
from app.schemas.frais import (
    FraisOut,
    LigneFraisOut,
    MontantsHubSpotOut,
    RegleFraisOut,
    SaisieFraisIn,
)
from app.services import (
    audit,
    coherence_json,
    etudes_json,
    montants_hubspot,
    synchronisation_action,
)
from app.services.acompte import prix_sans_frais


def regles_saisies(
    modele: EtudeJsonV6, saisies: Mapping[str, SaisieFraisIn]
) -> tuple[dict[str, RegleFrais], dict[str, float]]:
    """Règles des frais saisis, et montants en euros de ceux saisis en montant — ou `422`.

    Refus : les pourcentages atteignent 100 % ensemble (le total n'a pas de solution), ou un
    pourcentage est demandé alors que le montant total sans frais n'est pas connu.
    """
    regles: dict[str, RegleFrais] = {}
    fixes: dict[str, float] = {}
    somme_pourcentages = 0.0
    for cle, saisie in saisies.items():
        if saisie.mode == "pourcentage":
            regles[cle] = RegleFrais(mode="pourcentage", valeur=saisie.valeur)
            somme_pourcentages += saisie.valeur
        else:
            regles[cle] = RegleFrais(mode="montant")
            fixes[cle] = saisie.valeur
    if somme_pourcentages >= 100:
        raise champ_refuse(
            "frais_gestion",
            "Ensemble, les frais en pourcentage doivent rester sous 100 % du montant total.",
            type_="pourcentages_excessifs",
        )
    # Un frais qui n'est pas fixé en euros l'est en pourcentage.
    if len(fixes) < len(regles) and prix_sans_frais(modele) is None:
        raise champ_refuse(
            "frais_gestion",
            "Le montant total sans frais n'est pas encore connu : importez le phasage dans "
            "l'onglet Phasage, ou saisissez les frais en euros.",
            type_="prix_inconnu",
        )
    return regles, fixes


async def lire(
    db: Session, *, etude_id: int, principal: Principal, request: Any = None
) -> EtudeJsonV6:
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
) -> EtudeJsonV6:
    """Enregistre la saisie comme règle des frais, écrit dans HubSpot les montants qu'elle
    donne et les lignes de frais (`montants_hubspot.cible`, §15.41), resynchronise et
    journalise (NFR-04).

    La règle est écrite dans la transaction de la base qui précède l'écriture dans HubSpot, et
    validée avec le premier audit de `montants_hubspot.envoyer` — celui des lignes, ou à défaut
    des montants : une panne de HubSpot avant ou pendant l'écriture des lignes ne laisse pas de
    règle ; après, la règle reste avec les lignes écrites. Seul le bloc `regles_frais` change
    (`etudes_json.appliquer_regles_frais`) : la resynchronisation qui suit l'écriture dans
    HubSpot le reprend de la ligne, et sans changement dans HubSpot, le JSON est déjà à jour.

    Refus : `502` / `409` de MET-10 ; `422` de `regles_saisies` ; `502` si HubSpot refuse
    l'écriture — rien n'est alors écrit, sauf des lignes déjà passées (voir plus haut). La
    resynchronisation qui précède un refus est validée, comme pour la rétribution : elle n'a
    rien de faux.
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
    modele = resynchronisation.modele
    try:
        regles, fixes = regles_saisies(modele, saisies)
    except AppError:
        await run_in_threadpool(db.commit)
        raise
    avec_regles = await run_in_threadpool(
        lambda: etudes_json.appliquer_regles_frais(
            db,
            ligne=resynchronisation.ligne,
            modele=modele,
            regles=ReglesFrais.model_validate(regles),
        )
    )
    ecrite = await montants_hubspot.ecrire(
        db,
        client,
        etude_id=etude_id,
        cible=montants_hubspot.cible(modele, regles, fixes=fixes),
        action=audit.ACTION_FRAIS_FIXATION,
        # « 15 % » et « 182,93 € » ne disent pas la même intention : la saisie est gardée.
        details={"saisies": {nom: saisie.model_dump() for nom, saisie in saisies.items()}},
        principal=principal,
        request=request,
        journaliser_sans_changement=avec_regles is not None,
    )
    if ecrite is not None:
        return ecrite.modele
    return avec_regles or modele


def montants_hubspot_out(db: Session, modele: EtudeJsonV6) -> MontantsHubSpotOut:
    """Ce que l'application d'un phasage, dont `modele` est l'aperçu, changera dans HubSpot —
    le calcul unique, sur ses règles effectives —, rédigé."""
    regles = montants_hubspot.regles_etude(db, modele)
    return MontantsHubSpotOut(message=montants_hubspot.message_montants(modele, regles))


def frais_out(db: Session, modele: EtudeJsonV6) -> FraisOut:
    """Frais servis à la carte : ceux de la transaction, leur règle effective et sa provenance,
    la base du calcul et sa provenance, le montant de la transaction.

    La part du montant total que représente chaque frais n'est pas servie : la carte la
    recalcule à chaque saisie, avec la même formule (`montants_frais`).
    """
    defauts = montants_hubspot.pourcentages_defauts(db)
    effectives = montants_hubspot.regles_effectives(modele, defauts)
    cibles = montants_hubspot.montants_cibles(
        modele, {cle: effective.regle for cle, effective in effectives.items()}
    )

    def ligne(cle: str) -> LigneFraisOut:
        effective = effectives[cle]
        return LigneFraisOut(
            montant=getattr(modele.transaction, coherence_json.FRAIS[cle]),
            pourcentage_defaut=defauts[cle],
            regle=RegleFraisOut(
                mode=effective.regle.mode,
                valeur=effective.regle.valeur,
                provenance=effective.provenance,
            ),
        )

    return FraisOut(
        prix_sans_frais=cibles.sans_frais,
        source_prix_sans_frais=cibles.provenance_sans_frais,
        montant_transaction=modele.transaction.montant,
        regles_enregistrees=modele.regles_frais is not None,
        frais_gestion=ligne("frais_gestion"),
        eco_participation=ligne("eco_participation"),
    )
