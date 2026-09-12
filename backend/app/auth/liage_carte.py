"""Liage de compte depuis la carte HubSpot : corrélation par jeton à usage unique (AUTH-05).

**Le problème que ce module résout.** Le liage met en présence deux identités qui n'arrivent
jamais par le même canal :

- l'**utilisateur HubSpot**, connu des seules requêtes `hubspot.fetch()`, relayées par les
  serveurs de HubSpot et donc **sans aucun cookie** du navigateur ;
- le **membre ETIC Members**, connu de la seule session ouverte par le SSO, qui se déroule
  dans le navigateur et n'a, lui, aucune notion de HubSpot.

Aucune requête ne porte les deux. Faire dépendre le liage d'un cookie sur une requête signée
(ce que faisait `POST /carte/liaison`) donne un `401` par construction.

**Le mécanisme.** Un jeton de liage fait le pont :

1. la carte demande un jeton par une requête **signée** — c'est la signature, et elle seule,
   qui fixe le `hubspot_user_id` inscrit dedans (`hubspot_signature.py`) ;
2. le jeton voyage dans l'URL de connexion que l'utilisateur ouvre dans un onglet ;
3. `/api/v1/auth/login` le vérifie et **dépose l'identité HubSpot dans la session** du
   navigateur, où le SSO va justement établir l'identité du membre ;
4. `/api/v1/auth/callback` la **consomme** : les deux moitiés sont enfin réunies côté serveur,
   la liaison est écrite, et la clé de session est retirée — usage unique.

**Ce que le jeton n'est pas.** Ni une authentification, ni une autorisation : il ne transporte
qu'un identifiant HubSpot déjà authentifié par la signature v3. Il est signé (`itsdangerous`,
même secret que la session) pour qu'une valeur forgée dans la barre d'adresse soit rejetée, et
sa durée de vie est courte : c'est le temps d'un aller-retour SSO, pas une session.
"""

from __future__ import annotations

import logging
from typing import Final

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.core.config import get_settings
from app.core.errors import invalid_request

logger = logging.getLogger(__name__)

#: Sel de signature du jeton de liage. Distinct de celui du cookie de session : un jeton de
#: liage ne doit jamais pouvoir être lu — ni fabriqué — comme un cookie, ni l'inverse.
SEL_LIAGE: Final = "eticdocs.liage-carte"

#: Durée de vie du jeton : le temps d'ouvrir un onglet et de dérouler le SSO. Au-delà,
#: l'utilisateur relance le liage depuis la carte — la carte en émet un nouveau à chaque
#: affichage de l'écran de liage.
DUREE_JETON_SECONDES: Final = 900

MESSAGE_JETON_INVALIDE: Final = (
    "Le lien de connexion n'est plus valide. Retournez sur la fiche HubSpot et relancez le "
    "liage de compte."
)


def _serialiseur() -> URLSafeTimedSerializer:
    """Sérialiseur signé avec le secret de session (`SESSION_SECRET`).

    Réutiliser ce secret est délibéré : c'est déjà lui qui protège la session dans laquelle
    l'identité déposée par ce jeton finira. Lui donner un second secret ajouterait une
    variable d'environnement à gérer sans rien renforcer.
    """
    secret = get_settings().SESSION_SECRET
    if not secret:
        # Cas normalement impossible : `check_startup_configuration` refuse le démarrage
        # (NFR-02). On échoue bruyamment plutôt que de signer avec une valeur vide.
        raise RuntimeError(
            "SESSION_SECRET absent : le jeton de liage de la carte ne peut pas être signé "
            "(AUTH-05)."
        )
    return URLSafeTimedSerializer(secret, salt=SEL_LIAGE)


def emettre_jeton(hubspot_user_id: str) -> str:
    """Jeton signé portant l'identité HubSpot d'une requête **déjà vérifiée** (AUTH-03).

    L'appelant est responsable d'avoir vérifié la signature : ce module ne fait que sceller
    la valeur qu'on lui donne.
    """
    return _serialiseur().dumps({"hubspot_user_id": hubspot_user_id})


def lire_jeton(jeton: str) -> str:
    """`hubspot_user_id` d'un jeton valide et non expiré, sinon `400 invalid_request`.

    Aucun repli : un jeton absent, forgé, tronqué ou périmé ne donne pas une identité
    « probable », il donne une erreur. L'utilisateur relance le liage depuis la carte, où
    l'identité HubSpot est de nouveau établie par la signature.
    """
    try:
        charge = _serialiseur().loads(jeton, max_age=DUREE_JETON_SECONDES)
    except SignatureExpired:
        raise invalid_request(MESSAGE_JETON_INVALIDE, raison="jeton_liage_expire") from None
    except BadSignature:
        logger.warning(
            "jeton de liage de carte rejeté", extra={"service": "hubspot", "raison": "signature"}
        )
        raise invalid_request(MESSAGE_JETON_INVALIDE, raison="jeton_liage_invalide") from None

    hubspot_user_id = charge.get("hubspot_user_id") if isinstance(charge, dict) else None
    if not isinstance(hubspot_user_id, str) or not hubspot_user_id:
        raise invalid_request(MESSAGE_JETON_INVALIDE, raison="jeton_liage_illisible")
    return hubspot_user_id


def url_liage(jeton: str) -> str:
    """URL de connexion à ouvrir dans un onglet, jeton compris.

    Construite depuis `ADMIN_BASE_URL` : la carte ne concatène aucune URL d'authentification
    elle-même (`hubspot-card/src/app/cards/config.ts` ne connaît que l'entrée `/auth/login`).
    """
    base = str(get_settings().ADMIN_BASE_URL).rstrip("/")
    return f"{base}/api/v1/auth/login?liage={jeton}"
