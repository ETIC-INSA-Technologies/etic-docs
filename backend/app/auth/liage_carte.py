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
   qui fixe le `hubspot_user_id`. Une ligne `jetons_liage` l'enregistre, avec l'e-mail HubSpot
   de la même requête ; le jeton, lui, ne porte qu'un nonce ;
2. le jeton voyage dans l'URL de connexion que l'utilisateur ouvre dans un onglet ;
3. `/api/v1/auth/login` le vérifie et **réclame** sa ligne — usage unique, garanti par la
   base — puis dépose la seule référence de cette ligne dans la session du navigateur, où le
   SSO va justement établir l'identité du membre ;
4. `/api/v1/auth/callback` ouvre la session et affiche une **page de confirmation** : identité
   HubSpot à lier (e-mail et identifiant, relus dans la ligne), compte ETIC Members connecté,
   boutons « Lier » et « Annuler » ;
5. seul `POST /api/v1/auth/liage/confirmer` écrit la liaison (et l'inscrit chez ETIC Members).
   La ligne est supprimée à ce moment-là, comme à l'annulation ou à l'abandon.

**Pourquoi une confirmation.** Le jeton est un porteur : quiconque l'ouvre lie l'identité
HubSpot qu'il désigne au compte ETIC Members **de celui qui l'ouvre**. Sans confirmation, un
utilisateur HubSpot qui transmettait son lien à un gestionnaire déjà connecté à ETIC Members
obtenait, en un clic de celui-ci, d'agir depuis la carte avec ses droits — et `PATCH /me`
inscrivait son `hubspot_id` sur la fiche de la victime. La page de confirmation dit ce qui va
être lié, et à quel compte, avant que rien ne soit écrit : d'où l'e-mail HubSpot, qu'on
reconnaît, là où un identifiant numérique ne dit rien à personne.

**Pourquoi en base.** L'usage unique tenait dans un registre en mémoire du processus : perdu à
chaque redémarrage, propre à chaque worker. La réclamation est maintenant un `UPDATE`
conditionnel (`consomme_at IS NULL`), que la base n'accorde qu'une fois, et le nonce est
`UNIQUE` — même principe que les codes SSO d'ETIC Members (`sso_authorization_codes`).

**Ce qui ne sort jamais de la base.** L'e-mail HubSpot : ni dans le lien, ni dans le cookie, ni
dans un journal. Il est effacé avec la ligne — à la confirmation, à l'annulation, à l'abandon, ou
par la purge des lignes échues, faite à chaque écriture sur la table (aucune tâche planifiée).

**Ce que le jeton n'est pas.** Ni une authentification, ni une autorisation : il ne désigne
qu'une ligne créée par une requête déjà authentifiée par la signature v3. Il est signé
(`itsdangerous`, même secret que la session) pour qu'une valeur forgée dans la barre d'adresse
soit rejetée sans même interroger la base, et sa durée de vie est courte : le temps d'ouvrir
l'onglet, pas une session.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Final

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.errors import AppError, invalid_request
from app.models.jeton_liage import JetonLiage

from .session import DUREE_LIAGE_EN_ATTENTE_SECONDES

logger = logging.getLogger(__name__)

#: Sel de signature du jeton de liage. Distinct de celui du cookie de session : un jeton de
#: liage ne doit jamais pouvoir être lu — ni fabriqué — comme un cookie, ni l'inverse.
SEL_LIAGE: Final = "eticdocs.liage-carte"

#: Durée de vie du jeton : le temps d'ouvrir l'onglet — il est réclamé dès `/auth/login`,
#: avant le SSO. Au-delà, l'utilisateur relance le liage depuis la carte, qui en émet un
#: nouveau à chaque demande.
DUREE_JETON_SECONDES: Final = 5 * 60

#: Entropie du nonce du jeton (128 bits) : c'est lui qui désigne la ligne `jetons_liage`.
OCTETS_NONCE: Final = 16

#: Longueur maximale d'une adresse e-mail (RFC 5321). Au-delà, la valeur n'est pas une adresse :
#: elle n'est pas gardée, et la page de confirmation affiche l'identifiant seul.
LONGUEUR_MAX_EMAIL: Final = 320

#: Raison d'un jeton authentique mais échu — la seule qui déclenche une purge.
RAISON_JETON_EXPIRE: Final = "jeton_liage_expire"

MESSAGE_JETON_INVALIDE: Final = (
    "Le lien de connexion n'est plus valide. Retournez sur la fiche HubSpot et relancez le "
    "liage de compte."
)


@dataclass(frozen=True)
class DemandeLiage:
    """Liage en attente de confirmation, relu dans sa ligne `jetons_liage`."""

    hubspot_user_id: str
    #: `None` si HubSpot ne l'a pas transmis. Hors `repr` : un `repr` finit dans une trace.
    email_hubspot: str | None = field(default=None, repr=False)


def _maintenant() -> datetime:
    """Horloge du module, dérivée de `time.time()` — celle que lit `itsdangerous`.

    Une seule horloge pour la signature et pour la base : avancer l'une avance l'autre, et un
    jeton ne peut pas être échu pour l'une et valable pour l'autre.
    """
    return datetime.fromtimestamp(time.time(), UTC)


def _empreinte(nonce: str) -> str:
    return hashlib.sha256(nonce.encode("utf-8")).hexdigest()


def _serialiseur() -> URLSafeTimedSerializer:
    """Sérialiseur signé avec le secret de session (`SESSION_SECRET`).

    Réutiliser ce secret est délibéré : c'est déjà lui qui protège la session dans laquelle
    la référence déposée par ce jeton finira. Lui donner un second secret ajouterait une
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


def purger_echus(db: Session, maintenant: datetime | None = None) -> None:
    """Supprime les lignes échues — et, avec elles, les e-mails qu'elles gardaient.

    Appelée au début de chaque écriture sur `jetons_liage` : la table ne contient que des
    liages de quelques minutes, une tâche planifiée n'apporterait rien.
    """
    db.execute(
        delete(JetonLiage)
        .where(JetonLiage.expire_at <= (maintenant or _maintenant()))
        .execution_options(synchronize_session=False)
    )


def emettre_jeton(hubspot_user_id: str, email_hubspot: str | None = None) -> str:
    """Jeton signé désignant l'identité HubSpot d'une requête **déjà vérifiée** (AUTH-03).

    L'appelant est responsable d'avoir vérifié la signature : ce module ne fait qu'enregistrer
    la valeur qu'on lui donne. La ligne est validée **dans sa propre transaction**, comme les
    sessions (`session.py`) : le lien rendu à la carte doit désigner une ligne qui existe.
    """
    nonce = secrets.token_urlsafe(OCTETS_NONCE)
    email = (email_hubspot or "").strip() or None
    if email is not None and len(email) > LONGUEUR_MAX_EMAIL:
        email = None
    maintenant = _maintenant()
    with SessionLocal.begin() as db:
        purger_echus(db, maintenant)
        db.add(
            JetonLiage(
                nonce_hash=_empreinte(nonce),
                hubspot_user_id=hubspot_user_id,
                email_hubspot=email,
                expire_at=maintenant + timedelta(seconds=DUREE_JETON_SECONDES),
            )
        )
    return _serialiseur().dumps({"nonce": nonce})


def _lire_nonce(jeton: str) -> str:
    """Nonce d'un jeton authentique et non échu ; sinon `400 invalid_request`."""
    try:
        charge = _serialiseur().loads(jeton, max_age=DUREE_JETON_SECONDES)
    except SignatureExpired:
        raise invalid_request(MESSAGE_JETON_INVALIDE, raison=RAISON_JETON_EXPIRE) from None
    except BadSignature:
        logger.warning(
            "jeton de liage de carte rejeté", extra={"service": "hubspot", "raison": "signature"}
        )
        raise invalid_request(MESSAGE_JETON_INVALIDE, raison="jeton_liage_invalide") from None

    nonce = charge.get("nonce") if isinstance(charge, dict) else None
    if not isinstance(nonce, str) or not nonce:
        raise invalid_request(MESSAGE_JETON_INVALIDE, raison="jeton_liage_illisible")
    return nonce


def reclamer(db: Session, nonce: str) -> int | None:
    """Réclame la ligne du `nonce` dans la transaction de `db` ; rend son `id`, ou `None`.

    **Le seul point qui fait l'usage unique**, et c'est la base qui tranche : un `UPDATE`
    conditionnel (`consomme_at IS NULL`, ligne non échue) qu'une seule transaction voit aboutir
    — les autres, quel que soit leur processus, y lisent `rowcount == 0`. Rien n'est vérifié
    en Python avant : une lecture préalable serait déjà périmée au moment d'écrire.

    L'échéance est reportée : la ligne vit désormais le temps du SSO et de la confirmation.
    """
    maintenant = _maintenant()
    empreinte = _empreinte(nonce)
    resultat = db.execute(
        update(JetonLiage)
        .where(
            JetonLiage.nonce_hash == empreinte,
            JetonLiage.consomme_at.is_(None),
            JetonLiage.expire_at > maintenant,
        )
        .values(
            consomme_at=maintenant,
            expire_at=maintenant + timedelta(seconds=DUREE_LIAGE_EN_ATTENTE_SECONDES),
        )
        .execution_options(synchronize_session=False)
    )
    if resultat.rowcount != 1:
        return None
    return db.scalar(select(JetonLiage.id).where(JetonLiage.nonce_hash == empreinte))


def consommer_jeton(jeton: str) -> int:
    """Vérifie **et réclame** le jeton : rend l'`id` de sa ligne, sinon `400 invalid_request`.

    **Usage unique, garanti par la base** (`reclamer`) : un jeton déjà présenté est refusé,
    même dans sa fenêtre de validité, même sur un autre worker, même après un redémarrage. Un
    lien ouvert une fois — dans le bon navigateur ou ailleurs — ne sert plus.

    Aucun repli : un jeton absent, forgé, tronqué, périmé ou rejoué ne donne pas une identité
    « probable », il donne une erreur. L'utilisateur relance le liage depuis la carte, où
    l'identité HubSpot est de nouveau établie par la signature.
    """
    try:
        nonce = _lire_nonce(jeton)
    except AppError as erreur:
        if erreur.details.get("raison") == RAISON_JETON_EXPIRE:
            # Un jeton authentique mais échu laisse une ligne échue : c'est une écriture sur
            # la table, donc l'occasion de purger. Un jeton forgé, lui, n'y touche pas.
            with SessionLocal.begin() as db:
                purger_echus(db)
        raise

    with SessionLocal.begin() as db:
        purger_echus(db)
        jeton_id = reclamer(db, nonce)

    if jeton_id is None:
        # Ligne déjà réclamée, ou déjà supprimée après confirmation ou annulation : la
        # signature étant valable, elle a existé et a servi.
        logger.warning(
            "jeton de liage de carte rejoué", extra={"service": "hubspot", "raison": "rejeu"}
        )
        raise invalid_request(MESSAGE_JETON_INVALIDE, raison="jeton_liage_deja_utilise")
    return jeton_id


def demande_en_attente(jeton_id: int) -> DemandeLiage | None:
    """Liage réclamé et non échu désigné par `jeton_id`, ou `None` — lecture seule."""
    with SessionLocal() as db:
        ligne = db.scalar(
            select(JetonLiage).where(
                JetonLiage.id == jeton_id,
                JetonLiage.consomme_at.is_not(None),
                JetonLiage.expire_at > _maintenant(),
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
    supprimer la ligne, et elle seule reçoit la demande.
    """
    with SessionLocal.begin() as db:
        purger_echus(db)
        ligne = db.scalar(
            select(JetonLiage).where(JetonLiage.id == jeton_id, JetonLiage.consomme_at.is_not(None))
        )
        if ligne is None:
            return None
        demande = DemandeLiage(
            hubspot_user_id=ligne.hubspot_user_id, email_hubspot=ligne.email_hubspot
        )
        supprimees = db.execute(
            delete(JetonLiage)
            .where(JetonLiage.id == jeton_id)
            .execution_options(synchronize_session=False)
        ).rowcount
    return demande if supprimees == 1 else None


def url_liage(jeton: str) -> str:
    """URL de connexion à ouvrir dans un onglet, jeton compris.

    Construite depuis `ADMIN_BASE_URL` : la carte ne concatène aucune URL d'authentification
    elle-même (`hubspot-card/src/app/cards/config.ts` ne connaît que l'entrée `/auth/login`).
    """
    base = str(get_settings().ADMIN_BASE_URL).rstrip("/")
    return f"{base}/api/v1/auth/login?liage={jeton}"
