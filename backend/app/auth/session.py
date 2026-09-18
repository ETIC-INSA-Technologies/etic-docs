"""Session du satellite (AUTH-01).

Deux étages, qui ne se confondent pas :

- le **cookie** `eticdocs_session` (`SessionMiddleware` Starlette monté par `main.py`,
  `httponly=True`, `same_site="lax"`, `https_only` hors `dev`). Il est **signé, pas chiffré** :
  tout ce qu'il contient se lit par un simple décodage base64. Il ne porte donc que des valeurs
  sans portée hors de ce navigateur — le `state` et le `code_verifier` PKCE de l'aller-retour
  SSO, le chemin de retour, la référence (`jetons_liage.id`) d'un liage en cours — et la **clé
  opaque** de la session serveur. Le `code_verifier` n'a de valeur qu'avec le code
  d'autorisation, et ce code ne s'échange que par ce backend, avec le secret d'application ;
- la **session serveur** (table `sessions_admin`), qui garde le jeton d'accès et le jeton de
  rafraîchissement ETIC Members, chiffrés au repos. `AUTHENTICATION.md` v2.0 §3.3 et §6 : « les
  deux, côté serveur uniquement », dans une session « opaque côté serveur ».

Invariants portés ici :

- **Aucun jeton ETIC Members dans le cookie**, jamais journalisé, jamais en query string.
- **`state` anti-CSRF obligatoire** : aléatoire (43 caractères, dans les 16–512 du contrat),
  mémorisé le temps de l'aller-retour — `DUREE_FLUX_SSO_SECONDES` au plus —, vérifié au
  callback en comparaison à temps constant, puis consommé (usage unique).
- **PKCE S256** : un `code_verifier` neuf par tentative, consommé avec le `state`.
- **Nouvelle clé à chaque connexion** : la clé d'une session précédente ne survit pas au login.
- **La déconnexion supprime la session serveur** : un cookie copié avant ne rouvre plus rien.

Le `redirect_uri` est mémorisé à côté du `state` parce que `AUTHENTICATION.md` §6 exige que la
valeur envoyée à `/authorize` et celle envoyée à `/sso/token` soient **identiques octet pour
octet** : la rejouer depuis la session évite toute reconstruction divergente au callback.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import os
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any, Final

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import delete, select
from starlette.requests import Request

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.errors import AppError, unauthenticated
from app.models.session_admin import SessionAdmin

from .etic_members import EticMembersClient, JetonSSO

logger = logging.getLogger(__name__)

#: Clés du cookie de session.
CLE_SESSION: Final = "session_id"
CLE_STATE: Final = "sso_state"
CLE_REDIRECT_URI: Final = "sso_redirect_uri"
CLE_CODE_VERIFIER: Final = "sso_code_verifier"
CLE_DEBUT_FLUX: Final = "sso_debut"
CLE_SUIVANT: Final = "sso_suivant"
#: Liage de carte en attente (AUTH-05) : référence de la ligne `jetons_liage` réclamée par
#: `/auth/login?liage=…`, horodatage, jeton de confirmation — **jamais** l'identité HubSpot ni
#: son e-mail, qui restent en base (`auth/liage_carte.py`). Il survit volontairement à
#: `ouvrir_session` : c'est *après* l'ouverture de session, quand le membre est enfin connu,
#: qu'il peut être confirmé.
CLE_LIAGE: Final = "liage_carte"

#: Entropie du `state` anti-CSRF et de la clé de session (256 bits).
OCTETS_STATE: Final = 32
OCTETS_CLE_SESSION: Final = 32
#: Entropie du `code_verifier` PKCE : 64 octets → 86 caractères de `[A-Za-z0-9_-]`, dans les
#: 43–128 caractères qu'exige RFC 7636 (`AUTHENTICATION.md` §3.2).
OCTETS_CODE_VERIFIER: Final = 64

#: Durée de validité d'un aller-retour SSO. Il peut inclure une connexion Google et la fenêtre de
#: complétion de profil d'ETIC Members (§3.2) : quelques minutes, pas davantage. Au-delà, un
#: `state` resté dans un cookie ne vaut plus rien.
DUREE_FLUX_SSO_SECONDES: Final = 10 * 60

#: Durée de vie d'un liage en attente dans la session : l'aller-retour SSO puis la lecture de la
#: page de confirmation. Au-delà, il est ignoré et l'utilisateur relance le liage depuis la carte.
DUREE_LIAGE_EN_ATTENTE_SECONDES: Final = DUREE_FLUX_SSO_SECONDES

#: Entropie du jeton de confirmation du liage (anti-CSRF du formulaire « Lier »).
OCTETS_CONFIRMATION_LIAGE: Final = 32

#: Durée **maximale** d'une session, cookie compris. Volontairement courte au regard des 30 jours
#: qu'autorise le jeton de rafraîchissement : elle borne la durée pendant laquelle un poste laissé
#: ouvert reste connecté. Elle ne porte **aucune** garantie de révocation — celle-ci passe par
#: l'introspection à chaque requête (`ARCHITECTURE.md` §5.1).
DUREE_SESSION_SECONDES: Final = 12 * 60 * 60

#: Avance prise sur l'expiration du jeton d'accès pour le rafraîchir (`AUTHENTICATION.md` §3.8 :
#: « par exemple à `exp - 5 min` »). Le rafraîchissement a lieu au fil d'une requête : la marge
#: évite qu'un jeton expire entre l'introspection et la fin de la requête.
MARGE_RAFRAICHISSEMENT: Final = timedelta(minutes=5)

#: Contexte HKDF de la clé de chiffrement des jetons : dérivée de `SESSION_SECRET` mais
#: distincte de la clé de signature du cookie. Changer `SESSION_SECRET` invalide les deux.
_CONTEXTE_CHIFFREMENT: Final = b"eticdocs/sessions_admin/jetons/v1"
_PREFIXE_CHIFFRE: Final = "v1."

#: Repli **par processus** quand `SESSION_SECRET` est vide — tests en `AUTH_MODE=mock` et export
#: OpenAPI seulement : `check_startup_configuration` interdit de servir du trafic réel sans lui.
_SECRET_DE_REPLI: Final = secrets.token_urlsafe(32)


def secret_session() -> str:
    """Secret de signature du cookie et de dérivation de la clé des jetons (NFR-02).

    Vide, il est remplacé par un secret **aléatoire par processus** plutôt que par une chaîne
    vide : les sessions ne survivent pas à un redémarrage, mais elles ne sont pas forgeables.
    """
    return get_settings().SESSION_SECRET or _SECRET_DE_REPLI


def session_disponible(request: Request) -> bool:
    """Vrai si le `SessionMiddleware` est monté sur cette application."""
    return "session" in request.scope


def _cookie(request: Request) -> dict[str, Any]:
    if not session_disponible(request):
        raise RuntimeError(
            "SessionMiddleware absent : app.auth.session exige la session Starlette "
            "montée par main.py (ARCHITECTURE.md §5.1)."
        )
    return request.session


# --------------------------------------------------------------------------------------
# Aller : /api/v1/auth/login
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class FluxSSO:
    """Ce que `/auth/login` doit passer à `/authorize` — jamais journalisé."""

    state: str
    code_verifier: str

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return "FluxSSO(…)"


@dataclass(frozen=True)
class RetourSSO:
    """Ce que le callback rejoue à `/sso/token` : `redirect_uri` et `code_verifier` mémorisés."""

    redirect_uri: str
    code_verifier: str

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"RetourSSO(redirect_uri={self.redirect_uri!r})"


def demarrer_flux_sso(request: Request, *, redirect_uri: str) -> FluxSSO:
    """Génère et mémorise `state` et `code_verifier`, horodate la tentative, mémorise le
    `redirect_uri`.

    Toute tentative en cours est écrasée : un seul aller-retour SSO à la fois, et un
    `code_verifier` n'est jamais réutilisé d'une tentative à l'autre (§6).
    """
    flux = FluxSSO(
        state=secrets.token_urlsafe(OCTETS_STATE),
        code_verifier=secrets.token_urlsafe(OCTETS_CODE_VERIFIER),
    )
    cookie = _cookie(request)
    cookie[CLE_STATE] = flux.state
    cookie[CLE_CODE_VERIFIER] = flux.code_verifier
    cookie[CLE_DEBUT_FLUX] = int(time.time())
    cookie[CLE_REDIRECT_URI] = redirect_uri
    return flux


# --------------------------------------------------------------------------------------
# Retour : /api/v1/auth/callback
# --------------------------------------------------------------------------------------


def verifier_state(request: Request, state: str | None) -> RetourSSO:
    """Vérifie le `state` reçu et rend `redirect_uri` et `code_verifier` mémorisés, en les
    consommant.

    Le `state` est à **usage unique** : il est retiré de la session — avec le `code_verifier` —
    que la vérification réussisse ou non, pour qu'un `state` intercepté ne puisse pas être
    rejoué. Une tentative plus vieille que `DUREE_FLUX_SSO_SECONDES` est refusée.
    """
    cookie = _cookie(request)
    attendu = cookie.pop(CLE_STATE, None)
    code_verifier = cookie.pop(CLE_CODE_VERIFIER, None)
    debut = cookie.pop(CLE_DEBUT_FLUX, None)
    redirect_uri = cookie.pop(CLE_REDIRECT_URI, None)

    if not attendu or not state or not secrets.compare_digest(str(attendu), str(state)):
        raise unauthenticated(
            "Requête d'authentification invalide ou expirée. Relancez la connexion.",
            raison="state_mismatch",
            action="relancer_authorize",
        )
    if not isinstance(debut, int) or not 0 <= time.time() - debut <= DUREE_FLUX_SSO_SECONDES:
        raise unauthenticated(
            "Requête d'authentification expirée. Relancez la connexion.",
            raison="state_expire",
            action="relancer_authorize",
        )
    if not redirect_uri or not code_verifier:
        raise unauthenticated(
            "Requête d'authentification incomplète. Relancez la connexion.",
            raison="flux_sso_incomplet",
            action="relancer_authorize",
        )
    return RetourSSO(redirect_uri=str(redirect_uri), code_verifier=str(code_verifier))


def ouvrir_session(request: Request, jeton: JetonSSO) -> SessionOuverte:
    """Ouvre la session serveur après un échange de code réussi, et y range les deux jetons.

    La clé est **neuve** : une session déjà ouverte dans ce navigateur est supprimée, jamais
    réutilisée. Les sessions échues de tous les utilisateurs sont purgées au passage — la table
    ne grossit pas avec les postes qui ne reviennent jamais.
    """
    cookie = _cookie(request)
    ancienne = cookie.get(CLE_SESSION)
    maintenant = _maintenant()

    duree = DUREE_SESSION_SECONDES
    if jeton.refresh_expires_in is not None:
        duree = min(duree, jeton.refresh_expires_in)

    cle = secrets.token_urlsafe(OCTETS_CLE_SESSION)
    cle_hash = _empreinte(cle)
    ligne = SessionAdmin(
        cle_hash=cle_hash,
        membre_id=jeton.member.id,
        jeton_acces_chiffre=_chiffrer(jeton.access_token, lie_a=cle_hash),
        jeton_rafraichissement_chiffre=(
            _chiffrer(jeton.refresh_token, lie_a=cle_hash) if jeton.refresh_token else None
        ),
        acces_expire_at=maintenant + timedelta(seconds=jeton.expires_in),
        expire_at=maintenant + timedelta(seconds=duree),
    )
    with SessionLocal.begin() as db:
        if ancienne:
            db.execute(delete(SessionAdmin).where(SessionAdmin.cle_hash == _empreinte(ancienne)))
        db.execute(delete(SessionAdmin).where(SessionAdmin.expire_at <= maintenant))
        db.add(ligne)

    for cle_flux in (CLE_STATE, CLE_CODE_VERIFIER, CLE_DEBUT_FLUX, CLE_REDIRECT_URI):
        cookie.pop(cle_flux, None)
    cookie[CLE_SESSION] = cle
    return SessionOuverte.depuis_ligne(ligne, jeton.access_token, jeton.refresh_token)


# --------------------------------------------------------------------------------------
# Liage de compte depuis la carte (AUTH-05)
# --------------------------------------------------------------------------------------


def memoriser_liage(request: Request, jeton_id: int) -> None:
    """Dépose la référence du liage réclamé dans la session, le temps du SSO.

    Écrase une tentative précédente : comme pour le `state`, un seul liage est en cours à la
    fois dans un navigateur donné — l'appelant a déjà clos la précédente
    (`services/liaisons_compte.py::abandonner_liage`).
    """
    _cookie(request)[CLE_LIAGE] = {"jeton_id": jeton_id, "debut": int(time.time())}


def liage_demande(request: Request) -> bool:
    """Vrai si un liage de carte est en cours dans ce navigateur — valable ou non."""
    return session_disponible(request) and CLE_LIAGE in request.session


def abandonner_liage(request: Request) -> int | None:
    """Retire le liage en cours du cookie ; rend la référence de sa ligne, s'il y en avait une.

    Le cookie seulement : la ligne `jetons_liage` — et l'e-mail qu'elle garde — se supprime
    par `services/liaisons_compte.py::abandonner_liage`, que les routes appellent (tout
    `/auth/login`, tout échec du retour SSO, l'annulation) : un liage laissé en session ne doit
    pas ressurgir à une connexion ultérieure.
    """
    if not session_disponible(request):
        return None
    liage = request.session.pop(CLE_LIAGE, None)
    jeton_id = liage.get("jeton_id") if isinstance(liage, dict) else None
    return jeton_id if isinstance(jeton_id, int) and not isinstance(jeton_id, bool) else None


def _liage_valable(request: Request) -> dict[str, Any] | None:
    """Liage en cours, s'il est bien formé et non échu ; sinon retiré, et `None`."""
    if not session_disponible(request):
        return None
    liage = request.session.get(CLE_LIAGE)
    if (
        not isinstance(liage, dict)
        or not isinstance(liage.get("jeton_id"), int)
        or not isinstance(liage.get("debut"), int)
        or not 0 <= time.time() - liage["debut"] <= DUREE_LIAGE_EN_ATTENTE_SECONDES
    ):
        request.session.pop(CLE_LIAGE, None)
        return None
    return liage


def preparer_confirmation_liage(request: Request) -> tuple[int, str] | None:
    """`(jeton_id, jeton_de_confirmation)` du liage en cours, ou `None` s'il n'y en a pas ou
    plus.

    Le jeton de confirmation est l'anti-CSRF du formulaire « Lier » : aléatoire, mémorisé en
    session, vérifié en temps constant (`confirmer_liage`). Il s'ajoute à `SameSite=Lax`, qui
    empêche déjà un formulaire d'un autre site d'emporter le cookie.
    """
    liage = _liage_valable(request)
    if liage is None:
        return None
    jeton = secrets.token_urlsafe(OCTETS_CONFIRMATION_LIAGE)
    request.session[CLE_LIAGE] = {**liage, "confirmation": jeton, "confirme": False}
    return int(liage["jeton_id"]), jeton


def confirmer_liage(request: Request, jeton: str | None) -> bool:
    """Enregistre la confirmation explicite du liage en cours ; `False` si elle est invalide.

    Un jeton absent, faux ou présenté sans page de confirmation préalable doit **abandonner**
    le liage — il ne se retente pas avec un autre jeton : c'est à l'appelant de le faire,
    ligne comprise (`services/liaisons_compte.py::confirmer_liage`).
    """
    liage = _liage_valable(request)
    attendu = liage.get("confirmation") if liage else None
    if not attendu or not jeton or not secrets.compare_digest(str(attendu), str(jeton)):
        return False
    request.session[CLE_LIAGE] = {**liage, "confirme": True}
    return True


def consommer_liage(request: Request) -> int | None:
    """Retire du cookie et retourne la référence d'un liage **confirmé**, ou `None`.

    **Usage unique** : la clé est retirée que le liage aboutisse ou non. Un liage non confirmé
    (`confirmer_liage`) ne rend rien : aucune liaison ne s'écrit sans le « Lier » explicite de
    la page de confirmation. Un échec (conflit d'association) se rejoue depuis la carte, qui
    émettra un nouveau jeton.
    """
    liage = _liage_valable(request)
    abandonner_liage(request)
    if liage is None or liage.get("confirme") is not True:
        return None
    return int(liage["jeton_id"])


# --------------------------------------------------------------------------------------
# Session serveur : lecture, rafraîchissement, fermeture
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SessionOuverte:
    """Session serveur déchiffrée, le temps d'une requête. Jamais sérialisée, jamais journalisée."""

    cle_hash: str
    membre_id: str
    jeton_acces: str
    jeton_rafraichissement: str | None
    acces_expire_at: datetime
    expire_at: datetime

    @classmethod
    def depuis_ligne(
        cls, ligne: SessionAdmin, jeton_acces: str, jeton_rafraichissement: str | None
    ) -> SessionOuverte:
        return cls(
            cle_hash=ligne.cle_hash,
            membre_id=ligne.membre_id,
            jeton_acces=jeton_acces,
            jeton_rafraichissement=jeton_rafraichissement,
            acces_expire_at=_en_utc(ligne.acces_expire_at),
            expire_at=_en_utc(ligne.expire_at),
        )

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"SessionOuverte(membre_id={self.membre_id!r}, expire_at={self.expire_at!r})"

    @property
    def echue(self) -> bool:
        return _maintenant() >= self.expire_at

    @property
    def acces_expire(self) -> bool:
        return _maintenant() >= self.acces_expire_at

    @property
    def a_rafraichir(self) -> bool:
        """Vrai si un jeton de rafraîchissement existe et que le jeton d'accès arrive à échéance."""
        return bool(self.jeton_rafraichissement) and (
            _maintenant() >= self.acces_expire_at - MARGE_RAFRAICHISSEMENT
        )


def lire_session(request: Request) -> SessionOuverte | None:
    """Session serveur désignée par le cookie, ou `None` (cookie sans clé, clé inconnue).

    Une clé qui ne désigne plus rien — session fermée ailleurs, purgée, ou cookie copié avant
    une déconnexion — est retirée du cookie : elle ne sera plus présentée. L'échéance n'est pas
    tranchée ici mais par l'appelant, qui doit alors révoquer (`fermer_session`).
    """
    if not session_disponible(request):
        return None
    cle = request.session.get(CLE_SESSION)
    if not cle:
        return None
    session = relire_session(_empreinte(str(cle)))
    if session is None:
        request.session.pop(CLE_SESSION, None)
    return session


def relire_session(cle_hash: str) -> SessionOuverte | None:
    """Relit une session en base — sert aussi, sous verrou, à voir un rafraîchissement."""
    with SessionLocal() as db:
        ligne = db.scalar(select(SessionAdmin).where(SessionAdmin.cle_hash == cle_hash))
    if ligne is None:
        return None
    jeton_acces = _dechiffrer(ligne.jeton_acces_chiffre, lie_a=cle_hash)
    jeton_rafraichissement = (
        _dechiffrer(ligne.jeton_rafraichissement_chiffre, lie_a=cle_hash)
        if ligne.jeton_rafraichissement_chiffre
        else None
    )
    if jeton_acces is None or (ligne.jeton_rafraichissement_chiffre and not jeton_rafraichissement):
        # Illisible : `SESSION_SECRET` a changé, ou la ligne a été altérée. Rien à en tirer.
        logger.warning("session serveur indéchiffrable, supprimée")
        supprimer_session(cle_hash)
        return None
    return SessionOuverte.depuis_ligne(ligne, jeton_acces, jeton_rafraichissement)


def enregistrer_rafraichissement(session: SessionOuverte, jeton: JetonSSO) -> SessionOuverte:
    """Remplace **les deux** jetons après un rafraîchissement réussi (`AUTHENTICATION.md` §3.8).

    Écrit et validé immédiatement, dans sa propre transaction : ETIC Members a déjà consommé
    l'ancien jeton de rafraîchissement, et une requête qui échouerait ensuite ne doit pas
    emporter le nouveau dans son rollback. L'échéance absolue n'est jamais repoussée.
    """
    maintenant = _maintenant()
    expire_at = session.expire_at
    if jeton.refresh_expires_in is not None:
        expire_at = min(expire_at, maintenant + timedelta(seconds=jeton.refresh_expires_in))
    # Faute de nouveau jeton de rafraîchissement, l'ancien est consommé : il ne vaut plus rien.
    rafraichissement = jeton.refresh_token
    acces_expire_at = maintenant + timedelta(seconds=jeton.expires_in)

    with SessionLocal.begin() as db:
        ligne = db.scalar(select(SessionAdmin).where(SessionAdmin.cle_hash == session.cle_hash))
        if ligne is None:
            raise unauthenticated(
                "Votre session a été fermée. Reconnectez-vous.",
                raison="session_absente",
                action="relancer_authorize",
            )
        ligne.jeton_acces_chiffre = _chiffrer(jeton.access_token, lie_a=session.cle_hash)
        ligne.jeton_rafraichissement_chiffre = (
            _chiffrer(rafraichissement, lie_a=session.cle_hash) if rafraichissement else None
        )
        ligne.acces_expire_at = acces_expire_at
        ligne.expire_at = expire_at

    return SessionOuverte(
        cle_hash=session.cle_hash,
        membre_id=session.membre_id,
        jeton_acces=jeton.access_token,
        jeton_rafraichissement=rafraichissement,
        acces_expire_at=acces_expire_at,
        expire_at=expire_at,
    )


def supprimer_session(cle_hash: str) -> None:
    """Supprime la session serveur — sans effet si elle n'existe plus."""
    with SessionLocal.begin() as db:
        db.execute(delete(SessionAdmin).where(SessionAdmin.cle_hash == cle_hash))


async def fermer_session(
    request: Request, session: SessionOuverte, client: EticMembersClient
) -> None:
    """Déconnexion complète : révocation amont, session serveur supprimée, cookie vidé (§3.9).

    La révocation est **au mieux** : ETIC Members indisponible ne doit pas empêcher un
    utilisateur de fermer sa session. La session serveur est supprimée dans tous les cas, ce
    qui rend le jeton d'accès inutilisable depuis ETIC Docs même s'il vit encore amont.
    """
    if session.jeton_rafraichissement:
        try:
            await client.revoquer(session.jeton_rafraichissement)
        except AppError:
            logger.warning(
                "révocation du jeton de rafraîchissement impossible",
                extra={"service": "etic_members"},
            )
    client.oublier_jeton(session.jeton_acces)
    supprimer_session(session.cle_hash)
    purger_session(request)


def purger_session(request: Request) -> None:
    """Vide intégralement le cookie de session (déconnexion, session fermée ou échue)."""
    if session_disponible(request):
        request.session.clear()


# --------------------------------------------------------------------------------------
# Primitives
# --------------------------------------------------------------------------------------


def _maintenant() -> datetime:
    return datetime.now(UTC)


def _en_utc(valeur: datetime) -> datetime:
    """SQLite rend des horodatages naïfs ; l'application n'écrit que de l'UTC (DATABASE.md §1)."""
    return valeur if valeur.tzinfo is not None else valeur.replace(tzinfo=UTC)


def _empreinte(cle: str) -> str:
    return hashlib.sha256(cle.encode("utf-8")).hexdigest()


@lru_cache(maxsize=4)
def _aead(secret: str) -> AESGCM:
    cle = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=_CONTEXTE_CHIFFREMENT)
    return AESGCM(cle.derive(secret.encode("utf-8")))


def _chiffrer(clair: str, *, lie_a: str) -> str:
    """AES-256-GCM, nonce aléatoire. `lie_a` (l'empreinte de la clé de session) est authentifié :
    un chiffré recopié dans la ligne d'une autre session ne se déchiffre pas."""
    nonce = os.urandom(12)
    chiffre = _aead(secret_session()).encrypt(nonce, clair.encode("utf-8"), lie_a.encode("ascii"))
    return _PREFIXE_CHIFFRE + base64.urlsafe_b64encode(nonce + chiffre).decode("ascii")


def _dechiffrer(valeur: str, *, lie_a: str) -> str | None:
    if not valeur.startswith(_PREFIXE_CHIFFRE):
        return None
    try:
        brut = base64.urlsafe_b64decode(valeur[len(_PREFIXE_CHIFFRE) :])
        clair = _aead(secret_session()).decrypt(brut[:12], brut[12:], lie_a.encode("ascii"))
    except (InvalidTag, ValueError):
        return None
    return clair.decode("utf-8")
