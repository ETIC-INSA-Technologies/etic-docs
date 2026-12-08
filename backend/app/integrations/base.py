"""Socle des appels sortants — le SEUL endroit du projet qui construit un client HTTP.

`ARCHITECTURE.md` §6. Trois garanties, toutes issues d'exigences du cahier :

- **NFR-07** — aucun appel externe sans timeout. Le timeout n'est pas un paramètre optionnel de
  `client_http` : il est toujours posé depuis `EXTERNAL_TIMEOUT_SECONDS`. Un appel sans timeout
  bloque un worker jusqu'à épuisement du pool, et la panne d'un tiers devient la nôtre.
- **NFR-06** — toute défaillance devient une `IntegrationError` **portant le nom du service**,
  traduite au bord en `AppError("external_service_unavailable", …, 502)`. L'état dégradé est
  lisible, aucune écriture partielle n'est passée sous silence.
- **NFR-08** — journalisation structurée portant `service=` et le `correlation_id` de la requête.
  **Jamais** de jeton ni de secret dans les logs. D'un refus, le **motif** est gardé
  (`motif_amont`) : le message d'erreur que le service écrit, tel quel, sur une ligne, tronqué,
  query strings et jetons `Bearer` masqués. Il suit l'erreur jusqu'aux logs, au journal des
  erreurs et aux détails de l'erreur exposée (cahier NFR-06) : une cause ne se devine jamais au
  seul statut HTTP ni à un mot-clé du texte.

Politique de retries (`tenacity`) : on rejoue ce qui a une chance d'aboutir — timeout, erreur
réseau, `429`, `5xx` — avec backoff exponentiel + jitter (le jitter évite que N workers rejouent
en cœur sur un tiers déjà à genoux) et respect de `Retry-After`. On ne rejoue **jamais** un `4xx`
métier : une erreur de contrat ne guérit pas en la répétant, et rejouer une écriture refusée peut
être destructeur.
"""

from __future__ import annotations

import asyncio
import email.utils
import functools
import logging
import os
import re
import ssl
import time
from collections.abc import Callable
from typing import Any, Final

import certifi
import httpx
from etic_auth import STATUTS_REESSAYABLES, reessayable
from tenacity import (
    AsyncRetrying,
    RetryCallState,
    retry_if_exception_type,
    stop_after_attempt,
    stop_before_delay,
    wait_exponential_jitter,
)

from app.core import libelles
from app.core.config import get_settings
from app.core.errors import AppError, external_service_unavailable
from app.core.horloge import en_utc, maintenant
from app.core.logging import HORS_JOURNAL_ERREURS, get_correlation_id, masquer_query_strings

logger = logging.getLogger(__name__)

#: Plafond appliqué à un `Retry-After` : un tiers ne doit pas pouvoir immobiliser un worker.
PLAFOND_RETRY_AFTER_SECONDES: Final[float] = 60.0

#: Durée pendant laquelle une connexion inactive du pool est gardée ouverte. Le défaut de httpx
#: (5 s) est plus court que l'intervalle entre deux clics d'un utilisateur : chaque appel
#: repayait une poignée de main TCP + TLS. Dimensionnée sur l'usage réel de la carte HubSpot,
#: ouverte à quelques minutes d'intervalle et non en rafale : à 30 s, presque chaque ouverture
#: retrouvait un pool vide vers HubSpot et vers ETIC Members. 150 s reste sous le délai
#: d'inactivité de Traefik (180 s), devant ETIC Members. Si un tiers ferme malgré tout une
#: connexion, httpx l'écarte à la reprise, et un échec au moment exact de l'envoi est une erreur
#: réseau, rejouée par `appeler_json`.
KEEPALIVE_SECONDES: Final[float] = 150.0

#: Noms de service utilisés dans les logs et dans `IntegrationError.service` (NFR-08).
SERVICE_HUBSPOT: Final[str] = "hubspot"
SERVICE_DRIVE: Final[str] = "drive"
SERVICE_ANNUAIRE: Final[str] = "annuaire"
#: Prestataire de signature électronique (`integrations/signature/`) : un nom neutre, qui ne
#: change pas avec le prestataire (INT-06).
SERVICE_SIGNATURE: Final[str] = "signature"
#: Espace de travail Slack de la Junior-Entreprise (`integrations/slack.py`).
SERVICE_SLACK: Final[str] = "slack"

#: En-têtes d'authentification d'application d'ETIC Members (`AUTHENTICATION.md` §2.2), portés
#: par l'annuaire (`integrations/annuaire.py`) ; le SSO a les siens (`etic_auth`).
EN_TETE_CODE_APPLICATION: Final = "X-Application-Code"
EN_TETE_SECRET_APPLICATION: Final = "X-Application-Secret"

