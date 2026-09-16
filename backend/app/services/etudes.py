"""Études — consultation et vérification de cohérence avec HubSpot (cahier §5.1, §5.1.1).

La **création** vit dans `services/creation_etude.py` : elle orchestre HubSpot, la convention
cadre d'un bon de commande et la première resynchronisation, ce qui ferait de ce module un
nœud d'imports circulaires avec `services/etudes_json.py`.

Quelle que soit l'opération, l'identifiant reste **dérivé** du nom et du type de contrat de la
transaction par `services/numero_etude.py`, jamais saisi (MET-13), jamais modifié (MET-15).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from typing import Any, Final

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.constants import INCOHERENCE_IDENTIFIANT_EN_DOUBLE
from app.core.errors import CODE_NOT_FOUND, AppError, not_found
from app.integrations.base import IntegrationError
from app.integrations.hubspot import HubSpotClient
from app.models import Etude, Incoherence
from app.services import incoherences

# Import nominatif et minimal : une recherche « qui dérive un identifiant d'étude ? » doit
# continuer de ne désigner qu'un seul module (critère d'acceptation MET-13).
from app.services.numero_etude import (
    PROPRIETE_TYPE_CONTRAT,
    Ecart,
    constater_ecarts,
    deriver_identifiant,
)
from app.services.tri import motif_recherche, ordonner

logger = logging.getLogger(__name__)

#: Temps maximal accordé à la relecture de la transaction à l'ouverture de la carte, rejeux
#: compris. La vérification de cohérence est **non levante** : passé ce délai, la carte est
#: rendue avec les incohérences déjà connues plutôt que d'attendre un HubSpot lent — sans cette
#: borne, un CRM en difficulté (timeouts de 10 s rejoués deux fois) immobilisait la carte
#: au-delà de son propre délai d'abandon (15 s), et elle finissait en écran d'erreur.
DELAI_VERIFICATION_CARTE_SECONDES: Final[float] = 4.0


def lien_admin(etude_id: int) -> str:
    """Lien profond vers la vue d'une étude dans l'admin (HUB-05).

    Construit à partir d'`ADMIN_BASE_URL` : la carte HubSpot n'a pas à connaître le domaine
    de l'admin, qui diffère entre dev, recette et production.
    """
    base = str(get_settings().ADMIN_BASE_URL).rstrip("/")
    return f"{base}/etudes/{etude_id}"


#: Clés de tri acceptées par `lister()` — miroir de `schemas.etude.TriEtudes`.
TRIS: Final[dict[str, tuple[Any, ...]]] = {
    "numero": (Etude.numero,),
    "type_contrat": (Etude.type_contrat, Etude.numero),
    "hubspot_deal_id": (Etude.hubspot_deal_id,),
    "created_at": (Etude.created_at,),
    "updated_at": (Etude.updated_at,),
}


def _filtrer(
    requete: Select[Any],
    *,
    numero: str | None,
    hubspot_deal_id: str | None,
    types_contrat: Sequence[str] | None,
    recherche: str | None,
) -> Select[Any]:
    if numero:
        requete = requete.where(Etude.numero == numero)
    if hubspot_deal_id:
        requete = requete.where(Etude.hubspot_deal_id == hubspot_deal_id)
    if types_contrat:
        # Tri et exclusion par type de contrat (§5.1.1) : « CE et BC » exclut les CC.
        requete = requete.where(Etude.type_contrat.in_(list(types_contrat)))
    if recherche:
        # Saisie libre : un début d'identifiant (`41` trouve 4117 et 41171) ou un fragment
        # de l'identifiant de transaction — les deux façons dont un membre désigne une étude.
        saisie = recherche.strip()
        requete = requete.where(
            Etude.numero.ilike(motif_recherche(saisie, prefixe=True), escape="\\")
            | Etude.hubspot_deal_id.ilike(motif_recherche(saisie), escape="\\")
        )
    return requete


def lister(
    db: Session,
    *,
    numero: str | None = None,
    hubspot_deal_id: str | None = None,
    types_contrat: Sequence[str] | None = None,
    recherche: str | None = None,
    tri: str = "numero",
    sens: str = "desc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[Sequence[Etude], int]:
    """Études filtrées et total avant pagination.

    Tri par défaut par identifiant décroissant, **lexicographique** : les 4 chiffres de tête
    (zéros compris) ordonnent les études récentes en premier, et un bon de commande (`41171`)
    se range juste à côté de sa convention cadre (`4117`) plutôt qu'en tête des identifiants
    les plus longs.
    """
    filtres = {
        "numero": numero,
        "hubspot_deal_id": hubspot_deal_id,
        "types_contrat": types_contrat,
        "recherche": recherche,
    }
    total = db.scalar(_filtrer(select(func.count()).select_from(Etude), **filtres))
    requete = (
        _filtrer(select(Etude), **filtres)
        .order_by(*ordonner(TRIS, tri=tri, sens=sens, departage=Etude.id))
        .limit(limit)
        .offset(offset)
    )
    return db.execute(requete).scalars().all(), int(total or 0)


def obtenir(db: Session, etude_id: int) -> Etude:
    """Étude par identifiant, ou 404 explicite."""
    etude = db.get(Etude, etude_id)
    if etude is None:
        raise not_found("Étude introuvable.", etude_id=etude_id)
    return etude


def obtenir_par_numero(db: Session, numero: str) -> Etude:
    """Étude par identifiant (`3732`, `41171`), ou 404 explicite."""
    etude = db.execute(select(Etude).where(Etude.numero == numero)).scalar_one_or_none()
    if etude is None:
        raise not_found("Étude introuvable.", numero=numero)
    return etude


def chercher_par_deal(db: Session, hubspot_deal_id: str) -> Etude | None:
    """Étude d'une transaction HubSpot, ou `None` — **ne lève pas** (HUB-06).

    Une transaction sans étude est un état normal côté carte : elle doit produire un état
    vide explicite, pas une erreur. La distinction entre « pas d'étude » et « erreur » se
    fait donc ici, à la source, et non par un `except` au bord.
    """
    return db.execute(
        select(Etude).where(Etude.hubspot_deal_id == hubspot_deal_id)
    ).scalar_one_or_none()


def chercher_par_numero(db: Session, numero: str) -> Etude | None:
    """Étude portant un identifiant, ou `None` — ne lève pas."""
    return db.execute(select(Etude).where(Etude.numero == numero)).scalar_one_or_none()


# --- Transaction HubSpot ----------------------------------------------------------------


async def lire_transaction(client: HubSpotClient, hubspot_deal_id: str) -> dict[str, Any]:
    """Transaction HubSpot brute (`{"id", "properties"}`), ou 404 explicite.

    Une transaction que HubSpot ne connaît pas n'est pas une panne : sans cette traduction, le
    `404` du CRM sortirait en `502 external_service_unavailable`, et l'utilisateur chercherait
    une indisponibilité qui n'existe pas. Les autres échecs restent des `IntegrationError`.
    """
    try:
        objet = await client.transaction(hubspot_deal_id)
    except IntegrationError as erreur:
        if erreur.status == 404:
            raise not_found(
                "Cette transaction est introuvable dans HubSpot.",
                hubspot_deal_id=hubspot_deal_id,
            ) from erreur
        raise
    return objet if isinstance(objet, dict) else {}


def proprietes_transaction(objet: dict[str, Any]) -> dict[str, Any]:
    proprietes = objet.get("properties") if isinstance(objet, dict) else None
    return dict(proprietes) if isinstance(proprietes, dict) else {}


def ecarts_etude(etude: Etude, objet: dict[str, Any]) -> list[Ecart]:
    """Écarts entre une étude et l'état actuel de sa transaction (§5.1.1, MET-15)."""
    proprietes = proprietes_transaction(objet)
    return constater_ecarts(
        numero_en_base=etude.numero,
        type_en_base=etude.type_contrat,
        dealname=proprietes.get("dealname"),
        type_contrat=proprietes.get(PROPRIETE_TYPE_CONTRAT),
    )


