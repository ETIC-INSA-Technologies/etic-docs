"""Liage de compte depuis la carte HubSpot — orchestration de service (AUTH-05).

Ce module ne réimplémente rien : la logique de liaison vit dans `auth/liaison.py` (AUTH-04 à
AUTH-06), la vérification de signature dans `auth/hubspot_signature.py` (AUTH-03) et le jeton
de corrélation dans `auth/liage_carte.py`. Il existe pour tenir **l'ordre** des deux moitiés
du liage, qui n'arrivent pas par le même canal :

- **qui est l'utilisateur HubSpot** — lu dans une requête *signée* (AUTH-03), jamais dans un
  corps ni dans une session : accepter une valeur fournie par le client permettrait à un
  membre authentifié de s'approprier l'identité HubSpot d'un autre ;
- **quel membre ETIC Members** — établi par le SSO, dans le navigateur, à un autre moment.

Le jeton de liage est le seul lien entre les deux (voir `auth/liage_carte.py`).
"""

from __future__ import annotations

import logging
import re
from typing import Final

from sqlalchemy.orm import Session
from starlette.requests import Request

from app.auth import liage_carte
from app.auth.etic_members import SERVICE as SERVICE_ETIC_MEMBERS
from app.auth.etic_members import EticMembersClient
from app.auth.hubspot_signature import extraire_identite_hubspot, verifier_requete_carte
from app.auth.liaison import lier_par_sso
from app.auth.session import consommer_liage, memoriser_liage
from app.integrations.base import IntegrationError
from app.models import LiaisonCompte

logger = logging.getLogger(__name__)

#: Forme d'un identifiant d'**utilisateur** HubSpot (le `userId` des requêtes signées) : des
#: chiffres, et rien d'autre — ETIC Members refuse tout le reste en `422` (§3.10).
_IDENTIFIANT_UTILISATEUR_HUBSPOT: Final = re.compile(r"[0-9]+")


async def demarrer_liage(request: Request) -> str:
    """URL de connexion à ouvrir pour lier le compte courant (AUTH-05).

    Premier temps du liage : la signature est vérifiée **avant tout traitement** (AUTH-03,
    NFR-01), l'identité HubSpot en est déduite, et elle seule est scellée dans le jeton. Rien
    n'est écrit en base ici — un liage qui n'aboutit pas ne doit laisser aucune trace.
    """
    await verifier_requete_carte(request)
    identite = extraire_identite_hubspot(request)

    return liage_carte.url_liage(liage_carte.emettre_jeton(identite.hubspot_user_id))


def memoriser_liage_demande(request: Request, jeton: str) -> None:
    """Deuxième temps : le navigateur ouvre `/auth/login?liage=…` (AUTH-05).

    Le jeton est vérifié ici, avant la redirection vers ETIC Members : mieux vaut refuser un
    lien périmé tout de suite qu'après un aller-retour SSO complet.
    """
    memoriser_liage(request, liage_carte.lire_jeton(jeton))


def finaliser_liage(db: Session, *, request: Request, membre_id: str) -> LiaisonCompte | None:
    """Troisième temps : la session vient d'être ouverte, le liage est écrit (AUTH-05).

    Retourne `None` quand le SSO n'a pas été lancé depuis la carte — connexion normale à
    l'admin, qui ne doit évidemment lier aucun compte.

    L'idempotence, les conflits d'association et la journalisation `compte.liage` (NFR-04)
    sont délégués à `auth/liaison.py`. Après succès, les requêtes signées suivantes du même
    `hubspot_user_id` sont attribuées au membre sans nouvelle interaction (AUTH-05).
    """
    hubspot_user_id = consommer_liage(request)
    if hubspot_user_id is None:
        return None

    liaison = lier_par_sso(
        db,
        hubspot_user_id=hubspot_user_id,
        membre_id=membre_id,
        request=request,
    )
    logger.info("liage de carte finalisé au retour du SSO", extra={"membre_id": membre_id})
    return liaison


async def inscrire_liage_chez_etic_members(
    *, access_token: str, hubspot_user_id: str, membre_id: str
) -> None:
    """Quatrième temps : inscrire `hubspot_id` sur la fiche du membre (`PATCH /me`, §3.10).

    Sans cette écriture, l'annuaire d'ETIC Members n'apprend jamais le lien, et le rapprochement
    par `hubspot_id` (`auth/liaison.py`) ne trouve que les fiches saisies à la main — d'où le
    repli par e-mail et son scope `eticmembers.directory.contact`.

    **Au mieux, jamais bloquant** : la liaison locale est déjà écrite et reste valable. Chaque
    refus est journalisé pour qu'un administrateur tranche — `409` (le membre porte déjà une
    autre valeur, ou un autre membre porte celle-ci), `403` (scope
    `eticmembers.directory.link` absent, compte fonctionnel, membre désactivé), `422` (format :
    un défaut d'ETIC Docs), `401` (jeton du membre révoqué entre-temps : déconnexion d'ETIC
    Members ou SSO désactivé sur l'application). Le jeton du membre n'est ni journalisé ni
    conservé.
    """
    if not _IDENTIFIANT_UTILISATEUR_HUBSPOT.fullmatch(hubspot_user_id):
        logger.warning(
            "identifiant HubSpot non numérique : non inscrit chez ETIC Members",
            extra={"service": SERVICE_ETIC_MEMBERS, "membre_id": membre_id},
        )
        return

    try:
        await EticMembersClient().inscrire_hubspot_id(access_token, hubspot_user_id)
    except IntegrationError as exc:
        champs = {
            "service": SERVICE_ETIC_MEMBERS,
            "membre_id": membre_id,
            "statut_amont": exc.status,
            "code_amont": exc.code,
        }
        if exc.status == 409:
            logger.warning(
                "liage HubSpot refusé par ETIC Members : conflit d'identifiant",
                extra={**champs, "raison": exc.details.get("reason")},
            )
        elif exc.status == 403:
            logger.warning(
                "liage HubSpot refusé par ETIC Members : scope eticmembers.directory.link absent, "
                "compte fonctionnel, membre désactivé ou application révoquée",
                extra=champs,
            )
        elif exc.status == 401:
            # Le jeton sort tout juste de l'échange : un 401 dit qu'il a été révoqué entre-temps
            # (déconnexion d'ETIC Members, SSO désactivé) — ou, plus rarement, que les
            # identifiants d'application sont refusés. Le code amont le dit dans le log.
            logger.warning(
                "liage HubSpot refusé par ETIC Members : jeton du membre refusé",
                extra=champs,
            )
        else:
            logger.error("inscription du liage HubSpot chez ETIC Members impossible", extra=champs)
        return

    logger.info(
        "identifiant HubSpot inscrit chez ETIC Members",
        extra={"service": SERVICE_ETIC_MEMBERS, "membre_id": membre_id},
    )