#: Budget d'un appel, tentatives et attentes comprises, qui **bloque une requête
#: utilisateur** (annuaire et liage, lectures HubSpot de la carte). Au-delà, un
#: `502` lisible vaut mieux qu'une requête que le navigateur — ou la carte, qui abandonne au bout
#: de 15 s — abandonnera de lui-même (`appeler_json`, paramètre `budget_secondes`).
BUDGET_APPEL_INTERACTIF_SECONDES: Final = 8.0

#: Délai plancher d'une tentative lancée en fin de budget : plus court, elle échouerait à coup
#: sûr sans rien apprendre.
_DELAI_TENTATIVE_MIN: Final = 1.0

#: Nombre maximal d'entrées d'un `CacheCourt`. Une entrée expirée n'est retirée que relue ou
#: chassée : sans plafond, les jetons d'utilisateurs partis s'accumuleraient pour la vie du
#: processus.
CACHE_TAILLE_MAX: Final = 10_000

_USER_AGENT: Final[str] = "ETIC-Docs/1.0 (+https://docs.etic-insa.com)"

# Statuts rejoués (`STATUTS_REESSAYABLES`, surcharge, panne transitoire, redémarrage) et, pour
# l'annuaire, la décision entière du transport d'`etic_auth` (`reessayable`) : jamais un
# `error.code` de `CODES_DEFINITIFS` (sa configuration, `AUTHENTICATION.md`, `PATCH /me`), et un
# `4xx` sans son enveloppe d'erreur rejoué comme une panne. L'annuaire est le seul service à
# lire ainsi l'`error.code`. Les constantes de budget, de plafond et de keep-alive
# d'`etic_auth` ne sont pas importées : ici elles règlent aussi HubSpot, Drive, la signature et
# Slack, pas le seul ETIC Members.


class IntegrationError(Exception):
    """Échec d'un appel à un service externe, **identifié par son service** (NFR-08).

    `code` est un code machine stable (`timeout`, `network_error`, `http_500`, `forbidden`…) ;
    `message` est destiné aux logs et à la traduction en message utilisateur français.

    Quand le tiers répond dans l'enveloppe `{"error": {"code", "message", "details?"}}` (ETIC
    Members), `code` est **son** `error.code` (`invalid_grant`, `server_misconfigured`…),
    `message_amont` son `error.message` et `details` ses `error.details` : c'est sur eux, et non
    sur le seul statut HTTP, que l'appelant décide.

    `corps` porte le corps décodé d'un refus `4xx`, quelle que soit son enveloppe (HubSpot n'a
    pas celle d'ETIC Members), pour le client qui connaît son contrat : jamais journalisé.

    `refus` est l'erreur d'API d'un refus que le client a reconnu et rédigé (un réglage à
    corriger plutôt qu'une panne) : `traduire_en_app_error` la rend au lieu du `502`.

    `motif` est le motif d'un refus tel que le service l'écrit, nettoyé (`motif_amont`) : un
    client qui précise l'erreur le recopie (`IntegrationError.preciser`).
    """

    #: Posé par une sous-classe qui sait quoi dire du refus.
    refus: AppError | None = None

    #: Vrai une fois l'échec inscrit au journal des erreurs (`signaler_acces_refuse`) : le `502`
    #: ou le log qui en découle ne l'y réinscrit pas.
    journalisee: bool = False

    def __init__(
        self,
        service: str,
        code: str,
        message: str,
        status: int | None = None,
        details: dict[str, Any] | None = None,
        message_amont: str | None = None,
        corps: Any = None,
        motif: str | None = None,
    ) -> None:
        super().__init__(f"{service}: {code} - {message}")
        self.service = service
        self.code = code
        self.message = message
        self.status = status
        self.details = details or {}
        self.message_amont = message_amont
        self.corps = corps
        self.motif = motif if motif is not None else nettoyer_motif(message_amont)

    def preciser(self, code: str, message: str) -> IntegrationError:
        """Même échec, rédigé par le client qui connaît son contrat : statut, motif, message et
        corps du service suivent — rien de ce qu'il a écrit ne se perd."""
        precisee = IntegrationError(
            self.service,
            code,
            message,
            self.status,
            self.details,
            self.message_amont,
            self.corps,
            self.motif,
        )
        precisee.refus = self.refus
        precisee.journalisee = self.journalisee
        return precisee

    @property
    def acces_refuse(self) -> bool:
        """`403` : le tiers refuse l'accès — un droit ou un scope manquant, qui se corrige dans
        un réglage et ne passe pas en réessayant."""
        return self.status == 403

    @property
    def issue_incertaine(self) -> bool:
        """L'appel a pu aboutir chez le tiers malgré l'erreur : pas de réponse lisible (délai,
        réseau, réponse hors contrat — statut `None`) ou un `5xx`. Un refus net (`4xx`, ou refus
        rendu avec un `200`) n'a rien créé. Une création non rejouée cherche alors son résultat
        avant de conclure."""
        return self.status is None or self.status >= 500

    @property
    def contexte_journal(self) -> dict[str, Any]:
        """Les seuls champs d'un échec qui partent dans un log (NFR-08) : service, code, statut,
        motif nettoyé du service, et son code précis et sa référence s'il les donne."""
        return {
            "service": self.service,
            "code": self.code,
            "status": self.status,
            "motif_amont": self.motif,
            **self.precisions_service,
        }

    @property
    def precisions_service(self) -> dict[str, Any]:
        """Ce que le service ajoute à son refus : son code précis (`code_service`, rangé par le
        client du service, signature comprise) et la référence de la requête à donner à son
        support (`reference_service` : `correlationId` de HubSpot, `request_id` d'Anthropic)."""
        precisions: dict[str, Any] = {}
        if (code := self.details.get("code_service")) is not None:
            precisions["code_service"] = code
        reference = self.details.get("correlationId") or self.details.get("request_id")
        if isinstance(reference, str) and reference:
            precisions["reference_service"] = reference
        return precisions

    @property
    def cause(self) -> str:
        """La cause d'un refus telle que le service la donne, à suivre « … refusé (HTTP n) »."""
        return f" : « {self.motif} »" if self.motif else ", sans en donner le motif"


