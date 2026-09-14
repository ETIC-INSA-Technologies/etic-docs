"""Client du SSO ETIC Members (AUTH-01, AUTH-07).

Contrat **normatif** : `docs/etic-members/AUTHENTICATION.md` v2.0 (§2 identifiants
d'application et limites de débit, §3 flux SSO, §4 droits sans jeton, §5 formes des messages,
§6 sécurité, §7 erreurs). **Rien n'en est deviné ni extrapolé.**

**Périmètre** : le SSO, et lui seul. Toute lecture de l'**annuaire** — dirigeants (AUTH-07) et
recherche de membre pour le rapprochement de compte (AUTH-04) — vit dans
`app/integrations/annuaire.py`, seul module de l'annuaire (`ARCHITECTURE.md` §6). `officiers()`
n'est conservé ici que comme façade déléguante, parce qu'`ARCHITECTURE.md` §5.1 l'expose sur ce
client ; il ne réimplémente rien.

Invariants tenus par ce module :

- Ce n'est **pas** un accès base de données : aucune `DATABASE_URL` vers ETIC Members, aucune
  table miroir des membres, aucune permission stockée. Uniquement `https://…/api/ext/v1`.
- Les deux en-têtes d'application (`X-Application-Code` / `X-Application-Secret`) accompagnent
  **chaque** appel, et ces appels sont **serveur-à-serveur** : le secret ne quitte jamais le
  backend, aucun CORS n'est ajouté sur `/api/ext/v1`.
- **Jamais** de jeton journalisé, **jamais** de jeton en query string (l'API les refuse).
- La **révocation passe par l'introspection**, pas par `exp` : cache mémoire de 30 s maximum,
  jamais au-delà de `exp` — ce cache borne le délai de révocation. Le jeton d'accès n'est
  **jamais décodé** : depuis la v2.0 il ne porte d'ailleurs plus ni e-mail ni nom (§3.5).
- **PKCE S256** sur chaque aller-retour (§3.2) : un code intercepté ne s'échange pas sans le
  `code_verifier`, que seul le backend détient.
- Deux chemins de résolution des droits, un par surface : l'**introspection** pour la session
  admin (jeton utilisateur), `/authz/permissions` (§4) pour la **carte**, qui n'en porte aucun.
  Chacun a son cache de 30 s, et c'est ce cache qui borne le délai de révocation des deux côtés.
- **Sobriété réseau** : un client HTTP partagé réutilise ses connexions (keep-alive), et des
  requêtes concurrentes qui manquent le même cache partagent **un seul** appel amont — une page
  de l'admin lance plusieurs requêtes à la fois, qui ne doivent pas coûter autant
  d'introspections.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import time
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any, Final
from urllib.parse import urlencode

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import get_settings
from app.core.errors import CODE_ACCOUNT_LINK_STALE, AppError, forbidden, unauthenticated
from app.integrations.base import IntegrationError, appeler_json, client_http_partage

if TYPE_CHECKING:  # pragma: no cover - import de typage uniquement
    from app.integrations.annuaire import Officiers

logger = logging.getLogger(__name__)

#: Nom du service externe porté par les logs et les `IntegrationError` (NFR-08).
SERVICE: Final = "etic_members"

#: En-têtes d'authentification d'application (`AUTHENTICATION.md` §2.2).
EN_TETE_CODE_APPLICATION: Final = "X-Application-Code"
EN_TETE_SECRET_APPLICATION: Final = "X-Application-Secret"

CHEMIN_TOKEN: Final = "/api/ext/v1/sso/token"
CHEMIN_REVOKE: Final = "/api/ext/v1/sso/revoke"
CHEMIN_INTROSPECT: Final = "/api/ext/v1/sso/introspect"
CHEMIN_AUTHZ_PERMISSIONS: Final = "/api/ext/v1/authz/permissions"
CHEMIN_ME: Final = "/api/ext/v1/me"

#: Plafond du cache d'introspection (`AUTHENTICATION.md` §3.4, `ARCHITECTURE.md` §5.1).
CACHE_INTROSPECTION_TTL_SECONDES: Final = 30.0

#: Durée de vie d'un `{"active": false}` en cache. Courte : elle n'évite que la rafale d'une page
#: qui lance plusieurs requêtes avec un jeton mort, le temps que la session soit purgée ou
#: rafraîchie (un jeton rafraîchi change de clé de cache).
CACHE_INTROSPECTION_NEGATIVE_TTL_SECONDES: Final = 5.0

#: Plafond du cache des droits de membre (`AUTHENTICATION.md` §4 : « un cache court côté
#: satellite, 30-60 s, reste la bonne pratique »). Aligné sur l'introspection : c'est la même
#: borne de délai de révocation, appliquée à l'autre chemin de résolution des droits.
CACHE_DROITS_TTL_SECONDES: Final = 30.0

#: Nombre maximal d'entrées par cache. Une entrée expirée n'est retirée que relue ou chassée :
#: sans plafond, les jetons d'utilisateurs partis s'accumuleraient pour la vie du processus.
CACHE_TAILLE_MAX: Final = 10_000

#: Durée totale accordée aux nouvelles tentatives d'un appel qui **bloque une requête
#: utilisateur** (introspection, droits, révocation). Au-delà, un `502` lisible vaut mieux
#: qu'une requête que le navigateur abandonnera de lui-même (`integrations/base.py`).
BUDGET_APPEL_INTERACTIF_SECONDES: Final = 8.0


# --------------------------------------------------------------------------------------
# Modèles — reflet exact des contrats de AUTHENTICATION.md §4
# --------------------------------------------------------------------------------------


#: Statuts de membre du contrat (`AUTHENTICATION.md` §4, `MEMBER_STATUSES` côté ETIC Members).
STATUT_ACTIF: Final = "active"
STATUT_ALUMNI: Final = "alumni"
STATUT_DESACTIVE: Final = "disabled"


class MembreSSO(BaseModel):
    """Objet `member` de `POST /sso/token` (`AUTHENTICATION.md` §4).

    `display_name` est **toujours présent** (§3.5) : requis ici, comme `id` et `email`. Une
    réponse qui l'omettrait serait hors contrat, et c'est ce que doit dire la validation —
    pas un repli silencieux.
    """

    model_config = ConfigDict(extra="ignore")

    id: str
    email: str
    #: Libellé prêt à afficher, calculé par ETIC Members (§3.5) : « Prénom Nom » pour une
    #: personne, le **rôle** pour un compte fonctionnel, l'e-mail à défaut. Jamais vide.
    display_name: str
    #: Parties séparées, pour les usages qui en ont besoin (tri, initiales, civilité). Toutes
    #: deux absentes sur un compte fonctionnel : ne **jamais** les concaténer pour afficher.
    first_name: str | None = None
    last_name: str | None = None


class JetonSSO(BaseModel):
    """Réponse `200` de `POST /api/ext/v1/sso/token`, pour les deux grants (§3.3, §3.8, §5)."""

    model_config = ConfigDict(extra="ignore")

    access_token: str
    token_type: str
    expires_in: int
    #: Opaque, **à usage unique** (rotation) : chaque rafraîchissement en rend un nouveau, qui
    #: remplace le précédent. Optionnel ici bien que le contrat 1.2 le garantisse : face à un
    #: ETIC Members antérieur, la session fonctionne comme avant — une heure, sans prolongation —
    #: au lieu d'échouer à la connexion.
    refresh_token: str | None = None
    #: Secondes avant l'expiration **absolue** de la chaîne de rafraîchissement (≤ 30 jours).
    refresh_expires_in: int | None = None
    member: MembreSSO


class Introspection(BaseModel):
    """Réponse de `POST /api/ext/v1/sso/introspect` — **toujours `200`**.

    `active` est le **seul champ garanti** : tout le reste n'est renseigné que lorsque le
    jeton est actif, et reste donc optionnel ici. `permissions: []` est un état légitime —
    tout membre actif peut se connecter, l'identité ne confère aucun droit en soi.
    """

    model_config = ConfigDict(extra="ignore")

    active: bool
    member_id: str | None = None
    email: str | None = None
    #: Libellé prêt à afficher (§3.5) — jamais vide **quand le jeton est actif**. Optionnel
    #: ici pour la seule raison qui rend tout ce bloc optionnel : `{"active": false}` ne porte
    #: aucun champ. Concaténer `first_name` + `last_name` à sa place afficherait une chaîne
    #: vide pour un compte fonctionnel, qui n'a ni l'un ni l'autre.
    display_name: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    status: str | None = None
    permissions: list[str] = Field(default_factory=list)
    is_superadmin: bool = False
    exp: int | None = None
    app_code: str | None = None


class DroitsMembre(BaseModel):
    """Réponse `200` de `GET /api/ext/v1/authz/permissions` (`AUTHENTICATION.md` §4, §5).

    Cette route répond « voici les droits de ce membre », **pas** « ce membre est bien celui
    qui vous parle » : elle n'authentifie personne. L'identité de l'appelant reste portée par
    la signature HubSpot et la liaison de compte (`ARCHITECTURE.md` §5).

    Tous les champs sont **requis** : le contrat les garantit sur chaque `200`, y compris pour
    un membre `disabled` (`permissions: []`, `is_superadmin: false`). Une réponse qui en
    omettrait un est hors contrat, et c'est ce que doit dire la validation — pas un repli
    silencieux sur des droits devinés.
    """

    model_config = ConfigDict(extra="ignore", frozen=True)

    member_id: str
    #: `active` | `alumni` | `disabled`. Fait partie du contrat pour éviter un second appel :
    #: le rapprochement d'annuaire cherche avec `status="all"`, c'est ici que le statut est vu.
    status: str
    #: Codes **déjà développés** et restreints au périmètre d'ETIC Docs — le wildcard `*` n'y
    #: apparaît jamais, y compris pour un superadministrateur.
    permissions: frozenset[str]
    is_superadmin: bool


# --------------------------------------------------------------------------------------
# Traduction des erreurs — AUTHENTICATION.md §7 → enveloppe d'erreur ETIC Docs (§3.3)
# --------------------------------------------------------------------------------------

MESSAGE_INVALID_GRANT: Final = (
    "Le code d'authentification ETIC Members est expiré, déjà utilisé ou émis pour une autre "
    "URL de retour. Relancez la connexion."
)
MESSAGE_MEMBRE_DESACTIVE: Final = "Votre compte ETIC Members est désactivé."
MESSAGE_SERVICE_INDISPONIBLE: Final = (
    "Le service d'authentification ETIC Members est indisponible. Réessayez dans un instant."
)
MESSAGE_CONFIG_APPLICATION: Final = (
    "L'accès d'ETIC Docs à ETIC Members est refusé. L'administrateur a été alerté."
)
#: Codes d'erreur amont (`error.code` de l'enveloppe, §7).
CODE_AMONT_INVALID_GRANT: Final = "invalid_grant"
CODE_AMONT_INVALID_REQUEST: Final = "invalid_request"
CODE_AMONT_SERVER_MISCONFIGURED: Final = "server_misconfigured"
CODE_AMONT_MEMBER_DISABLED: Final = "member_disabled"
CODE_AMONT_APPLICATION_REVOKED: Final = "application_revoked"

#: Compatibilité avec ETIC Members antérieur à 2.0.0, où les deux `403` partageaient le code
#: `forbidden` et ne se distinguaient que par ce message. À retirer une fois ETIC Members 2.0
#: déployé : le contrat fait décider sur `member_disabled`.
MESSAGE_AMONT_MEMBRE_DESACTIVE_1X: Final = "Compte désactivé."

MESSAGE_LIAISON_ORPHELINE: Final = (
    "Le compte ETIC Members associé à votre utilisateur HubSpot n'existe plus. "
    "Contactez un administrateur pour rétablir la liaison."
)


def _erreur_service(raison: str, *, statut_amont: int | None) -> AppError:
    """`external_service_unavailable` (502, NFR-06) — aucun détail interne exposé."""
    return AppError(
        "external_service_unavailable",
        MESSAGE_SERVICE_INDISPONIBLE,
        http_status=502,
        details={"service": SERVICE, "raison": raison, "statut_amont": statut_amont},
    )


def _erreur_configuration(raison: str, *, statut_amont: int | None) -> AppError:
    """Défaillance d'identifiants d'application : alerter, ne pas boucler l'utilisateur.

    `AUTHENTICATION.md` §7 demande « vérifier la config, alerter ». Renvoyer un 401 à
    l'utilisateur le renverrait indéfiniment vers `/authorize` pour un problème qui n'est
    pas le sien : on renvoie donc un 502 lisible et on journalise en `critical`.
    """
    logger.critical(
        "identifiants d'application ETIC Members refusés",
        extra={"service": SERVICE, "raison": raison, "statut_amont": statut_amont},
    )
    return AppError(
        "external_service_unavailable",
        MESSAGE_CONFIG_APPLICATION,
        http_status=502,
        details={"service": SERVICE, "raison": raison},
    )


def traduire_erreur_sso(erreur: IntegrationError, *, contexte: str) -> AppError:
    """Table de correspondance `AUTHENTICATION.md` §7 → enveloppe d'erreur d'ETIC Docs.

    `contexte` vaut `"token"`, `"refresh"`, `"revoke"`, `"introspect"` ou `"authz"` : le même
    code HTTP n'a pas le même sens selon l'endpoint appelé. La décision porte sur le **code
    amont** (`error.code`, lu par `integrations/base.py`), pas sur le seul statut. (Les erreurs
    de l'annuaire sont traduites par `integrations/annuaire.py`, qui en est le seul appelant.)

    | Situation amont | Réponse amont | Réponse ETIC Docs |
    |---|---|---|
    | Identifiants d'app absents/faux (message uniforme) | `401` | `external_service_unavailable` 502 + alerte |
    | Application révoquée | `403 application_revoked` | `external_service_unavailable` 502 + alerte |
    | Code expiré / rejoué / `redirect_uri` ou `code_verifier` faux / SSO désactivé / logout | `400 invalid_grant` (`token`) | `unauthenticated` 401, `details.action=relancer_authorize` |
    | Rafraîchissement refusé (jeton rejoué, révoqué, membre désactivé ou déconnecté) | `400 invalid_grant` (`refresh`) | idem |
    | Requête mal formée (jeton ou code en query string, PKCE mal formé) | `400 invalid_request` | `external_service_unavailable` 502 + log `error` — bug d'ETIC Docs |
    | Membre désactivé à l'échange | `403 member_disabled` (`token`) | `forbidden` 403 |
    | `member_id` inconnu de l'annuaire (`authz`) | `404` | `account_link_stale` 409 |
    | Clé de signature SSO absente côté ETIC Members | `500 server_misconfigured` | `external_service_unavailable` 502 + alerte, session conservée |
    | Indisponibilité, timeout, 429, 5xx | — | `external_service_unavailable` 502 |
    """  # noqa: E501
    statut = erreur.status
    code_amont = (erreur.code or "").lower()

    if code_amont == CODE_AMONT_SERVER_MISCONFIGURED:
        # Panne d'exploitation d'ETIC Members, pas une session révoquée : rien n'est purgé, et
        # l'opérateur doit l'apprendre autrement que par des utilisateurs déconnectés.
        logger.critical(
            "ETIC Members mal configuré (clé de signature SSO absente)",
            extra={"service": SERVICE, "contexte": contexte, "statut_amont": statut},
        )
        return _erreur_service(CODE_AMONT_SERVER_MISCONFIGURED, statut_amont=statut)

    if statut == 400:
        if code_amont == CODE_AMONT_INVALID_GRANT and contexte in {"token", "refresh"}:
            return unauthenticated(
                MESSAGE_INVALID_GRANT,
                raison=CODE_AMONT_INVALID_GRANT,
                action="relancer_authorize",
            )
        # `invalid_request` (jeton en query string…) ou tout autre `400` : l'appel est mal formé.
        # C'est un défaut d'ETIC Docs, que relancer `/authorize` ne corrigerait pas — et qui ne
        # doit surtout pas déconnecter l'utilisateur.
        logger.error(
            "requête refusée par ETIC Members comme mal formée",
            extra={"service": SERVICE, "contexte": contexte, "code_amont": code_amont},
        )
        return _erreur_service("requete_hors_contrat", statut_amont=statut)

    if statut == 401:
        # Message uniforme côté ETIC Members (code inconnu **ou** secret faux) : rien à en tirer.
        return _erreur_configuration("identifiants_application_refuses", statut_amont=statut)

    if statut == 403:
        # Seul l'échange du code met un membre en jeu (un membre désactivé au rafraîchissement
        # est un `invalid_grant`) ; ailleurs — `application_revoked`, scope absent, ou tout code
        # inattendu —, le refus vise l'application.
        membre_desactive = code_amont == CODE_AMONT_MEMBER_DISABLED or (
            code_amont == "forbidden" and erreur.message_amont == MESSAGE_AMONT_MEMBRE_DESACTIVE_1X
        )
        if contexte == "token" and membre_desactive:
            return forbidden(MESSAGE_MEMBRE_DESACTIVE, raison=CODE_AMONT_MEMBER_DISABLED)
        raison = (
            CODE_AMONT_APPLICATION_REVOKED
            if code_amont == CODE_AMONT_APPLICATION_REVOKED
            else "application_refusee"
        )
        return _erreur_configuration(raison, statut_amont=statut)

    if statut == 404 and contexte == "authz":
        # Seul `/authz/permissions` a un 404 : le `member_id` que nous lui envoyons vient de
        # notre propre table de liaisons, donc un 404 dit que la liaison désigne un membre
        # supprimé d'ETIC Members. Ce n'est pas une panne — la relancer ne changera rien —
        # et ce n'est pas un défaut de droit : c'est une incohérence à corriger à la main.
        return AppError(
            CODE_ACCOUNT_LINK_STALE,
            MESSAGE_LIAISON_ORPHELINE,
            http_status=409,
            details={"raison": "membre_inconnu"},
        )

    return _erreur_service("service_indisponible", statut_amont=statut)


# --------------------------------------------------------------------------------------
# Caches courts et appels partagés
# --------------------------------------------------------------------------------------


class _CacheCourt[V]:
    """Cache mémoire à durée de vie par entrée, **borné** à `CACHE_TAILLE_MAX` entrées.

    Au niveau du **module** et non de l'instance : le client est reconstruit à chaque requête,
    un cache d'instance ne servirait jamais — et le délai de révocation ne doit pas dépendre du
    nombre d'instances.
    """

    def __init__(self, taille_max: int = CACHE_TAILLE_MAX) -> None:
        self._entrees: dict[str, tuple[float, V]] = {}
        self._taille_max = taille_max

    def lire(self, cle: str) -> V | None:
        entree = self._entrees.get(cle)
        if entree is None:
            return None
        expire_a, valeur = entree
        if time.monotonic() >= expire_a:
            self._entrees.pop(cle, None)
            return None
        return valeur

    def ecrire(self, cle: str, valeur: V, ttl: float) -> None:
        if ttl <= 0:
            return
        self._entrees.pop(cle, None)
        if len(self._entrees) >= self._taille_max:
            self._chasser()
        self._entrees[cle] = (time.monotonic() + ttl, valeur)

    def oublier(self, cle: str) -> None:
        self._entrees.pop(cle, None)

    def vider(self) -> None:
        self._entrees.clear()

    def __len__(self) -> int:
        return len(self._entrees)

    def _chasser(self) -> None:
        maintenant = time.monotonic()
        for cle in [c for c, (expire_a, _) in self._entrees.items() if expire_a <= maintenant]:
            del self._entrees[cle]
        # Toujours plein : les plus anciennes écritures partent d'abord (ordre d'insertion).
        while len(self._entrees) >= self._taille_max:
            del self._entrees[next(iter(self._entrees))]


# Clé = SHA-256 du jeton, jamais le jeton lui-même : un dump mémoire, un `repr` accidentel ou
# un débogueur ne doivent pas exposer de jeton réutilisable (AUTHENTICATION.md §3.4).
_cache_introspection: _CacheCourt[Introspection] = _CacheCourt()

# Même rôle sur l'autre chemin de résolution des droits : la carte n'a pas de jeton à
# introspecter, ses droits viennent de `/authz/permissions` (§4). La clé est le `membre_id` en
# clair : ce n'est pas un secret réutilisable mais un identifiant déjà stocké en base.
_cache_droits: _CacheCourt[DroitsMembre] = _CacheCourt()

# Appels amont en cours, par clé de cache. Une page de l'admin lance plusieurs requêtes en
# parallèle : sans ce partage, chacune manquait le cache au même instant et déclenchait sa
# propre introspection — N appels là où un seul suffit, sur une route à débit limité.
_introspections_en_vol: dict[str, asyncio.Future[Introspection]] = {}
_droits_en_vol: dict[str, asyncio.Future[DroitsMembre]] = {}


def cle_jeton(token: str) -> str:
    """Empreinte SHA-256 d'un jeton — seule forme sous laquelle un jeton sert de clé."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def code_challenge_s256(code_verifier: str) -> str:
    """`BASE64URL(SHA-256(code_verifier))` **sans** `=` — le `code_challenge` PKCE S256 (§3.2)."""
    empreinte = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(empreinte).rstrip(b"=").decode("ascii")


def vider_cache_introspection() -> None:
    """Purge le cache d'introspection (état global — `ARCHITECTURE.md` §11)."""
    _cache_introspection.vider()


def vider_cache_droits() -> None:
    """Purge le cache des droits de membre (état global — `ARCHITECTURE.md` §11)."""
    _cache_droits.vider()


async def _une_seule_fois[V](
    en_vol: dict[str, asyncio.Future[V]], cle: str, appel: Callable[[], Awaitable[V]]
) -> V:
    """Exécute `appel`, ou attend celui qui est déjà en cours pour la même clé.

    Le résultat — succès **ou** erreur — est rendu à tous les appelants concurrents : une panne
    amont n'est pas multipliée par le nombre de requêtes en attente. `shield` protège l'appel
    partagé de l'annulation d'un seul de ses attendants (navigateur qui abandonne une requête).
    """
    en_cours = en_vol.get(cle)
    if en_cours is not None:
        return await asyncio.shield(en_cours)

    futur: asyncio.Future[V] = asyncio.get_running_loop().create_future()
    en_vol[cle] = futur
    try:
        resultat = await appel()
    except BaseException as exc:
        futur.set_exception(exc)
        # Marque l'exception comme lue : sans attendant, asyncio la signalerait au ramasse-miettes.
        futur.exception()
        raise
    else:
        futur.set_result(resultat)
        return resultat
    finally:
        en_vol.pop(cle, None)


# --------------------------------------------------------------------------------------
# Client
# --------------------------------------------------------------------------------------


class EticMembersClient:
    """Client serveur-à-serveur de l'API externe d'ETIC Members.

    Les réglages sont lus à la construction (`ETIC_MEMBERS_API`,
    `ETIC_MEMBERS_AUTHORIZE_URL`, `ETIC_APP_CODE`, `ETIC_APP_SECRET`) ; l'instance est donc
    jetable et sans état. Les caches et le pool de connexions HTTP, eux, sont partagés au niveau
    du module.
    """

    def __init__(
        self,
        *,
        base_url: str | None = None,
        url_authorize_base: str | None = None,
        code_application: str | None = None,
        secret_application: str | None = None,
    ) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.ETIC_MEMBERS_API).rstrip("/")
        self.url_authorize_base = url_authorize_base or settings.ETIC_MEMBERS_AUTHORIZE_URL
        self.code_application = code_application or settings.ETIC_APP_CODE
        self._secret_application = secret_application or settings.ETIC_APP_SECRET

    # -- Identifiants d'application ------------------------------------------------

    def _entetes(self) -> dict[str, str]:
        return {
            EN_TETE_CODE_APPLICATION: self.code_application,
            EN_TETE_SECRET_APPLICATION: self._secret_application,
            "Accept": "application/json",
        }

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        # Le secret n'apparaît jamais dans un `repr`, donc jamais dans une trace de log.
        return f"EticMembersClient(base_url={self.base_url!r}, app={self.code_application!r})"

    # -- Flux SSO ------------------------------------------------------------------

    def url_authorize(self, redirect_uri: str, state: str, *, code_verifier: str) -> str:
        """URL de redirection navigateur vers `/authorize` (`AUTHENTICATION.md` §3.2).

        `redirect_uri` doit être **identique octet pour octet** à celui envoyé plus tard à
        `/sso/token` : c'est la valeur brute qui est mémorisée en session (voir
        `auth.session.demarrer_flux_sso`), l'encodage n'ayant lieu qu'ici.

        PKCE : seul le `code_challenge` dérivé part dans l'URL, **toujours** accompagné de
        `code_challenge_method=S256` — l'un sans l'autre, ou `plain`, répond `400
        invalid_request`. Le `code_verifier` reste en session jusqu'à l'échange.
        """
        requete = urlencode(
            {
                "app": self.code_application,
                "redirect_uri": redirect_uri,
                "state": state,
                "code_challenge": code_challenge_s256(code_verifier),
                "code_challenge_method": "S256",
            }
        )
        separateur = "&" if "?" in self.url_authorize_base else "?"
        return f"{self.url_authorize_base}{separateur}{requete}"

    async def echanger_code(self, code: str, redirect_uri: str, *, code_verifier: str) -> JetonSSO:
        """Échange le code d'autorisation contre un jeton (`POST /api/ext/v1/sso/token`).

        Le code est à **usage unique** et vit ~60 s : le rejouer — même après un échec —
        répond `400 invalid_grant`, traduit ici en 401 explicite invitant à relancer
        `/authorize` (`details.action = "relancer_authorize"`).

        `redirect_uri` doit être **identique octet pour octet** à celui de `/authorize`, et
        `code_verifier` est celui dont le `code_challenge` y est parti (PKCE, §3.3) : un code
        émis avec un challenge ne s'échange pas sans lui (`invalid_grant`). La réponse porte
        aussi le jeton de rafraîchissement, à garder côté serveur.
        """
        donnees = await self._appeler(
            "POST",
            CHEMIN_TOKEN,
            contexte="token",
            # Appel **non idempotent** : ETIC Members brûle le code à la première tentative,
            # volontairement (`AUTHENTICATION.md` §3.3). Un timeout survenu après consommation
            # ne doit pas déclencher un second appel : il ne pourrait rendre qu'un
            # `invalid_grant`, qui masquerait la vraie panne.
            rejouable=False,
            json={"code": code, "redirect_uri": redirect_uri, "code_verifier": code_verifier},
        )
        return _valider(JetonSSO, donnees, contexte="token")

    async def rafraichir(self, refresh_token: str) -> JetonSSO:
        """Nouveau couple de jetons (`POST /sso/token`, `grant_type=refresh_token`, §3.8).

        Le jeton présenté est **consommé** : seul celui de la réponse vaut ensuite, et le
        représenter hors de la courte fenêtre de grâce d'ETIC Members révoque toute la chaîne.
        D'où deux règles, tenues par l'appelant (`auth/deps.py`) : un seul rafraîchissement en
        vol par session, et la réponse enregistrée **avant** toute autre chose.

        Appel **non rejoué**, comme l'échange de code : un timeout survenu après consommation
        suivi d'un rejeu miserait sur la fenêtre de grâce, que le contrat interdit de prendre
        pour une stratégie. La requête suivante retentera, avec le même jeton, bien à
        l'intérieur de cette fenêtre.
        """
        donnees = await self._appeler(
            "POST",
            CHEMIN_TOKEN,
            contexte="refresh",
            rejouable=False,
            json={"grant_type": "refresh_token", "refresh_token": refresh_token},
        )
        return _valider(JetonSSO, donnees, contexte="refresh")

    async def revoquer(self, refresh_token: str) -> None:
        """Révoque la chaîne de rafraîchissement (`POST /sso/revoke`, RFC 7009, §3.9).

        Toujours `200`, quel que soit l'état du jeton : l'endpoint n'est pas un oracle. Le jeton
        d'accès en cours n'est pas coupé par cet appel — c'est la suppression de la session
        satellite, faite dans le même geste, qui le rend inutilisable depuis ETIC Docs.
        """
        await self._appeler(
            "POST",
            CHEMIN_REVOKE,
            contexte="revoke",
            budget_secondes=BUDGET_APPEL_INTERACTIF_SECONDES,
            json={"token": refresh_token},
        )

    async def inscrire_hubspot_id(self, access_token: str, hubspot_id: str) -> None:
        """Inscrit l'identifiant d'utilisateur HubSpot du membre (`PATCH /api/ext/v1/me`, §3.10).

        **Au nom du membre**, avec son jeton d'accès : c'est sa session SSO qui autorise l'écriture
        sur sa fiche, le scope `eticmembers.directory.link` qui autorise ETIC Docs à la relayer.
        Écriture unique côté ETIC Members (jamais d'écrasement) et idempotente pour une même
        valeur : l'appel peut être rejoué.

        Lève l'`IntegrationError` brute : les refus (`409`, `403`, `422`) n'ont de sens que pour
        l'appelant, qui décide de ne **pas** bloquer le liage local (`services/liaisons_compte`).
        Le jeton n'est ni journalisé ni conservé.
        """
        await appeler_json(
            client_http_partage(self.base_url),
            "PATCH",
            CHEMIN_ME,
            service=SERVICE,
            budget_secondes=BUDGET_APPEL_INTERACTIF_SECONDES,
            headers={**self._entetes(), "Authorization": f"Bearer {access_token}"},
            json={"hubspot_id": hubspot_id},
        )

    async def introspecter(self, token: str) -> Introspection:
        """Valide un jeton (`POST /api/ext/v1/sso/introspect`) — réponse toujours `200`.

        La révocation passe par ici, pas par `exp` : on introspecte à chaque requête, avec un
        cache mémoire de **30 s maximum et jamais au-delà de `exp`**. Ce cache borne le délai
        de révocation : un membre désactivé est coupé au plus tard 30 s après.

        `{"active": false}` n'est pas une erreur de transport : l'endpoint n'est
        volontairement pas un oracle de validité. L'appelant rafraîchit la session s'il le peut,
        sinon la purge et repasse par `/authorize`.

        Défense en profondeur : un jeton actif émis pour une **autre** application est traité
        comme inactif. ETIC Members le refuse déjà (audience du jeton), mais un satellite qui
        accepterait les jetons d'un voisin ne doit pas dépendre d'un seul verrou.
        """
        cle = cle_jeton(token)
        en_cache = _cache_introspection.lire(cle)
        if en_cache is not None:
            return en_cache

        async def appel() -> Introspection:
            donnees = await self._appeler(
                "POST",
                CHEMIN_INTROSPECT,
                contexte="introspect",
                budget_secondes=BUDGET_APPEL_INTERACTIF_SECONDES,
                json={"token": token},
            )
            introspection = _valider(Introspection, donnees, contexte="introspect")
            if (
                introspection.active
                and introspection.app_code is not None
                and introspection.app_code != self.code_application
            ):
                logger.error(
                    "jeton actif émis pour une autre application",
                    extra={"service": SERVICE, "app_code": introspection.app_code},
                )
                introspection = Introspection(active=False)
            _cache_introspection.ecrire(cle, introspection, _ttl_introspection(introspection))
            return introspection

        return await _une_seule_fois(_introspections_en_vol, cle, appel)

    @staticmethod
    def oublier_jeton(token: str) -> None:
        """Retire un jeton du cache d'introspection (rafraîchi ou session fermée)."""
        _cache_introspection.oublier(cle_jeton(token))

    # -- Droits d'un membre, sans jeton utilisateur --------------------------------

    async def droits_membre(self, membre_id: str) -> DroitsMembre:
        """Droits d'un membre déjà identifié (`GET /api/ext/v1/authz/permissions`, §4).

        Seuls les **deux en-têtes d'application** accompagnent l'appel : aucun `Authorization`,
        c'est toute la raison d'être de cette route. Elle sert le chemin de la carte HubSpot,
        dont les requêtes sont signées mais ne portent ni cookie ni jeton utilisateur, alors
        que le `membre_id` est connu — il vient de la liaison de compte.

        Cette route **n'authentifie personne** : elle dit quels droits a ce membre, pas que
        c'est bien lui qui parle. L'identité reste portée par la signature HubSpot et la
        liaison (`ARCHITECTURE.md` §5).

        Un membre `disabled` est un `200` avec `permissions: []`, jamais une erreur : c'est à
        l'appelant d'afficher « compte désactivé » plutôt qu'un écran de panne. Un `404` — le
        membre a disparu d'ETIC Members alors qu'une liaison le désigne encore — sort en
        `account_link_stale` (409), pas en 502 : le rejouer ne le corrigerait pas.

        Cache mémoire de 30 s par membre, comme le recommande le contrat (un rendu de carte =
        un appel, la route porte sa propre limite de débit).
        """
        en_cache = _cache_droits.lire(membre_id)
        if en_cache is not None:
            return en_cache

        async def appel() -> DroitsMembre:
            donnees = await self._appeler(
                "GET",
                CHEMIN_AUTHZ_PERMISSIONS,
                contexte="authz",
                budget_secondes=BUDGET_APPEL_INTERACTIF_SECONDES,
                params={"member_id": membre_id},
            )
            droits = _valider(DroitsMembre, donnees, contexte="authz")
            _cache_droits.ecrire(membre_id, droits, CACHE_DROITS_TTL_SECONDES)
            return droits

        return await _une_seule_fois(_droits_en_vol, membre_id, appel)

    @staticmethod
    def vider_cache() -> None:
        """Alias des purges de cache du module (confort pour les tests)."""
        vider_cache_introspection()
        vider_cache_droits()

    # -- Annuaire ------------------------------------------------------------------

    async def officiers(self) -> Officiers:
        """Président / secrétaire général / trésorier (AUTH-07).

        Délégué à `integrations/annuaire.py`, seul endroit qui parle à l'annuaire et gère son
        cache court (`ARCHITECTURE.md` §5.1 et §6). Import différé : la couche `auth` ne doit
        pas tirer les intégrations à l'import.

        La **recherche de membre** du rapprochement AUTH-04 n'a volontairement pas d'équivalent
        ici : `auth/liaison.py` appelle directement `AnnuaireClient.chercher_par_hubspot_id()` /
        `chercher_par_email()`.
        """
        from app.integrations.annuaire import AnnuaireClient as _AnnuaireClient

        async with _AnnuaireClient() as annuaire:
            return await annuaire.officiers()

    # -- Transport -----------------------------------------------------------------

    async def _appeler(self, methode: str, chemin: str, *, contexte: str, **kw: Any) -> Any:
        """Appel serveur-à-serveur porteur des deux en-têtes d'application.

        Timeouts, retries (429/5xx/réseau) et traduction en `IntegrationError` sont assurés
        par `integrations/base.py` — aucun appel externe sans timeout (NFR-07). Le client est
        **partagé** (connexions réutilisées) ; les identifiants d'application voyagent donc
        avec chaque appel, jamais dans le client.
        """
        client = client_http_partage(self.base_url)
        try:
            return await appeler_json(
                client, methode, chemin, service=SERVICE, headers=self._entetes(), **kw
            )
        except IntegrationError as exc:
            raise traduire_erreur_sso(exc, contexte=contexte) from exc


def _ttl_introspection(introspection: Introspection) -> float:
    """30 s au plus, jamais au-delà de `exp` : au-delà, le jeton est mort de toute façon.

    Un `{"active": false}` ne reste que quelques secondes (cache négatif) : assez pour absorber
    les requêtes parallèles d'une page, pas davantage.
    """
    if not introspection.active:
        return CACHE_INTROSPECTION_NEGATIVE_TTL_SECONDES
    ttl = CACHE_INTROSPECTION_TTL_SECONDES
    if introspection.exp is not None:
        ttl = min(ttl, introspection.exp - time.time())
    return ttl


def _valider(modele: type[BaseModel], donnees: Any, *, contexte: str) -> Any:
    try:
        return modele.model_validate(donnees)
    except ValidationError as exc:
        # Une réponse hors contrat est une défaillance du service externe, pas une erreur
        # utilisateur : on ne devine aucun champ manquant (NFR-06).
        logger.error(
            "réponse ETIC Members hors contrat",
            extra={"service": SERVICE, "contexte": contexte, "modele": modele.__name__},
        )
        raise _erreur_service("reponse_hors_contrat", statut_amont=None) from exc
