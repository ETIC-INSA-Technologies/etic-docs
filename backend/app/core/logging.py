"""Observabilite — logs structures JSON et identifiant de correlation (NFR-08).

Formatter maison plutot qu'une bibliotheque (`structlog`, `python-json-logger`) : le besoin tient
en quarante lignes, et une dependance de moins est une dependance de moins a auditer (`pip-audit`,
`ARCHITECTURE.md` §11).

Regle absolue : **jamais de jeton ni de secret journalise**. Le formatter masque les cles
sensibles des `extra` en dernier recours ; ce filet ne dispense personne de ne pas les passer.

Il masque aussi les **valeurs de toute query string** citee dans une ligne (message, trace,
`extra` textuel) : le log d'acces d'uvicorn ecrit le chemin complet de chaque requete, donc le
`code` et le `state` du retour SSO, et le `userEmail` que HubSpot ajoute a chaque appel de la
carte (NFR-05, NFR-08). L'application n'ayant pas de log de requete propre, ce log d'acces est
conserve — ampute de ces valeurs — plutot que desactive.
"""

from __future__ import annotations

import json
import logging
import re
import sys
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any, Final

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# En-tete de correlation : lu en entree, reemis en sortie. `X-Request-ID` est la convention du
# reverse proxy du VPS, ce qui permet de suivre une requete du proxy jusqu'a la base.
EN_TETE_CORRELATION: Final[str] = "X-Request-ID"

# `default=None` et non une valeur generee : un log emis hors requete (demarrage, tache de fond)
# doit se voir comme tel, pas porter un identifiant inventé qui ne correle rien.
_correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)

# Un identifiant fourni par le client entre dans les logs : on le restreint a un alphabet sur
# et a une longueur bornee pour interdire l'injection de saut de ligne ou de JSON.
_MOTIF_CORRELATION: Final[re.Pattern[str]] = re.compile(r"[^A-Za-z0-9._-]")
_LONGUEUR_MAX_CORRELATION: Final[int] = 64

#: Fragments de cle dont la valeur est masquee (NFR-08) — **seule** liste du projet : les `extra`
#: des journaux ici, les `details` du journal d'audit dans `services/audit.py::rediger`.
CLES_SENSIBLES: Final[tuple[str, ...]] = (
    "secret",
    "token",
    "jeton",
    "password",
    "mot_de_passe",
    "authorization",
    "cookie",
    "signature",
    "credential",
    "api_key",
    "apikey",
    "cle_api",
    "encryption_key",
)
_MASQUE: Final[str] = "***"

#: Clé d'`extra` : la ligne part dans les logs du conteneur mais **pas** dans le journal des
#: erreurs (`services/journal_erreurs.py`) — un incident qu'une couche plus basse y a déjà mis,
#: ou une étape qui n'en est pas un (nouvelle tentative). Préfixée `_` : absente de la ligne JSON.
HORS_JOURNAL_ERREURS: Final[str] = "_hors_journal_erreurs"

#: Clé d'`extra` : une ligne `INFO` qui entre **aussi** au journal des erreurs, en gravité
#: « info » — un fait à relire qui n'est pas un incident (choix confirmé par l'utilisateur). Sans
#: elle, rien sous `WARNING` n'y entre.
AU_JOURNAL_ERREURS: Final[str] = "_au_journal_erreurs"

# Query string citee dans un texte : du `?` au premier blanc, guillemet ou fragment. C'est la forme
# qu'elle prend dans le log d'acces d'uvicorn (`"GET /chemin?code=…&state=… HTTP/1.1"`) comme dans
# celui de httpx (`HTTP Request: GET https://…?search=… "HTTP/1.1 200 OK"`).
_MOTIF_QUERY_STRING: Final[re.Pattern[str]] = re.compile(r"\?([^\s\"'#<>]+)")

# Attributs standard de `logging.LogRecord` : tout le reste est un `extra` fourni par l'appelant.
_ATTRIBUTS_STANDARD: Final[frozenset[str]] = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "message",
        "module",
        "msecs",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "taskName",
        "thread",
        "threadName",
    }
)


def get_correlation_id() -> str | None:
    """Identifiant de correlation de la requete courante, ou `None` hors requete.

    Consomme par `services/audit.py` (`evenements_audit.correlation_id`, NFR-04/NFR-08) et par la
    couche `integrations/` pour rattacher un incident externe a la requete qui l'a declenche.
    """
    return _correlation_id.get()