def constats_etude(etude: Etude, objet: dict[str, Any]) -> list[incoherences.Constat]:
    """Écarts de `ecarts_etude`, prêts à consigner."""
    return [
        incoherences.Constat.depuis_ecart(ecart, etude_id=etude.id)
        for ecart in ecarts_etude(etude, objet)
    ]


def constat_doublon(
    db: Session, hubspot_deal_id: str, objet: dict[str, Any]
) -> incoherences.Constat | None:
    """Identifiant en double pour une transaction **sans étude**, ou `None`.

    Un nom ou un type non conforme n'est pas un doublon : il est refusé à la création avec son
    propre message, et ne constitue pas une incohérence entre deux transactions.
    """
    proprietes = proprietes_transaction(objet)
    try:
        identifiant = deriver_identifiant(
            proprietes.get("dealname"), proprietes.get(PROPRIETE_TYPE_CONTRAT)
        )
    except AppError:
        return None
    detenteur = chercher_par_numero(db, identifiant.numero)
    if detenteur is None or detenteur.hubspot_deal_id == hubspot_deal_id:
        return None
    return incoherences.Constat(
        nature=INCOHERENCE_IDENTIFIANT_EN_DOUBLE,
        etude_id=detenteur.id,
        details={
            "numero": identifiant.numero,
            "type_contrat": identifiant.type_contrat,
            "dealname": str(proprietes.get("dealname") or "")[:120],
            "hubspot_deal_id_detenteur": detenteur.hubspot_deal_id,
        },
    )


