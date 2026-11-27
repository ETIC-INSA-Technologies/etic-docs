"""Acompte et type de client de l'étude, depuis l'onglet Trésorerie de la carte (GEN-18, GEN-14).

Les mêmes choix que les fenêtres de la génération (`generation/acompte.py`,
`generation/type_client.py`), sans document à générer : ils valent pour l'étude, pas pour un
type. La lecture et l'écriture proposent ce que la fenêtre proposerait
(`demandes.acompte_propose`, `demandes.type_client_propose`) ; l'écriture suit la séquence des
fenêtres (`fenetre.ecrire_apres_resynchronisation` : MET-10 au nom des mêmes actions, qui
tolèrent un contenu incohérent seul, puis validation) et leurs écritures journalisées
(`etudes_json.appliquer_acompte`, `etudes_json.appliquer_type_client`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.integrations.hubspot import HubSpotClient
from app.models import Etude, EtudeJson
from app.schemas.etude_json import EtudeJsonV7
from app.services import etudes_json, parametres, synchronisation_action
from app.services.generation.demandes import (
    DemandeAcompte,
    DemandeTypeClient,
    acompte_propose,
    type_client_propose,
)
from app.services.generation.fenetre import ecrire_apres_resynchronisation


@dataclass(frozen=True, slots=True)
class AcompteClient:
    """Ce que l'onglet Trésorerie affiche : l'acompte et le type de client proposés."""

    acompte: DemandeAcompte
    type_client: DemandeTypeClient


async def _proposes(
    db: Session, etude: Etude, modele: EtudeJsonV7 | None, hubspot: HubSpotClient
) -> AcompteClient:
    """L'acompte et le type de client proposés sur `modele`. L'association à une entreprise
    n'est lue dans HubSpot que si aucun type n'est enregistré : c'est elle qui le déduit
    alors ; après une resynchronisation, le client l'a déjà."""
    entreprise_associee = False
    if modele is None or modele.type_client is None:
        entreprise_associee = await hubspot.a_une_entreprise(etude.hubspot_deal_id)
    pourcentage_defaut = await run_in_threadpool(parametres.pourcentage_acompte_defaut, db)
    return AcompteClient(
        acompte=acompte_propose(modele, pourcentage_defaut=pourcentage_defaut),
        type_client=type_client_propose(modele, entreprise_associee=entreprise_associee),
    )


async def lire(db: Session, *, etude: Etude) -> AcompteClient:
    """L'acompte et le type de client du JSON d'étude en base, sans resynchronisation : rien
    n'y est calculé depuis la transaction, hors l'association à une entreprise. Refus : `502`
    si HubSpot ne répond pas à cette lecture."""
    modele = await run_in_threadpool(etudes_json.modele_en_base, db, etude.id)
    return await _proposes(db, etude, modele, HubSpotClient())


async def _enregistrer(
    db: Session,
    *,
    etude: Etude,
    action: str,
    ecrire: Callable[[], tuple[EtudeJson, EtudeJsonV7]],
    principal: Principal,
    request: Any,
) -> AcompteClient:
    """Resynchronise (MET-10), écrit, valide, et rend ce que l'onglet affiche désormais."""

    async def ecrire_hors_boucle(_: HubSpotClient) -> tuple[EtudeJson, EtudeJsonV7]:
        return await run_in_threadpool(ecrire)

    hubspot, _, modele = await ecrire_apres_resynchronisation(
        db,
        etude_id=etude.id,
        action=action,
        ecrire=ecrire_hors_boucle,
        principal=principal,
        request=request,
    )
    return await _proposes(db, etude, modele, hubspot)


async def enregistrer_acompte(
    db: Session,
    *,
    etude: Etude,
    actif: bool,
    pourcentage: float,
    principal: Principal,
    request: Any = None,
) -> AcompteClient:
    """Écrit l'acompte (GEN-18), journalisé `acompte.confirmation` sans type de document.
    Refus : `502` / `409` de MET-10 ; le pourcentage est contrôlé au bord (schéma d'entrée)."""
    return await _enregistrer(
        db,
        etude=etude,
        action=synchronisation_action.ACTION_ACOMPTE,
        ecrire=lambda: etudes_json.appliquer_acompte(
            db,
            etude_id=etude.id,
            actif=actif,
            pourcentage=pourcentage,
            type_code=None,
            principal=principal,
            request=request,
        ),
        principal=principal,
        request=request,
    )


async def enregistrer_type_client(
    db: Session,
    *,
    etude: Etude,
    type_client: str,
    principal: Principal,
    request: Any = None,
) -> AcompteClient:
    """Écrit le type de client (GEN-14), journalisé `type_client.confirmation` sans type de
    document. Refus : `502` / `409` de MET-10."""
    return await _enregistrer(
        db,
        etude=etude,
        action=synchronisation_action.ACTION_TYPE_CLIENT,
        ecrire=lambda: etudes_json.appliquer_type_client(
            db,
            etude_id=etude.id,
            type_client=type_client,
            type_code=None,
            principal=principal,
            request=request,
        ),
        principal=principal,
        request=request,
    )
