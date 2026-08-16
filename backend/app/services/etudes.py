"""Études — consultation (réelle) et création/rattachement (stub §15.6).

`ARCHITECTURE.md` §1 : la **lecture** est le cœur consultable du socle et doit être réelle ;
la **création** d'une étude attend que la procédure de rattachement à sa transaction soit
tranchée (§15.6).

Quelle que soit la procédure retenue, le numéro restera **dérivé** du nom de la transaction
par `services/numero_etude.py` et jamais saisi (MET-13) : c'est la seule partie de §15.6
déjà décidée, et elle ne dépend d'aucune des options en discussion.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.auth.deps import Principal
from app.core.config import get_settings
from app.core.errors import not_found, not_implemented
from app.models import Etude

# Import nominatif et minimal : on n'importe que ce qu'on utilise, sans ré-exporter le reste
# de `numero_etude`. Une recherche « qui dérive un numéro d'étude ? » doit continuer de ne
# désigner qu'un seul module (critère d'acceptation MET-13).
from app.services.numero_etude import detecter_ecart_numero


def lien_admin(etude_id: int) -> str:
    """Lien profond vers la vue d'une étude dans l'admin (HUB-05).

    Construit à partir d'`ADMIN_BASE_URL` : la carte HubSpot n'a pas à connaître le domaine
    de l'admin, qui diffère entre dev, recette et production.
    """
    base = str(get_settings().ADMIN_BASE_URL).rstrip("/")
    return f"{base}/etudes/{etude_id}"


def _filtrer(
    requete: Select[tuple[Etude]],
    *,
    numero: str | None,
    hubspot_deal_id: str | None,
) -> Select[tuple[Etude]]:
    if numero:
        requete = requete.where(Etude.numero == numero)
    if hubspot_deal_id:
        requete = requete.where(Etude.hubspot_deal_id == hubspot_deal_id)
    return requete


def lister(
    db: Session,
    *,
    numero: str | None = None,
    hubspot_deal_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[Sequence[Etude], int]:
    """Études filtrées et total avant pagination.

    Tri par numéro décroissant : le numéro est une chaîne de 4 chiffres à zéros de tête, son
    ordre lexicographique coïncide donc avec l'ordre numérique, et les études récentes
    arrivent en tête sans colonne supplémentaire.
    """
    filtres = {"numero": numero, "hubspot_deal_id": hubspot_deal_id}
    total = db.scalar(_filtrer(select(func.count()).select_from(Etude), **filtres))
    requete = (
        _filtrer(select(Etude), **filtres)
        .order_by(Etude.numero.desc(), Etude.id.desc())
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
    """Étude par numéro à 4 chiffres, ou 404 explicite."""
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


def controler_coherence_numero(etude: Etude, dealname: str) -> str | None:
    """Numéro dérivé du `dealname` s'il diffère de celui de l'étude, sinon `None` (MET-15).

    Réel et sans effet de bord : permet à la carte et à l'admin de signaler un renommage de
    transaction sans jamais renuméroter (`services/numero_etude.py`).
    """
    return detecter_ecart_numero(numero_en_base=etude.numero, dealname=dealname)


def creer(
    db: Session,
    *,
    hubspot_deal_id: str,
    dealname: str | None = None,
    principal: Principal,
) -> Etude:
    """Crée une étude et la rattache à sa transaction HubSpot.

    TODO(Lot 1 — §15.6) : la procédure de création d'une étude et de rattachement à sa
    transaction n'est pas tranchée — création depuis l'admin, depuis la carte, ou création
    automatique à la détection d'une transaction éligible ; voir CAHIER_DES_CHARGES.md §15.
    Les trois options impliquent des déclencheurs, des permissions et une gestion des
    doublons différentes : implémenter l'une d'elles maintenant reviendrait à trancher le
    point à la place de l'association.

    Ce qui est **déjà acquis** et ne dépend pas de l'arbitrage : le numéro sera dérivé par
    `numero_etude.extraire_numero_etude(dealname)` (MET-13), un `dealname` non conforme
    fera échouer la création avec `invalid_deal_name` sans écriture partielle (MET-14), et
    la création sera journalisée (NFR-04).
    """
    raise not_implemented(
        "La création d'une étude n'est pas encore disponible : la procédure de création et "
        "de rattachement à une transaction HubSpot n'est pas arrêtée (cahier des charges "
        "§15.6).",
        exigence="§15.6",
        hubspot_deal_id=hubspot_deal_id,
    )