#: Code d'une réponse reçue mais hors contrat : JSON attendu, champ absent, statut inconnu.
CODE_REPONSE_INVALIDE: Final[str] = "invalid_response"


def reponse_hors_contrat(
    service: str, chemin: str, raison: str, status: int | None = None
) -> IntegrationError:
    """L'échec d'une réponse lisible mais hors contrat — message pour les journaux seulement."""
    return IntegrationError(
        service, CODE_REPONSE_INVALIDE, f"Réponse hors contrat sur {chemin} : {raison}.", status
    )


#: Statuts d'un refus d'accès d'ETIC Docs lui-même : jeton invalide (`401`), droit manquant
#: (`403`). Ni l'un ni l'autre ne passe en réessayant ; un administrateur corrige un réglage.
STATUTS_ACCES_REFUSE: Final[frozenset[int]] = frozenset({401, 403})

#: Qui veut savoir qu'un tiers refuse l'accès d'ETIC Docs : les alertes Slack (INT-13,
#: `services/notifications_slack.py`), qui s'abonnent à leur import — `integrations` ne dépend
#: pas des services (`ARCHITECTURE.md` §2).
_observateurs_acces_refuse: list[Callable[[IntegrationError], None]] = []


def observer_acces_refuse(observateur: Callable[[IntegrationError], None]) -> None:
    """Abonne `observateur` aux refus d'accès définitifs (une seule fois par observateur)."""
    if observateur not in _observateurs_acces_refuse:
        _observateurs_acces_refuse.append(observateur)


def signaler_acces_refuse(erreur: IntegrationError) -> None:
    """Prévient les observateurs d'un refus d'accès **définitif** — appelé par le client qui le
    constate, une fois ses propres reprises épuisées (un `401` que le prestataire de signature
    guérit en renouvelant son jeton n'en est pas un). Ne lève jamais.

    Seul échec d'un client inscrit au journal des erreurs, et ici : un réglage à corriger, que
    l'appelant rattrape parfois sans rien en dire (sources partielles). Ce qui suit ne l'y
    réinscrit pas (`journalisee`). Un client qui précise lui-même le refus (annuaire,
    signature électronique) passe `signaler_refus=False` à `appeler_json` et signale
    l'erreur précisée : son diagnostic est celui qu'on lit au journal."""
    if not erreur.journalisee:
        logger.warning(
            "integration.acces_refuse",
            extra={
                "service": erreur.service,
                "code": erreur.code,
                "status": erreur.status,
                # Notre message, et le motif du service.
                "detail": erreur.message,
                "motif_amont": erreur.motif,
            },
        )
        erreur.journalisee = True
    for observateur in list(_observateurs_acces_refuse):
        try:
            observateur(erreur)
        except Exception:
            logger.exception(
                "observateur de refus d'accès en échec", extra={"service": erreur.service}
            )