def set_correlation_id(valeur: str | None) -> None:
    """Force l'identifiant de correlation du contexte courant (taches de fond, tests)."""
    _correlation_id.set(valeur)


def _assainir_correlation_id(brut: str | None) -> str:
    """Normalise un identifiant venu du client, ou en genere un."""
    if brut:
        nettoye = _MOTIF_CORRELATION.sub("", brut)[:_LONGUEUR_MAX_CORRELATION]
        if nettoye:
            return nettoye
    return uuid.uuid4().hex


#: Profondeur au-dela de laquelle un `extra` imbrique n'est plus parcouru. Un log ne doit pas
#: pouvoir devenir couteux ni recursif a l'infini a cause d'une structure inattendue.
_PROFONDEUR_MAX_MASQUAGE: Final[int] = 6


def cle_sensible(cle: str) -> bool:
    """Vrai si le nom `cle` contient l'un des `CLES_SENSIBLES`, sans egard a la casse."""
    cle_normalisee = cle.lower()
    return any(motif in cle_normalisee for motif in CLES_SENSIBLES)


def _masquer_parametres(correspondance: re.Match[str]) -> str:
    """`?code=abc&state=xyz` → `?code=***&state=***` : les noms restent, les valeurs partent."""
    parametres = []
    for parametre in correspondance.group(1).split("&"):
        if not parametre:
            parametres.append(parametre)
        elif "=" in parametre:
            parametres.append(f"{parametre.split('=', 1)[0]}={_MASQUE}")
        else:
            # Un segment sans `=` peut etre une valeur a lui seul (`?alice%40etic-insa.com`).
            parametres.append(_MASQUE)
    return "?" + "&".join(parametres)


# Jeton `Bearer` cite dans un texte libre (en-tete recopie dans un message ou une trace), masque
# comme ETIC Members le fait dans ses journaux.
_MOTIF_BEARER: Final[re.Pattern[str]] = re.compile(r"(?i)\bBearer[ \t]+[A-Za-z0-9._~+/=-]+")


def masquer_query_strings(texte: str) -> str:
    """Masque la valeur de chaque parametre de query string cite dans `texte` (NFR-05, NFR-08),
    et tout jeton `Bearer`.

    Toutes les valeurs, et non une liste de parametres sensibles : une liste se perime des
    qu'une route ou un service externe ajoute le sien (`search=<email>` de l'annuaire, `q=` d'une
    recherche par nom), alors que le nom des parametres suffit au diagnostic.
    """
    texte = _MOTIF_BEARER.sub(f"Bearer {_MASQUE}", texte)
    if "?" not in texte:
        return texte
    return _MOTIF_QUERY_STRING.sub(_masquer_parametres, texte)


def _masquer(cle: str, valeur: Any, *, _profondeur: int = 0) -> Any:
    """Masque une valeur sensible, **y compris imbriquee**.

    Le masquage ne portait que sur les cles de premier niveau, la ou `services/audit.py`
    descendait recursivement : un `extra={"contexte": {"token": ...}}` partait donc en clair
    dans les journaux alors que le meme dictionnaire etait redige avant d'entrer dans le
    journal d'audit. Deux regles de masquage differentes pour les memes secrets, c'est une
    de trop (NFR-08).
    """
    if cle_sensible(cle):
        return _MASQUE
    if isinstance(valeur, str):
        return masquer_query_strings(valeur)
    if _profondeur >= _PROFONDEUR_MAX_MASQUAGE:
        return valeur
    if isinstance(valeur, dict):
        return {
            str(sous_cle): _masquer(str(sous_cle), sous_valeur, _profondeur=_profondeur + 1)
            for sous_cle, sous_valeur in valeur.items()
        }
    if isinstance(valeur, (list, tuple)):
        return [_masquer(cle, element, _profondeur=_profondeur + 1) for element in valeur]
    return valeur


def contexte_masque(record: logging.LogRecord) -> dict[str, Any]:
    """Les `extra` de `record`, masques comme dans sa ligne JSON (NFR-08) — partages avec le
    journal des erreurs (`services/journal_erreurs.py`), qui ne doit pas en savoir plus."""
    return {
        cle: _masquer(cle, valeur)
        for cle, valeur in record.__dict__.items()
        if cle not in _ATTRIBUTS_STANDARD and not cle.startswith("_")
    }


_FORMATTER_TRACE: Final = logging.Formatter()


