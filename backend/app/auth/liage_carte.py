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

1. une requête **signée** de la carte arrive sans liaison : la garde de la carte émet un jeton
   et renvoie le lien qui le porte avec son refus `account_link_required` (`auth/deps.py`).
   C'est la signature, et elle seule, qui fixe le `hubspot_user_id`. Une ligne `jetons_liage`
   l'enregistre, avec l'e-mail HubSpot de la même requête ; le lien ne porte qu'un jeton aléatoire ;
2. le jeton voyage dans l'URL de liage (`/api/v1/auth/liage?jeton=…`) que l'utilisateur ouvre
   dans un onglet ;
3. cette route le vérifie et **réclame** sa ligne — usage unique, garanti par la base — puis
   dépose la seule référence de cette ligne dans le cookie de session du navigateur, et renvoie
   vers la connexion (`/api/v1/auth/login?suivant=/api/v1/auth/liage/confirmation`), où le SSO
   va justement établir l'identité du membre ;
4. au retour du SSO, `/api/v1/auth/liage/confirmation` affiche une **page de confirmation** :
   identité HubSpot à lier (e-mail et identifiant, relus dans la ligne), compte ETIC Members
   connecté, boutons « Lier » et « Annuler » ;
5. seul `POST /api/v1/auth/liage/confirmer` écrit la liaison (et l'inscrit chez ETIC Members).
   La ligne est supprimée à ce moment-là, comme à l'annulation ou à l'abandon.

**Pourquoi une confirmation.** Le jeton est un porteur : quiconque l'ouvre lie l'identité
HubSpot qu'il désigne au compte ETIC Members **de celui qui l'ouvre**. Sans confirmation, un
utilisateur HubSpot qui transmettait son lien à un gestionnaire déjà connecté à ETIC Members
obtenait, en un clic de celui-ci, d'agir depuis la carte avec ses droits — et `PATCH /me`
inscrivait son `hubspot_id` sur la fiche de la victime. La page de confirmation dit ce qui va
être lié, et à quel compte, avant que rien ne soit écrit : d'où l'e-mail HubSpot, qu'on
reconnaît, là où un identifiant numérique ne dit rien à personne.

**Pourquoi en base.** L'usage unique doit survivre à un redémarrage et valoir pour tous les
workers : la réclamation est un `UPDATE` conditionnel (`consomme_at IS NULL`), que la base
n'accorde qu'une fois, et l'empreinte du jeton est `UNIQUE` — même principe que les codes SSO
d'ETIC Members (`sso_authorization_codes`). La mécanique est partagée avec le lien de dépôt
du phasage : `auth/jeton_usage_unique.py`.

**Ce qui ne sort jamais de la base.** L'e-mail HubSpot : ni dans le lien, ni dans le cookie, ni
dans un journal. Il est effacé avec la ligne — à la confirmation, à l'annulation, à l'abandon, ou
par la purge des lignes échues, faite à chaque écriture sur la table (aucune tâche planifiée).

**Ce que le jeton n'est pas.** Ni une authentification, ni une autorisation : il ne désigne
qu'une ligne créée par une requête déjà authentifiée par la signature v3. C'est un aléa brut
dont seule l'empreinte est en base, et sa durée de vie est courte : le temps d'ouvrir
l'onglet, pas une session.

**Il voyage en query string**, et non dans un fragment comme le jeton de dépôt : il est lu par
le backend (`/api/v1/auth/liage`), à qui un fragment n'arriverait jamais. Les journaux du
backend masquent les valeurs de query string (`core/logging.py`), et le jeton est réclamé dès
cette première requête : relu dans un journal d'accès, il ne sert plus.
"""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field
from typing import Any, Final
from urllib.parse import urlencode

from etic_auth.session import DUREE_FLUX_SSO
from sqlalchemy import delete, select
from starlette.requests import Request

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.errors import invalid_request
from app.core.nombres import est_un_entier
from app.models.jeton_liage import JetonLiage

from . import jeton_usage_unique
from .jeton_usage_unique import JetonUsageUnique

#: Durée de vie du jeton : le temps d'ouvrir l'onglet — il est réclamé dès
#: `/api/v1/auth/liage`, avant le SSO. Au-delà, l'utilisateur relance le liage depuis la carte,
#: qui en émet un nouveau à chaque demande.
DUREE_JETON_SECONDES: Final = 5 * 60

#: Durée de vie d'un liage en attente dans le cookie : l'aller-retour SSO (celle du `state`
#: d'`etic_auth`, 10 min) puis la lecture de la page de confirmation. Au-delà, il est ignoré et
#: l'utilisateur relance le liage depuis la carte.
DUREE_LIAGE_EN_ATTENTE_SECONDES: Final = int(DUREE_FLUX_SSO.total_seconds())

#: Avance admise du début d'un liage sur l'horloge murale : celle-ci recule quand le système la
#: resynchronise (NTP, VM), et le début, à la seconde près, paraît alors dans le futur.
TOLERANCE_HORLOGE_SECONDES: Final = 5

#: Chemins du liage (`api/v1/auth.py`) : entrée depuis la carte, puis page de confirmation, où
#: la connexion renvoie (`suivant`).
CHEMIN_LIAGE: Final = "/api/v1/auth/liage"
CHEMIN_CONFIRMATION: Final = "/api/v1/auth/liage/confirmation"

#: Clé du cookie de session qui porte le liage en attente : référence de la ligne
#: `jetons_liage` réclamée, horodatage, jeton de confirmation — **jamais** l'identité HubSpot ni
#: son e-mail, qui restent en base. Le cookie est celui d'`etic_auth`, signé et non chiffré ; la
#: bibliothèque n'y emploie que ses propres clés (`session_id`, `sso_*`).
CLE_LIAGE: Final = "liage_carte"

#: Entropie du jeton de confirmation du liage (anti-CSRF du formulaire « Lier »).
OCTETS_CONFIRMATION_LIAGE: Final = 32

#: Longueur maximale d'une adresse e-mail (RFC 5321). Au-delà, la valeur n'est pas une adresse :
#: elle n'est pas gardée, et la page de confirmation affiche l'identifiant seul.
LONGUEUR_MAX_EMAIL: Final = 320

MESSAGE_JETON_INVALIDE: Final = (
    "Le lien de connexion n'est plus valide. Retournez sur la fiche HubSpot et relancez le "
    "liage de compte."
)

JETONS: Final = JetonUsageUnique(
    modele=JetonLiage,
    duree_secondes=DUREE_JETON_SECONDES,
    prefixe_raison="jeton_liage",
    message=MESSAGE_JETON_INVALIDE,
    erreur=invalid_request,
    libelle="jeton de liage de carte",
)


@dataclass(frozen=True)
class DemandeLiage:
    """Liage en attente de confirmation, relu dans sa ligne `jetons_liage`."""

    hubspot_user_id: str
    #: `None` si HubSpot ne l'a pas transmis. Hors `repr` : un `repr` finit dans une trace.
    email_hubspot: str | None = field(default=None, repr=False)


def emettre_jeton(hubspot_user_id: str, email_hubspot: str | None = None) -> str:
    """Jeton désignant l'identité HubSpot d'une requête **déjà vérifiée** (AUTH-03)."""
    email = (email_hubspot or "").strip() or None
    if email is not None and len(email) > LONGUEUR_MAX_EMAIL:
        email = None
    return JETONS.emettre(hubspot_user_id=hubspot_user_id, email_hubspot=email)


def consommer_jeton(jeton: str) -> int:
    """Vérifie **et réclame** le jeton : rend l'`id` de sa ligne, sinon `400 invalid_request`.

    **Usage unique, garanti par la base** : un jeton déjà présenté est refusé, même dans sa
    fenêtre de validité, même sur un autre worker, même après un redémarrage. Un lien ouvert
    une fois — dans le bon navigateur ou ailleurs — ne sert plus. L'échéance de la ligne est
    reportée : elle vit désormais le temps du SSO et de la confirmation.
    """
    ligne = JETONS.consommer(
        jeton, JetonLiage.id, prolonger_secondes=DUREE_LIAGE_EN_ATTENTE_SECONDES
    )
    return int(ligne.id)


def demande_en_attente(jeton_id: int) -> DemandeLiage | None:
    """Liage réclamé et non échu désigné par `jeton_id`, ou `None` — lecture seule."""
    with SessionLocal() as db:
        ligne = db.scalar(
            select(JetonLiage).where(
                JetonLiage.id == jeton_id,
                JetonLiage.consomme_at.is_not(None),
                JetonLiage.expire_at > jeton_usage_unique.instant(),
            )
        )
    if ligne is None:
        return None
    return DemandeLiage(hubspot_user_id=ligne.hubspot_user_id, email_hubspot=ligne.email_hubspot)


def clore(jeton_id: int) -> DemandeLiage | None:
    """Supprime la ligne `jeton_id` — l'e-mail avec elle ; rend la demande si elle valait encore.

    **Consommation définitive** : confirmation, annulation ou abandon. Validée dans sa propre
    transaction : un liage refusé ensuite (conflit d'association) reste consommé, et l'e-mail
    effacé. Deux clôtures concurrentes se départagent sur le `DELETE` : une seule le voit
    supprimer la ligne, et elle seule reçoit la demande. Une ligne jamais réclamée
    (`consomme_at IS NULL`) n'est pas touchée : seul son jeton, présenté à `/auth/liage`, la
    fait entrer dans ce cycle.
    """
    with SessionLocal.begin() as db:
        JETONS.purger(db)
        supprimee = db.execute(
            delete(JetonLiage)
            .where(JetonLiage.id == jeton_id, JetonLiage.consomme_at.is_not(None))
            .returning(JetonLiage.hubspot_user_id, JetonLiage.email_hubspot)
            .execution_options(synchronize_session=False)
        ).one_or_none()
    if supprimee is None:
        return None
    return DemandeLiage(
        hubspot_user_id=supprimee.hubspot_user_id, email_hubspot=supprimee.email_hubspot
    )


def url_liage(jeton: str) -> str:
    """URL de liage à ouvrir dans un onglet, jeton compris.

    Construite depuis `ADMIN_BASE_URL` : la carte ne concatène aucune URL d'authentification
    elle-même (`hubspot-card/src/app/cards/config.ts`).
    """
    base = str(get_settings().ADMIN_BASE_URL).rstrip("/")
    return f"{base}{CHEMIN_LIAGE}?{urlencode({'jeton': jeton})}"


# --------------------------------------------------------------------------------------
# Liage en attente, dans le cookie de session du navigateur
# --------------------------------------------------------------------------------------


def _maintenant() -> float:
    """Heure murale du liage en attente, en secondes : `time.time()`, l'horloge que lit
    `itsdangerous` pour le cookie qui le porte — pas `core/horloge.maintenant`."""
    return time.time()


def memoriser(request: Request, jeton_id: int) -> None:
    """Dépose la référence du liage réclamé dans le cookie, le temps du SSO.

    Écrase une tentative précédente : un seul liage est en cours à la fois dans un navigateur
    donné — l'appelant a déjà clos la précédente (`services/liaisons_compte.abandonner_liage`).
    """
    request.session[CLE_LIAGE] = {"jeton_id": jeton_id, "debut": int(_maintenant())}


def oublier(request: Request) -> int | None:
    """Retire le liage en cours du cookie ; rend la référence de sa ligne, s'il y en avait une.

    Le cookie seulement : la ligne `jetons_liage` — et l'e-mail qu'elle garde — se supprime
    par `services/liaisons_compte.abandonner_liage`, que les routes appellent.
    """
    liage = request.session.pop(CLE_LIAGE, None)
    jeton_id = liage.get("jeton_id") if isinstance(liage, dict) else None
    return jeton_id if est_un_entier(jeton_id) else None


def _en_attente(request: Request) -> dict[str, Any] | None:
    """Liage en cours, s'il est bien formé et non échu ; sinon `None`.

    Le cookie n'est pas touché : l'appelant abandonne le liage, ligne comprise
    (`services/liaisons_compte.abandonner_liage`) — vider le cookie ici perdrait la référence de
    la ligne, et l'e-mail HubSpot attendrait sa purge.
    """
    liage = request.session.get(CLE_LIAGE)
    if (
        not isinstance(liage, dict)
        or not isinstance(liage.get("jeton_id"), int)
        or not isinstance(liage.get("debut"), int)
    ):
        return None
    age = _maintenant() - liage["debut"]
    if not -TOLERANCE_HORLOGE_SECONDES <= age <= DUREE_LIAGE_EN_ATTENTE_SECONDES:
        return None
    return liage


def preparer_confirmation(request: Request) -> tuple[int, str] | None:
    """`(jeton_id, jeton_de_confirmation)` du liage en cours, ou `None` s'il n'y en a pas ou
    plus.

    Le jeton de confirmation est l'anti-CSRF du formulaire « Lier » : aléatoire, mémorisé dans
    le cookie, vérifié en temps constant (`confirmer`). Il s'ajoute à `SameSite=Lax` et au
    contrôle d'origine des écritures, qui empêchent déjà un formulaire d'un autre site
    d'emporter le cookie.
    """
    liage = _en_attente(request)
    if liage is None:
        return None
    jeton = secrets.token_urlsafe(OCTETS_CONFIRMATION_LIAGE)
    request.session[CLE_LIAGE] = {**liage, "confirmation": jeton, "confirme": False}
    return int(liage["jeton_id"]), jeton


def confirmer(request: Request, jeton: str | None) -> bool:
    """Enregistre la confirmation explicite du liage en cours ; `False` si elle est invalide.

    Un jeton absent, faux ou présenté sans page de confirmation préalable doit **abandonner**
    le liage — il ne se retente pas avec un autre jeton : c'est à l'appelant de le faire,
    ligne comprise (`services/liaisons_compte.confirmer_liage`).
    """
    liage = _en_attente(request)
    attendu = liage.get("confirmation") if liage else None
    if not liage or not attendu or not jeton or not secrets.compare_digest(str(attendu), jeton):
        return False
    request.session[CLE_LIAGE] = {**liage, "confirme": True}
    return True


def consommer_confirme(request: Request) -> int | None:
    """Retire du cookie et rend la référence d'un liage **confirmé**, ou `None`.

    **Usage unique** : un liage confirmé quitte le cookie, que la liaison aboutisse ou non. Un
    liage non confirmé (`confirmer`) ou échu ne rend rien et reste à abandonner par l'appelant.
    Un échec (conflit d'association) se rejoue depuis la carte, qui émettra un nouveau jeton.
    """
    liage = _en_attente(request)
    if liage is None or liage.get("confirme") is not True:
        return None
    oublier(request)
    return int(liage["jeton_id"])