def traduire_en_app_error(
    exc: IntegrationError, message: str | None = None, **details: Any
) -> AppError:
    """Traduit une défaillance d'intégration en erreur d'API `502` (NFR-06).

    À appeler **au bord** (routeur ou gestionnaire d'exception), ou par un service qui rédige
    lui-même la cause (`message`, et ses `details` : statut, étape…) : le détail exposé se
    limite au nom du service, au code machine, au statut et au motif nettoyé du service
    (`motif_service`), et à ce que l'appelant ajoute — ni jeton, ni URL signée, ni corps de
    réponse brut. Sans message de l'appelant, un refus net (`4xx`) se dit refus, pas panne :
    réessayer n'y changerait rien. Un refus que le client a rédigé (`exc.refus`) est rendu tel
    quel, à la place du message de l'appelant : il en dit plus.
    """
    if exc.status is not None and "statut" not in details:
        details.setdefault("statut_service", exc.status)
    if exc.motif:
        details.setdefault("motif_service", exc.motif)
    for cle, valeur in exc.precisions_service.items():
        details.setdefault(cle, valeur)
    if message is None and exc.status is not None and 400 <= exc.status < 500:
        libelle = libelles.libelle(libelles.SERVICES_EXTERNES, exc.service)
        message = f"{libelle} a refusé la demande (HTTP {exc.status}){exc.cause}."
    erreur = exc.refus or external_service_unavailable(
        message, service=exc.service, raison=exc.code, **details
    )
    erreur.journalisee = exc.journalisee
    # Notre message et le motif nettoyé du service, pour le journal des erreurs.
    erreur.diagnostic = f"{exc.message} Motif : {exc.motif}" if exc.motif else exc.message
    return erreur


def timeout_externe() -> float:
    """Timeout (secondes) de tout appel sortant — `EXTERNAL_TIMEOUT_SECONDS` (NFR-07)."""
    return get_settings().EXTERNAL_TIMEOUT_SECONDS


def max_retries_externe() -> int:
    """Nombre de tentatives **supplémentaires** — `EXTERNAL_MAX_RETRIES` (NFR-07)."""
    return get_settings().EXTERNAL_MAX_RETRIES


@functools.cache
def contexte_tls() -> ssl.SSLContext:
    """Contexte TLS de tous les clients sortants, construit **une fois** par processus.

    Même magasin de certificats que le défaut de httpx (`SSL_CERT_FILE`, `SSL_CERT_DIR`, sinon
    certifi) : c'est son chargement qui coûte, ~12 ms de CPU, et httpx le refait à chaque client
    si on le laisse faire. Un `SSLContext` est fait pour être partagé entre connexions.
    """
    if fichier := os.environ.get("SSL_CERT_FILE"):
        return ssl.create_default_context(cafile=fichier)
    if dossier := os.environ.get("SSL_CERT_DIR"):
        return ssl.create_default_context(capath=dossier)
    return ssl.create_default_context(cafile=certifi.where())


def client_http(
    base_url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float | None = None,
) -> httpx.AsyncClient:
    """Construit le client HTTP sortant — **timeout toujours posé** (NFR-07).

    `timeout` n'existe que pour les tests et les appels notoirement lents ; il n'a pas de valeur
    « désactivé ». Le client renvoyé doit être fermé par l'appelant (`async with` ou `aclose()`).
    """
    delai = timeout_externe() if timeout is None else float(timeout)
    entetes = {"User-Agent": _USER_AGENT, "Accept": "application/json"}
    entetes.update(headers or {})
    return httpx.AsyncClient(
        base_url=base_url,
        headers=entetes,
        timeout=httpx.Timeout(delai),
        follow_redirects=False,
        limits=httpx.Limits(keepalive_expiry=KEEPALIVE_SECONDES),
        verify=contexte_tls(),
    )


# Clients partagés, un par base d'URL, rattachés à la boucle d'événements qui les a créés : un
# `AsyncClient` et son pool ne peuvent pas changer de boucle. En production il n'y en a qu'une ;
# la suite de tests en ouvre plusieurs, et un changement de boucle repart simplement de zéro.
_boucle_clients_partages: asyncio.AbstractEventLoop | None = None
_clients_partages: dict[str, httpx.AsyncClient] = {}


def client_http_partage(base_url: str) -> httpx.AsyncClient:
    """Client **longue durée** pour un service appelé à chaque requête — ne pas le fermer.

    `client_http` ouvre un pool neuf à chaque appel, donc une connexion TCP + une poignée de main
    TLS par appel sortant. C'est acceptable pour un appel ponctuel, pas pour ETIC Members
    (annuaire et liage) ni pour HubSpot, sollicités à chaque requête de l'admin ou
    à chaque ouverture de la carte : ce client réutilise ses connexions (keep-alive) d'un appel à
    l'autre. Drive, qui ne passe pas par `httpx`, n'est pas concerné.

    Il ne porte **aucun en-tête d'authentification** : un client partagé entre plusieurs appelants
    ne doit pas pouvoir prêter les identifiants de l'un à l'autre. Chaque appel passe les siens
    (`appeler_json(..., headers=...)`). Fermeture : `fermer_clients_partages()`, au `lifespan`.
    """
    global _boucle_clients_partages
    boucle = asyncio.get_running_loop()
    if boucle is not _boucle_clients_partages:
        # Les clients d'une boucle disparue ne peuvent plus être fermés proprement : on les
        # abandonne. Cela n'arrive qu'entre deux tests.
        _clients_partages.clear()
        _boucle_clients_partages = boucle
    client = _clients_partages.get(base_url)
    if client is None or client.is_closed:
        client = client_http(base_url)
        _clients_partages[base_url] = client
    return client