def trace_masquee(record: logging.LogRecord) -> str | None:
    """Trace de l'exception de `record`, query strings masquees, ou `None`. Formatee une fois
    par enregistrement (`record.exc_text`, comme `logging.Formatter`) : la ligne JSON et le
    journal des erreurs la partagent."""
    if not record.exc_info:
        return None
    if not record.exc_text:
        record.exc_text = _FORMATTER_TRACE.formatException(record.exc_info)
    # Une exception httpx cite l'URL appelee, query string comprise.
    return masquer_query_strings(record.exc_text)


class JsonFormatter(logging.Formatter):
    """Serialise chaque enregistrement en une ligne JSON (NFR-08)."""

    def format(self, record: logging.LogRecord) -> str:
        charge: dict[str, Any] = {
            # UTC explicite : le VPS est mutualise et les journaux sont agreges ; une heure
            # locale sans fuseau rendrait la correlation inter-applications ambigue.
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            # Le message rendu, arguments compris : c'est la que le log d'acces d'uvicorn porte le
            # chemin complet de la requete (`args[2]`), query string incluse.
            "message": masquer_query_strings(record.getMessage()),
            "correlation_id": get_correlation_id(),
        }

        for cle, valeur in contexte_masque(record).items():
            charge.setdefault(cle, valeur)

        # La trace reste **cote serveur** : elle n'apparait jamais dans une reponse HTTP
        # (ARCHITECTURE.md §3.3).
        trace = trace_masquee(record)
        if trace is not None:
            charge["exception"] = trace
        if record.stack_info:
            charge["stack"] = masquer_query_strings(self.formatStack(record.stack_info))

        charge["source"] = f"{record.module}:{record.lineno}"

        # `default=str` : un log ne doit jamais echouer parce qu'un `extra` n'est pas serialisable.
        return json.dumps(charge, ensure_ascii=False, default=str)


def configure_logging(niveau: str) -> None:
    """Installe le formatter JSON sur la racine et aligne les loggers d'uvicorn.

    Idempotente : appelable depuis `create_app()` et depuis un `conftest` sans empiler les
    handlers. Les handlers d'uvicorn sont retires au profit de la propagation vers la racine,
    sans quoi la moitie des lignes sortirait en texte libre et l'autre en JSON — et le log
    d'acces echapperait au masquage des query strings. Comme `create_app()` l'appelle, cela vaut
    pour tout lancement (image Docker comme `uvicorn … --reload` en local), sans option a passer.
    """
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())

    racine = logging.getLogger()
    racine.handlers.clear()
    racine.addHandler(handler)
    racine.setLevel(niveau)

    for nom in ("uvicorn", "uvicorn.error", "uvicorn.access", "gunicorn.error"):
        logger = logging.getLogger(nom)
        logger.handlers.clear()
        logger.propagate = True

    # SQLAlchemy en INFO deverse chaque requete SQL : bruyant, et surtout susceptible de
    # contenir des donnees personnelles dans les parametres (NFR-05).
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    # httpx en INFO ecrit l'URL de chaque appel sortant, dont la recherche d'annuaire par e-mail
    # (`search=<email>`). Le formatter en masquerait les valeurs ; ces lignes n'apportent rien que
    # le log d'erreur d'integration (`service=…`) ne dise deja.
    # `httpx2` / `httpcore2` : meme bruit, autre paquet — c'est le transport du SDK Anthropic
    # (INT-08), qui ecrirait sinon une ligne INFO par appel d'analyse de phasage.
    for nom in ("httpx", "httpcore", "httpx2", "httpcore2"):
        logging.getLogger(nom).setLevel(logging.WARNING)


class CorrelationIdMiddleware:
    """Pose l'identifiant de correlation de la requete (NFR-08).

    Middleware ASGI pur et non `BaseHTTPMiddleware` : ce dernier execute l'application dans une
    tache anyio distincte, ce qui **casse la propagation du `ContextVar`** vers les handlers
    d'exception situes plus haut dans la pile.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        entetes = Headers(scope=scope)
        correlation_id = _assainir_correlation_id(entetes.get(EN_TETE_CORRELATION))
        jeton = _correlation_id.set(correlation_id)

        async def send_avec_entete(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)[EN_TETE_CORRELATION] = correlation_id
            await send(message)

        try:
            await self.app(scope, receive, send_avec_entete)
        finally:
            _correlation_id.reset(jeton)
