"""Client du SSO ETIC Members (AUTH-01, AUTH-07).

Contrat **normatif** : `Docs/ETIC Members/AUTHENTICATION.md` (§2 identifiants d'application,
§3 flux SSO, §4 formes des messages, §5 sécurité, §6 erreurs). **Rien n'en est deviné ni
extrapolé.**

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
  jamais au-delà de `exp` — ce cache borne le délai de révocation.
"""

from __future__ import annotations

import hashlib
import logging
import time
from typing import TYPE_CHECKING, Any, Final
from urllib.parse import urlencode

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import get_settings
from app.core.errors import AppError, forbidden, unauthenticated
from app.integrations.base import IntegrationError, appeler_json, client_http

if TYPE_CHECKING:  # pragma: no cover - import de typage uniquement
    from app.integrations.annuaire import Officiers

logger = logging.getLogger(__name__)

#: Nom du service externe porté par les logs et les `IntegrationError` (NFR-08).
SERVICE: Final = "etic_members"

#: En-têtes d'authentification d'application (`AUTHENTICATION.md` §2.2).
EN_TETE_CODE_APPLICATION: Final = "X-Application-Code"
EN_TETE_SECRET_APPLICATION: Final = "X-Application-Secret"

CHEMIN_TOKEN: Final = "/api/ext/v1/sso/token"
CHEMIN_INTROSPECT: Final = "/api/ext/v1/sso/introspect"

#: Plafond du cache d'introspection (`AUTHENTICATION.md` §3.4, `ARCHITECTURE.md` §5.1).
CACHE_INTROSPECTION_TTL_SECONDES: Final = 30.0


# --------------------------------------------------------------------------------------
# Modèles — reflet exact des contrats de AUTHENTICATION.md §4
# --------------------------------------------------------------------------------------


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
    """Réponse `200` de `POST /api/ext/v1/sso/token` (`AUTHENTICATION.md` §4)."""

    model_config = ConfigDict(extra="ignore")

    access_token: str
    token_type: str
    expires_in: int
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


# --------------------------------------------------------------------------------------
# Traduction des erreurs — AUTHENTICATION.md §6 → enveloppe d'erreur ETIC Docs (§3.3)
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

    `AUTHENTICATION.md` §6 demande « vérifier la config, alerter ». Renvoyer un 401 à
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
    """Table de correspondance `AUTHENTICATION.md` §6 → enveloppe d'erreur d'ETIC Docs.

    `contexte` vaut `"token"` ou `"introspect"` : le même code HTTP n'a pas le même sens selon
    l'endpoint appelé. (Les erreurs de l'annuaire sont traduites par
    `integrations/annuaire.py`, qui en est le seul appelant.)

    | Situation amont | Réponse amont | Réponse ETIC Docs |
    |---|---|---|
    | Identifiants d'app absents/faux | `401` | `external_service_unavailable` 502 + alerte |
    | Application révoquée | `403` | `external_service_unavailable` 502 + alerte |
    | Code expiré / rejoué / `redirect_uri` différente | `400 invalid_grant` | `unauthenticated` 401, `details.action=relancer_authorize` |
    | Membre désactivé à l'échange | `403` | `forbidden` 403 |
    | Indisponibilité, timeout, 429, 5xx | — | `external_service_unavailable` 502 |
    """  # noqa: E501
    statut = getattr(erreur, "status", None)
    code_amont = (getattr(erreur, "code", "") or "").lower()

    if statut == 400:
        # `/sso/token` n'a qu'un seul 400 documenté : `invalid_grant` (code à usage unique).
        return unauthenticated(
            MESSAGE_INVALID_GRANT,
            raison="invalid_grant",
            action="relancer_authorize",
        )

    if statut == 401:
        return _erreur_configuration("identifiants_application_refuses", statut_amont=statut)

    if statut == 403:
        # `AUTHENTICATION.md` distingue « application révoquée » (§2.2) et « membre désactivé
        # à l'échange » (§6) — deux situations qui partagent le code 403. Seul `/sso/token`
        # met un membre en jeu ; ailleurs, un 403 ne peut venir que de l'application.
        vise_application = "app" in code_amont or contexte != "token"
        if vise_application:
            return _erreur_configuration("application_refusee", statut_amont=statut)
        return forbidden(MESSAGE_MEMBRE_DESACTIVE, raison="member_disabled")

    return _erreur_service("service_indisponible", statut_amont=statut)


# --------------------------------------------------------------------------------------
# Cache d'introspection — borne le délai de révocation (AUTHENTICATION.md §3.4)
# --------------------------------------------------------------------------------------