async def transaction_revendique(client: HubSpotClient, etude: Etude) -> bool:
    """Vrai si la transaction de l'étude **désigne toujours** son identifiant.

    Faux si elle a disparu de HubSpot, si elle a été fusionnée dans une autre (HubSpot rend
    alors la transaction survivante, sous un autre identifiant) ou si son nom et son type ne
    dérivent plus cet identifiant. Toute autre lecture ratée est levée : « je ne sais pas »
    ne libère pas une étude.
    """
    try:
        objet = await lire_transaction(client, etude.hubspot_deal_id)
    except AppError as erreur:
        if erreur.code == CODE_NOT_FOUND:
            return False
        raise
    if str(objet.get("id") or etude.hubspot_deal_id) != etude.hubspot_deal_id:
        return False
    proprietes = proprietes_transaction(objet)
    try:
        identifiant = deriver_identifiant(
            proprietes.get("dealname"), proprietes.get(PROPRIETE_TYPE_CONTRAT)
        )
    except AppError:
        return False
    return identifiant.numero == etude.numero


async def _completer_doublon(
    db: Session, client: HubSpotClient, doublon: incoherences.Constat
) -> incoherences.Constat:
    """Précise si l'étude qui détient l'identifiant est encore revendiquée par sa transaction.

    Si elle ne l'est plus, l'étude peut être rattachée à la transaction affichée
    (`services/alignement_hubspot.py`). Une lecture ratée laisse la question ouverte.
    """
    detenteur = db.get(Etude, doublon.etude_id) if doublon.etude_id is not None else None
    if detenteur is None:
        return doublon
    try:
        revendique = await transaction_revendique(client, detenteur)
    except (IntegrationError, AppError):
        return doublon
    return incoherences.Constat(
        nature=doublon.nature,
        etude_id=doublon.etude_id,
        details={**doublon.details, "detenteur_revendique": revendique},
    )


async def verifier_pour_carte(
    db: Session,
    *,
    hubspot_deal_id: str,
    etude: Etude | None,
    hubspot: HubSpotClient | None = None,
    request: Any = None,
) -> Sequence[Incoherence]:
    """Vérifie une transaction à l'ouverture de la carte et rend ses incohérences ouvertes.

    **Jamais levant.** Une consultation ne se transforme pas en écran d'erreur parce qu'une
    vérification n'a pas pu aboutir (NFR-06) : HubSpot indisponible, les incohérences déjà
    ouvertes sont rendues telles quelles, sans en ouvrir ni en lever aucune.

    Une transaction sans étude n'est relue dans HubSpot que si elle porte déjà une incohérence
    ouverte : afficher un état vide ne mérite pas un appel au CRM, lever un doublon corrigé si.
    Un doublon qui persiste fait aussi relire la transaction de l'étude détentrice, pour savoir
    si l'étude peut être rattachée à la transaction affichée.

    La relecture est bornée à `DELAI_VERIFICATION_CARTE_SECONDES` : au-delà, elle est
    abandonnée comme une indisponibilité — la carte ne doit jamais attendre HubSpot plus
    longtemps qu'elle n'attend le backend.
    """
    if etude is None and not incoherences.ouvertes_pour_transaction(db, hubspot_deal_id):
        return []

    client = hubspot or HubSpotClient()
    doublon: incoherences.Constat | None = None
    try:
        async with asyncio.timeout(DELAI_VERIFICATION_CARTE_SECONDES):
            objet = await lire_transaction(client, hubspot_deal_id)
            if etude is None:
                doublon = constat_doublon(db, hubspot_deal_id, objet)
                if doublon is not None:
                    doublon = await _completer_doublon(db, client, doublon)
    except (IntegrationError, AppError, TimeoutError) as erreur:
        logger.warning(
            "cohérence non vérifiée : transaction illisible",
            extra={
                "hubspot_deal_id": hubspot_deal_id,
                "code": getattr(erreur, "code", "timeout"),
                "service": getattr(erreur, "service", "hubspot"),
            },
        )
        return incoherences.ouvertes_pour_transaction(db, hubspot_deal_id)
    finally:
        if hubspot is None:
            await client.aclose()

    if etude is not None:
        return incoherences.synchroniser(
            db,
            hubspot_deal_id=hubspot_deal_id,
            natures_verifiees=incoherences.NATURES_ETUDE_EXISTANTE,
            constats=constats_etude(etude, objet),
            request=request,
        )
    return incoherences.synchroniser(
        db,
        hubspot_deal_id=hubspot_deal_id,
        natures_verifiees=incoherences.NATURES_SANS_ETUDE,
        constats=[] if doublon is None else [doublon],
        request=request,
    )