async def fermer_clients_partages() -> None:
    """Ferme les clients partagés (arrêt de l'application) — sans effet s'il n'y en a aucun."""
    global _boucle_clients_partages
    clients = list(_clients_partages.values())
    _clients_partages.clear()
    _boucle_clients_partages = None
    for client in clients:
        await client.aclose()


class CacheCourt[V]:
    """Cache mémoire à durée de vie par entrée, **borné** à `CACHE_TAILLE_MAX` entrées.

    Instancié au niveau du **module** appelant et non de l'instance du client : les clients
    sont reconstruits à chaque requête, un cache d'instance ne servirait jamais — et la fraîcheur
    d'une donnée (annuaire, définitions HubSpot) ne doit pas dépendre du nombre d'instances.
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
        instant = time.monotonic()
        for cle in [c for c, (expire_a, _) in self._entrees.items() if expire_a <= instant]:
            del self._entrees[cle]
        # Toujours plein : les plus anciennes écritures partent d'abord (ordre d'insertion).
        while len(self._entrees) >= self._taille_max:
            del self._entrees[next(iter(self._entrees))]


class _ErreurReessayable(Exception):  # noqa: N818 — nommage métier en français (ARCHITECTURE.md §3.1)
    """Enveloppe interne : porte l'`IntegrationError` finale et l'éventuel `Retry-After`."""

    def __init__(self, cause: IntegrationError, retry_after: float | None = None) -> None:
        super().__init__(str(cause))
        self.cause = cause
        self.retry_after = retry_after


_ATTENTE_BASE = wait_exponential_jitter(multiplier=0.5, max=8.0, jitter=0.5)


def _attente(retry_state: RetryCallState) -> float:
    """Backoff exponentiel + jitter, sauf si le tiers a dit combien de temps attendre.

    Un `Retry-After` est une instruction explicite du service : la respecter évite de creuser sa
    surcharge (et, côté annuaire ETIC Members, de se faire rate-limiter davantage — `§4`).
    """
    exc = retry_state.outcome.exception() if retry_state.outcome else None
    if isinstance(exc, _ErreurReessayable) and exc.retry_after is not None:
        return min(exc.retry_after, PLAFOND_RETRY_AFTER_SECONDES)
    return _ATTENTE_BASE(retry_state)


def _retry_after_secondes(reponse: httpx.Response) -> float | None:
    """Interprète `Retry-After` dans ses deux formes normalisées (delta-seconds ou HTTP-date)."""
    brut = reponse.headers.get("Retry-After")
    if not brut:
        return None
    brut = brut.strip()
    try:
        return max(0.0, float(brut))
    except ValueError:
        pass
    try:
        echeance = email.utils.parsedate_to_datetime(brut)
    except (TypeError, ValueError):
        return None
    if echeance is None:
        return None
    return max(0.0, (en_utc(echeance) - maintenant()).total_seconds())


def _code_erreur_client(status: int) -> str:
    """Code machine stable pour un `4xx` : lisible dans les logs et testable."""
    return {
        400: "bad_request",
        401: "unauthorized",
        403: "forbidden",
        404: "not_found",
        409: "conflict",
        413: "payload_too_large",
        422: "unprocessable_entity",
    }.get(status, f"http_{status}")


def lire_enveloppe_erreur(
    corps: Any, service: str
) -> tuple[str | None, str | None, dict[str, Any]]:
    """`(code, message, details)` de l'enveloppe `{"error": {…}}` d'un corps décodé (`_corps`),
    ou `(None, None, {})`.

    Seul un `error.code` **textuel** est retenu : l'enveloppe de Google (`{"error": {"code":
    404, …}}`) porte un entier, qui n'est pas un code machine au sens de ce module. Le corps
    n'est jamais journalisé ici (NFR-08) : il reste sur l'exception, à la discrétion de
    l'appelant qui connaît son contrat. L'enveloppe propre à HubSpot n'est lue que pour lui :
    les autres services gardent la seule lecture de `{"error": {…}}`.
    """
    if service == SERVICE_HUBSPOT and isinstance(corps, dict) and _enveloppe_hubspot(corps):
        return None, _message_hubspot(corps), _details_hubspot(corps)
    erreur = corps.get("error") if isinstance(corps, dict) else None
    if not isinstance(erreur, dict):
        return None, None, {}
    code = erreur.get("code")
    message = erreur.get("message")
    details = erreur.get("details")
    return (
        code if isinstance(code, str) and code else None,
        message if isinstance(message, str) else None,
        details if isinstance(details, dict) else {},
    )


#: Champs documentés d'une erreur HubSpot gardés en détail : sa catégorie (`VALIDATION_ERROR`,
#: `MISSING_SCOPES`…), la limite atteinte d'un `429` (`errorType`, `policyName`) et
#: l'identifiant à donner à son support (`correlationId`).
_CHAMPS_HUBSPOT: Final[tuple[str, ...]] = ("category", "errorType", "policyName", "correlationId")


def _enveloppe_hubspot(corps: dict[str, Any]) -> bool:
    """`{"status": "error", "message", "category", "errors"?, "correlationId"}` — tous ses
    champs sont facultatifs selon la documentation de HubSpot (« Error handling »)."""
    return corps.get("status") == "error" or isinstance(corps.get("category"), str)


def _message_hubspot(corps: dict[str, Any]) -> str | None:
    """Le message de l'erreur, puis ceux de ses `errors[]` qui en disent plus : le message
    général d'un refus (« Batch input failed ») ne nomme pas le champ en cause."""
    erreurs = corps.get("errors")
    erreurs = erreurs[:5] if isinstance(erreurs, list) else []
    messages: list[str] = []
    for valeur in (
        corps.get("message"),
        *[e.get("message") for e in erreurs if isinstance(e, dict)],
    ):
        if isinstance(valeur, str) and valeur.strip() and valeur.strip() not in messages:
            messages.append(valeur.strip())
    return " ; ".join(messages) or None


def _details_hubspot(corps: dict[str, Any]) -> dict[str, Any]:
    return {cle: corps[cle] for cle in _CHAMPS_HUBSPOT if isinstance(corps.get(cle), str)}


def _corps(reponse: httpx.Response) -> Any:
    """Corps JSON décodé d'une réponse, ou `None` s'il n'en est pas."""
    try:
        return reponse.json()
    except ValueError:
        return None


#: Longueur gardée d'un motif : assez pour le diagnostic, jamais un corps entier.
LONGUEUR_MAX_MOTIF: Final[int] = 500
#: Clés où un service écrit le motif d'un refus, dans l'ordre de préférence. Aucun format n'est
#: supposé : la première clé textuelle trouvée, à toute profondeur, l'emporte.
_CLES_MOTIF: Final[tuple[str, ...]] = (
    "message",
    "error_message",
    "error_description",
    "description",
    "detail",
    "reason",
    "error",
    "errors",
)
#: Un corps non JSON qui est une page HTML (proxy, routeur) : rien d'utile à citer.
_HTML: Final[re.Pattern[str]] = re.compile(r"^\s*<", re.ASCII)


def _texte_motif(valeur: Any, profondeur: int = 0) -> str | None:
    if profondeur > 4:
        return None
    if isinstance(valeur, str):
        return valeur.strip() or None
    if isinstance(valeur, dict):
        for cle in _CLES_MOTIF:
            if (texte := _texte_motif(valeur.get(cle), profondeur + 1)) is not None:
                return texte
        return None
    if isinstance(valeur, list):
        textes = [t for v in valeur[:5] if (t := _texte_motif(v, profondeur + 1)) is not None]
        return " ; ".join(textes) or None
    return None


def nettoyer_motif(texte: str | None) -> str | None:
    """Le texte du service tel quel, sur une ligne, `LONGUEUR_MAX_MOTIF` caractères au plus,
    query strings et jetons `Bearer` masqués (NFR-08) ; `None` si rien ne reste."""
    if not texte:
        return None
    # Coupé avant le nettoyage : une page d'erreur de plusieurs Mo n'est ni recopiée ni
    # parcourue par les expressions de masquage pour n'en garder que le début.
    motif = masquer_query_strings(" ".join(texte.lstrip()[: 4 * LONGUEUR_MAX_MOTIF].split()))
    if not motif:
        return None
    if len(motif) > LONGUEUR_MAX_MOTIF:
        motif = motif[: LONGUEUR_MAX_MOTIF - 1] + "…"
    return motif


def motif_amont(reponse: httpx.Response, corps: Any, message_amont: str | None) -> str | None:
    """Le motif qu'un service écrit dans sa réponse d'erreur : le message de son enveloppe, la
    première clé de motif de son JSON, ou le début d'un corps texte (pas une page HTML)."""
    texte = message_amont or _texte_motif(corps)
    if texte is None and corps is None and not _HTML.match(reponse.text):
        texte = reponse.text
    return nettoyer_motif(texte)


def _journaliser(niveau: int, evenement: str, service: str, **champs: Any) -> None:
    """Log structuré (NFR-08) : jamais de jeton, de secret ni de corps de réponse.

    Logs du conteneur seulement (`HORS_JOURNAL_ERREURS`) : l'échec n'est un incident que selon
    ce qu'en fait l'appelant — un `404` attendu, un `not_in_channel` qu'il guérit n'en sont pas.
    C'est lui qui l'inscrit au journal des erreurs, avec son contexte, ou le `502` qui en sort."""
    logger.log(
        niveau,
        evenement,
        extra={
            "service": service,
            "correlation_id": get_correlation_id(),
            HORS_JOURNAL_ERREURS: True,
            **champs,
        },
    )


def _journaliser_echec(erreur: IntegrationError, methode: str, chemin: str, **champs: Any) -> None:
    """Échec définitif d'un appel : rejeux épuisés, ou erreur qui ne se rejoue pas."""
    _journaliser(
        logging.ERROR,
        "integration.echec",
        erreur.service,
        methode=methode,
        chemin=chemin,
        code=erreur.code,
        status=erreur.status,
        # Notre message, et le motif du service. Clé `detail` :
        # `message` est réservée par `LogRecord`.
        detail=erreur.message,
        motif_amont=erreur.motif,
        **champs,
    )


async def _appel_unique(
    client: httpx.AsyncClient,
    methode: str,
    chemin: str,
    *,
    service: str,
    signaler_refus: bool,
    lecture: Callable[[httpx.Response], Any] | None = None,
    **kw: Any,
) -> Any:
    """Une tentative : exécute, classe le résultat, décode le JSON — ou le lit par `lecture`."""
    try:
        reponse = await client.request(methode, chemin, **kw)
    except httpx.TimeoutException as exc:
        raise _ErreurReessayable(
            IntegrationError(service, "timeout", f"Délai dépassé sur {methode} {chemin}.")
        ) from exc
    except httpx.HTTPError as exc:
        # Erreur réseau / TLS / DNS : transitoire dans la majorité des cas, on rejoue.
        raise _ErreurReessayable(
            IntegrationError(
                service,
                "network_error",
                f"Erreur réseau sur {methode} {chemin}: {type(exc).__name__}.",
            )
        ) from exc

    status = reponse.status_code
    panne = status in STATUTS_REESSAYABLES or status >= 500
    corps: Any = None
    motif: str | None = None
    code_amont, message_amont, details_amont = None, None, {}
    if status >= 400:
        corps = _corps(reponse)
        code_amont, message_amont, details_amont = lire_enveloppe_erreur(corps, service)
        motif = motif_amont(reponse, corps, message_amont)
    rejouer = reessayable(status, code_amont) if service == SERVICE_ANNUAIRE else panne
    if rejouer or panne:
        # Rejoué hors panne : un `4xx` sans l'enveloppe d'ETIC Members (annuaire), venu d'un
        # intermédiaire (le routeur pendant un redéploiement). Rendu sans statut, comme un délai
        # dépassé : il ne dit rien du contrat (ni membre inconnu, ni refus de configuration).
        erreur = IntegrationError(
            service,
            code_amont or f"http_{status}",
            f"Réponse {status} sur {methode} {chemin}.",
            status if panne else None,
            details_amont,
            message_amont,
            corps,
            motif,
        )
        if not rejouer:
            # Annuaire : panne qui ne guérit pas (`CODES_DEFINITIFS`, sa configuration).
            _journaliser_echec(erreur, methode, chemin)
            raise erreur
        raise _ErreurReessayable(erreur, retry_after=_retry_after_secondes(reponse))
    if status >= 400:
        # 4xx métier : erreur de contrat (scope, champ inconnu, ressource absente). La rejouer
        # ne peut pas la corriger et masquerait le vrai défaut.
        code = code_amont or _code_erreur_client(status)
        _journaliser(
            logging.WARNING,
            "integration.erreur_client",
            service,
            methode=methode,
            chemin=chemin,
            status=status,
            code=code,
            motif_amont=motif,
        )
        erreur = IntegrationError(
            service,
            code,
            f"Réponse {status} sur {methode} {chemin}.",
            status,
            details_amont,
            message_amont,
            corps,
            motif,
        )
        if signaler_refus and status in STATUTS_ACCES_REFUSE:
            signaler_acces_refuse(erreur)
        raise erreur

    if lecture is not None:
        return lecture(reponse)
    if status == 204 or not reponse.content:
        return None
    try:
        return reponse.json()
    except ValueError as exc:
        raise reponse_hors_contrat(service, f"{methode} {chemin}", "JSON attendu", status) from exc


async def appeler_json(
    client: httpx.AsyncClient,
    methode: str,
    chemin: str,
    *,
    service: str,
    rejouable: bool = True,
    budget_secondes: float | None = None,
    signaler_refus: bool = True,
    lecture: Callable[[httpx.Response], Any] | None = None,
    **kw: Any,
) -> Any:
    """Appel JSON sortant avec retries bornés — point de passage unique (NFR-06, NFR-07).

    `lecture` : ce qu'une réponse `2xx` rend, au lieu de son JSON — un fichier binaire (la photo
    d'un membre, `integrations/annuaire.py`). Les échecs se classent et se rejouent pareil.

    Un refus d'accès (`401`, `403`) est signalé aux observateurs (`signaler_acces_refuse`), sauf
    `signaler_refus=False` : l'appelant le guérit lui-même (jeton renouvelé) ou le refus tient à
    l'utilisateur, pas à ETIC Docs (liage, au nom du membre).

    Rejoue les timeouts, erreurs réseau, `429` et `5xx` (`EXTERNAL_MAX_RETRIES` tentatives
    supplémentaires, backoff exponentiel + jitter, `Retry-After` respecté), sauf un `5xx` dont
    l'`error.code` dit une panne qui ne guérit pas (`CODES_DEFINITIFS`). Ne rejoue **jamais**
    un `4xx` métier ; l'annuaire rejoue un `4xx` sans l'enveloppe d'ETIC Members, venu d'un
    intermédiaire, et le rend sans statut s'il persiste. Toute défaillance sort en
    `IntegrationError(service=…)`.

    `rejouable=False` désactive le rejeu pour un appel **non idempotent**, c'est-à-dire dont la
    première tentative a déjà consommé quelque chose côté serveur — une création de canal Slack,
    un envoi en signature : un timeout survenu après que le serveur a agi, suivi d'un rejeu,
    créerait un doublon ou échouerait autrement, en masquant la vraie cause.

    `budget_secondes` borne l'appel, tentatives et attentes comprises : aucune tentative n'est
    lancée si l'attente qui la précède dépasserait le budget, et, sauf `timeout` imposé par
    l'appelant (un transfert de fichier), chaque tentative a pour délai le plus court du délai
    externe et du budget restant. httpx applique ce délai à chaque attente du transport
    (connexion, envoi, lecture), pas à leur somme : un serveur très lent déborde un peu, jamais
    d'un délai externe entier. C'est ce qu'il faut à un appel qui bloque
    une requête utilisateur (annuaire et liage, lectures HubSpot) : sans budget, un `429`
    porteur de `Retry-After: 60` immobilisait la requête une minute par tentative, et une
    tentative lancée en fin de budget durait encore tout le délai externe, bien au-delà du délai
    après lequel le navigateur ou la carte abandonne. Mieux vaut un `502` lisible tout de suite.
    """
    correlation_id = get_correlation_id()
    if correlation_id:
        # Corrélation de bout en bout côté ETIC Members (NFR-08) ; inoffensif ailleurs.
        entetes = dict(kw.pop("headers", None) or {})
        entetes.setdefault("X-Request-ID", str(correlation_id))
        kw["headers"] = entetes

    tentatives = 1 + max_retries_externe() if rejouable else 1
    arret = stop_after_attempt(tentatives)
    if budget_secondes is not None:
        arret = arret | stop_before_delay(budget_secondes)
    debut = time.monotonic()

    def _delai_de_la_tentative() -> dict[str, Any]:
        if budget_secondes is None or "timeout" in kw:
            return kw
        restant = budget_secondes - (time.monotonic() - debut)
        return {**kw, "timeout": min(timeout_externe(), max(restant, _DELAI_TENTATIVE_MIN))}

    try:
        async for tentative in AsyncRetrying(
            stop=arret,
            wait=_attente,
            retry=retry_if_exception_type(_ErreurReessayable),
            before_sleep=lambda etat: _journaliser(
                logging.WARNING,
                "integration.nouvelle_tentative",
                service,
                methode=methode,
                chemin=chemin,
                tentative=etat.attempt_number,
                max_tentatives=tentatives,
            ),
            reraise=True,
        ):
            with tentative:
                return await _appel_unique(
                    client,
                    methode,
                    chemin,
                    service=service,
                    signaler_refus=signaler_refus,
                    lecture=lecture,
                    **_delai_de_la_tentative(),
                )
    except _ErreurReessayable as exc:
        _journaliser_echec(exc.cause, methode, chemin, tentatives=tentatives)
        raise exc.cause from exc
    raise AssertionError("appeler_json : sortie de boucle inatteignable")  # pragma: no cover