# Clé = SHA-256 du jeton, jamais le jeton lui-même : un dump mémoire, un `repr` accidentel ou
# un débogueur ne doivent pas exposer de jeton réutilisable.
_cache_introspection: dict[str, tuple[float, Introspection]] = {}


def _cle_cache(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def vider_cache_introspection() -> None:
    """Purge le cache d'introspection (état global — `ARCHITECTURE.md` §11)."""
    _cache_introspection.clear()


def _lire_cache(token: str) -> Introspection | None:
    entree = _cache_introspection.get(_cle_cache(token))
    if entree is None:
        return None
    expire_a, introspection = entree
    if time.monotonic() >= expire_a:
        _cache_introspection.pop(_cle_cache(token), None)
        return None
    return introspection


def _ecrire_cache(token: str, introspection: Introspection) -> None:
    ttl = CACHE_INTROSPECTION_TTL_SECONDES
    if introspection.exp is not None:
        # Jamais au-delà de `exp` : au-delà, le jeton est mort de toute façon.
        ttl = min(ttl, introspection.exp - time.time())
    if ttl <= 0:
        return
    _cache_introspection[_cle_cache(token)] = (time.monotonic() + ttl, introspection)


# --------------------------------------------------------------------------------------
# Client
# --------------------------------------------------------------------------------------


class EticMembersClient:
    """Client serveur-à-serveur de l'API externe d'ETIC Members.

    Les réglages sont lus à la construction (`ETIC_MEMBERS_API`,
    `ETIC_MEMBERS_AUTHORIZE_URL`, `ETIC_APP_CODE`, `ETIC_APP_SECRET`) ; l'instance est donc
    jetable et sans état, à l'exception du cache d'introspection qui est partagé au niveau du
    module (le délai de révocation ne doit pas dépendre du nombre d'instances).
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

    def url_authorize(self, redirect_uri: str, state: str) -> str:
        """URL de redirection navigateur vers `/authorize` (`AUTHENTICATION.md` §3.2).

        `redirect_uri` doit être **identique octet pour octet** à celui envoyé plus tard à
        `/sso/token` : c'est la valeur brute qui est mémorisée en session (voir
        `auth.session.demarrer_flux_sso`), l'encodage n'ayant lieu qu'ici.
        """
        requete = urlencode(
            {"app": self.code_application, "redirect_uri": redirect_uri, "state": state}
        )
        separateur = "&" if "?" in self.url_authorize_base else "?"
        return f"{self.url_authorize_base}{separateur}{requete}"

    async def echanger_code(self, code: str, redirect_uri: str) -> JetonSSO:
        """Échange le code d'autorisation contre un jeton (`POST /api/ext/v1/sso/token`).

        Le code est à **usage unique** et vit ~60 s : le rejouer — même après un échec —
        répond `400 invalid_grant`, traduit ici en 401 explicite invitant à relancer
        `/authorize` (`details.action = "relancer_authorize"`).

        `redirect_uri` doit être **identique octet pour octet** à celui de `/authorize`.
        """
        donnees = await self._appeler(
            "POST",
            CHEMIN_TOKEN,
            contexte="token",
            json={"code": code, "redirect_uri": redirect_uri},
        )
        return _valider(JetonSSO, donnees, contexte="token")

    async def introspecter(self, token: str) -> Introspection:
        """Valide un jeton (`POST /api/ext/v1/sso/introspect`) — réponse toujours `200`.

        La révocation passe par ici, pas par `exp` : on introspecte à chaque requête, avec un
        cache mémoire de **30 s maximum et jamais au-delà de `exp`**. Ce cache borne le délai
        de révocation : un membre désactivé est coupé au plus tard 30 s après.

        `{"active": false}` n'est pas une erreur de transport : l'endpoint n'est
        volontairement pas un oracle de validité. L'appelant purge la session et repasse par
        `/authorize`.
        """
        mise_en_cache = _lire_cache(token)
        if mise_en_cache is not None:
            return mise_en_cache

        donnees = await self._appeler(
            "POST",
            CHEMIN_INTROSPECT,
            contexte="introspect",
            json={"token": token},
        )
        introspection = _valider(Introspection, donnees, contexte="introspect")
        _ecrire_cache(token, introspection)
        return introspection

    @staticmethod
    def vider_cache() -> None:
        """Alias de `vider_cache_introspection` (confort pour les tests)."""
        vider_cache_introspection()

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
        par `integrations/base.py` — aucun appel externe sans timeout (NFR-07).
        """
        async with client_http(base_url=self.base_url, headers=self._entetes()) as client:
            try:
                return await appeler_json(client, methode, chemin, service=SERVICE, **kw)
            except IntegrationError as exc:
                raise traduire_erreur_sso(exc, contexte=contexte) from exc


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
