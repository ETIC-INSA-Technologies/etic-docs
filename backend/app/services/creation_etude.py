"""Création d'une étude et rattachement à sa transaction HubSpot — cahier §5.1.1.

Décision §15.6 : une étude est créée **à l'unité**, depuis la carte HubSpot par un utilisateur
`eticdocs.write`, ou depuis l'admin par un utilisateur `eticdocs.manage`. La création automatique
à la détection d'une transaction relève du Lot 3 (§3.4).

Séquence d'une création, dans cet ordre — tout ce qui peut la refuser passe **avant** la moindre
écriture :

1. la transaction n'a pas déjà d'étude (`study_already_exists`, 409) ;
2. la transaction est lue dans HubSpot, **jamais** fournie par le client : le nom et le type de
   contrat qui dérivent l'identifiant sont ceux du CRM, pas ceux d'un formulaire ;
3. l'identifiant est dérivé (`numero_etude.deriver_identifiant`, fonction unique, MET-13). Un nom
   ou un type non conforme est refusé et tracé par un **log applicatif structuré** (MET-14) —
   le journal d'audit reste réservé à ce qui a eu lieu ;
4. l'identifiant n'est pas déjà pris par l'étude d'une autre transaction. S'il l'est, la création
   est refusée (`study_identifier_taken`, 409) **et** l'incohérence est consignée pour l'écran
   d'administration ;
5. pour un bon de commande, la convention cadre est retrouvée — dans ETIC Docs, sinon dans
   HubSpot, où elle est alors **créée automatiquement** dans la même opération ;
6. l'étude est insérée et journalisée (`etude.creation`), puis **resynchronisée** : elle naît
   avec son JSON d'étude et sa fraîcheur. Le dossier Drive n'est créé qu'au premier import.

Une panne HubSpot à n'importe quelle étape annule tout : il ne reste ni étude sans JSON, ni CC
créée pour un BC qui ne l'est pas.

Seuls les appels à HubSpot sont attendus sur la boucle d'événements : chaque étape base —
SQLAlchemy est synchrone — passe par `run_in_threadpool`.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core.constants import TYPE_CONTRAT_CC
from app.core.db import conflit_si_doublon
from app.core.errors import (
    CODE_FRAMEWORK_AGREEMENT_UNRESOLVED,
    CODE_STUDY_ALREADY_EXISTS,
    CODE_STUDY_IDENTIFIER_TAKEN,
    AppError,
)
from app.core.logging import HORS_JOURNAL_ERREURS
from app.integrations.hubspot import HubSpotClient
from app.models import Etude
from app.services import audit, etudes, etudes_json, incoherences
from app.services.numero_etude import PROPRIETE_TYPE_CONTRAT, IdentifiantEtude

logger = logging.getLogger(__name__)


def deja_creee(etude: Etude) -> AppError:
    return AppError(
        CODE_STUDY_ALREADY_EXISTS,
        f"Cette transaction est déjà rattachée à l'étude {etude.numero}.",
        409,
        details={"etude_id": etude.id, "numero": etude.numero},
    )


def _convention_introuvable(identifiant: IdentifiantEtude, raison: str, **details: Any) -> AppError:
    messages = {
        "introuvable": (
            f"Aucune transaction HubSpot de type « Convention cadre » dont le nom commence par "
            f"« {identifiant.numero_convention} - » n'a été trouvée. Le bon de commande ne peut "
            "pas être créé sans sa convention cadre : créez ou corrigez-la dans HubSpot."
        ),
        "ambigue": (
            f"Plusieurs transactions HubSpot de type « Convention cadre » portent le numéro "
            f"{identifiant.numero_convention}. Renommez les transactions en trop dans HubSpot : "
            "ETIC Docs ne choisit pas à votre place."
        ),
        "type_incompatible": (
            f"L'étude {identifiant.numero_convention} existe déjà dans ETIC Docs, mais ce "
            "n'est pas une convention cadre : un bon de commande ne peut pas lui être "
            "rattaché. Corrigez le nom ou le type de contrat de la transaction dans HubSpot."
        ),
        "transaction_deja_rattachee": (
            f"La transaction de la convention cadre {identifiant.numero_convention} est déjà "
            "rattachée à une autre étude dans ETIC Docs. Consultez l'écran des incohérences."
        ),
    }
    return AppError(
        CODE_FRAMEWORK_AGREEMENT_UNRESOLVED,
        messages[raison],
        400,
        details={
            "raison": raison,
            "numero_convention": identifiant.numero_convention,
            **details,
        },
    )


def _journaliser_refus(
    principal: Principal, hubspot_deal_id: str, erreur: AppError, objet: dict[str, Any]
) -> None:
    """MET-14 : un refus de création est tracé — hors du journal d'audit, par décision §15.6, et
    hors du journal des erreurs : l'utilisateur lit le refus, ce n'est pas un incident.

    Un type de contrat que le client HubSpot n'a pas traduit est tracé tel que sur le portail.
    """
    proprietes = etudes.proprietes_transaction(objet)
    portail = etudes.type_contrat_portail(objet)
    logger.warning(
        "création d'étude refusée",
        extra={
            "acteur_id": principal.membre_id,
            "hubspot_deal_id": hubspot_deal_id,
            "code": erreur.code,
            "dealname": str(proprietes.get("dealname") or "")[:120],
            "type_contrat": proprietes.get(PROPRIETE_TYPE_CONTRAT)
            if portail is None
            else portail.valeur,
            HORS_JOURNAL_ERREURS: True,
        },
    )


def _inserer(
    db: Session,
    *,
    identifiant: IdentifiantEtude,
    hubspot_deal_id: str,
    convention_cadre: Etude | None,
    principal: Principal,
    automatique: bool,
    request: Any,
) -> Etude:
    etude = Etude(
        numero=identifiant.numero,
        hubspot_deal_id=hubspot_deal_id,
        type_contrat=identifiant.type_contrat,
        titre=identifiant.titre,
        convention_cadre_id=None if convention_cadre is None else convention_cadre.id,
    )
    db.add(etude)
    # Filet de la course : deux créations concurrentes passent toutes deux les contrôles
    # préalables, et seule la base tranche (MET-01, MET-02).
    with conflit_si_doublon(
        "Cette étude vient d'être créée par ailleurs.",
        numero=identifiant.numero,
        hubspot_deal_id=hubspot_deal_id,
    ):
        db.flush()

    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_ETUDE_CREATION,
        cible_type=audit.CIBLE_ETUDE,
        cible_id=str(etude.id),
        details={
            "numero": etude.numero,
            "type_contrat": etude.type_contrat,
            "hubspot_deal_id": hubspot_deal_id,
            "convention_cadre": None if convention_cadre is None else convention_cadre.numero,
            # Une CC créée pour un BC n'a pas été demandée explicitement : le dire.
            "automatique": automatique,
        },
        request=request,
    )
    return etude


async def convention_cadre(
    db: Session,
    client: HubSpotClient,
    *,
    identifiant: IdentifiantEtude,
    principal: Principal,
    request: Any,
) -> Etude:
    """Étude de la convention cadre d'un BC — existante, ou créée depuis HubSpot (§5.1.1).

    Partagée avec l'alignement d'une étude devenue bon de commande
    (`services/alignement_hubspot.py`).
    """
    existante = await run_in_threadpool(
        etudes.chercher_par_numero, db, identifiant.numero_convention
    )
    if existante is not None:
        if existante.type_contrat != TYPE_CONTRAT_CC:
            raise _convention_introuvable(identifiant, "type_incompatible", etude_id=existante.id)
        return existante

    resultats = await client.chercher_transactions(
        jeton_nom=identifiant.numero_convention, type_contrat=TYPE_CONTRAT_CC
    )
    # La recherche HubSpot ratisse large (jeton contenu dans le nom) : seule compte une
    # transaction dont le nom et le type **dérivent exactement** l'identifiant de la CC.
    candidates: list[dict[str, Any]] = []
    for objet in resultats:
        try:
            derive = etudes.identifiant_transaction(objet)
        except AppError:
            continue
        if (
            derive.type_contrat == TYPE_CONTRAT_CC
            and derive.numero == identifiant.numero_convention
        ):
            candidates.append(objet)

    if not candidates:
        raise _convention_introuvable(identifiant, "introuvable")
    if len(candidates) > 1:
        raise _convention_introuvable(
            identifiant,
            "ambigue",
            hubspot_deal_ids=sorted(str(objet.get("id")) for objet in candidates),
        )

    transaction_cc = candidates[0]
    convention = await run_in_threadpool(
        _inserer_convention,
        db,
        identifiant=identifiant,
        hubspot_deal_id=str(transaction_cc.get("id")),
        principal=principal,
        request=request,
    )
    await etudes_json.resynchroniser(
        db,
        etude_id=convention.id,
        principal=principal,
        hubspot=client,
        transaction=transaction_cc,
        request=request,
    )
    return convention


def _inserer_convention(
    db: Session,
    *,
    identifiant: IdentifiantEtude,
    hubspot_deal_id: str,
    principal: Principal,
    request: Any,
) -> Etude:
    """Insère la convention cadre trouvée dans HubSpot, si sa transaction n'a pas déjà d'étude."""
    if etudes.chercher_par_deal(db, hubspot_deal_id) is not None:
        raise _convention_introuvable(
            identifiant, "transaction_deja_rattachee", hubspot_deal_id=hubspot_deal_id
        )
    identifiant_cc = IdentifiantEtude(
        numero=identifiant.numero_convention,
        type_contrat=TYPE_CONTRAT_CC,
        numero_convention=identifiant.numero_convention,
    )
    return _inserer(
        db,
        identifiant=identifiant_cc,
        hubspot_deal_id=hubspot_deal_id,
        convention_cadre=None,
        principal=principal,
        automatique=True,
        request=request,
    )


def _consigner_doublon(
    db: Session,
    *,
    hubspot_deal_id: str,
    objet: dict[str, Any],
    identifiant: IdentifiantEtude,
    request: Any,
) -> incoherences.Constat | None:
    """Identifiant déjà pris par l'étude d'une autre transaction : le constat est validé, pour
    survivre au refus qui suit (`incoherences.consigner_avant_refus`), et rendu."""
    doublon = etudes.constat_doublon(db, hubspot_deal_id, objet, identifiant=identifiant)
    if doublon is not None:
        # Aucune écriture n'a eu lieu : le constat peut être validé avant le refus.
        incoherences.consigner_avant_refus(
            db,
            hubspot_deal_id=hubspot_deal_id,
            natures_verifiees=incoherences.NATURES_SANS_ETUDE,
            constats=[doublon],
            request=request,
        )
    return doublon


async def creer(
    db: Session,
    *,
    hubspot_deal_id: str,
    principal: Principal,
    hubspot: HubSpotClient | None = None,
    request: Any = None,
) -> Etude:
    """Crée l'étude d'une transaction HubSpot (§5.1.1). Voir la docstring du module."""
    existante = await run_in_threadpool(etudes.chercher_par_deal, db, hubspot_deal_id)
    if existante is not None:
        raise deja_creee(existante)

    client = hubspot or HubSpotClient()
    objet = await etudes.lire_transaction(client, hubspot_deal_id)
    try:
        identifiant = etudes.identifiant_transaction(objet)
    except AppError as erreur:
        _journaliser_refus(principal, hubspot_deal_id, erreur, objet)
        raise

    doublon = await run_in_threadpool(
        _consigner_doublon,
        db,
        hubspot_deal_id=hubspot_deal_id,
        objet=objet,
        identifiant=identifiant,
        request=request,
    )
    if doublon is not None:
        erreur = AppError(
            CODE_STUDY_IDENTIFIER_TAKEN,
            f"L'identifiant {identifiant.numero} est déjà attribué à l'étude d'une autre "
            "transaction. Corrigez le nom de l'une des deux transactions dans HubSpot ; "
            "l'écart est signalé dans l'écran des incohérences.",
            409,
            details={
                "numero": identifiant.numero,
                "etude_id": doublon.etude_id,
            },
        )
        _journaliser_refus(principal, hubspot_deal_id, erreur, objet)
        raise erreur
    convention = (
        await convention_cadre(
            db, client, identifiant=identifiant, principal=principal, request=request
        )
        if identifiant.est_bc
        else None
    )

    etude = await run_in_threadpool(
        _inserer,
        db,
        identifiant=identifiant,
        hubspot_deal_id=hubspot_deal_id,
        convention_cadre=convention,
        principal=principal,
        automatique=False,
        request=request,
    )
    # Plus de doublon : un signalement resté ouvert pour cette transaction est levé par la
    # resynchronisation, dans la même lecture que ses propres vérifications.
    await etudes_json.resynchroniser(
        db,
        etude_id=etude.id,
        principal=principal,
        hubspot=client,
        transaction=objet,
        natures_levees=incoherences.NATURES_SANS_ETUDE,
        request=request,
    )
    return etude
