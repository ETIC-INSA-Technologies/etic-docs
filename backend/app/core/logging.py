"""Observabilite — logs structures JSON et identifiant de correlation (NFR-08).

Formatter maison plutot qu'une bibliotheque (`structlog`, `python-json-logger`) : le besoin tient
en quarante lignes, et une dependance de moins est une dependance de moins a auditer (`pip-audit`,
`ARCHITECTURE.md` §11).

Regle absolue : **jamais de jeton ni de secret journalise**. Le formatter masque les cles
sensibles des `extra` en dernier recours ; ce filet ne dispense personne de ne pas les passer.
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

# Cles d'`extra` dont la valeur est masquee avant serialisation (NFR-08).
_CLES_SENSIBLES: Final[tuple[str, ...]] = (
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
)
_MASQUE: Final[str] = "***"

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


def _cle_sensible(cle: str) -> bool:
    cle_normalisee = cle.lower()
    return any(motif in cle_normalisee for motif in _CLES_SENSIBLES)


def _masquer(cle: str, valeur: Any, *, _profondeur: int = 0) -> Any:
    """Masque une valeur sensible, **y compris imbriquee**.

    Le masquage ne portait que sur les cles de premier niveau, la ou `services/audit.py`
    descendait recursivement : un `extra={"contexte": {"token": ...}}` partait donc en clair
    dans les journaux alors que le meme dictionnaire etait redige avant d'entrer dans le
    journal d'audit. Deux regles de masquage differentes pour les memes secrets, c'est une
    de trop (NFR-08).
    """
    if _cle_sensible(cle):
        return _MASQUE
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


class JsonFormatter(logging.Formatter):
    """Serialise chaque enregistrement en une ligne JSON (NFR-08)."""

    def format(self, record: logging.LogRecord) -> str:
        charge: dict[str, Any] = {
            # UTC explicite : le VPS est mutualise et les journaux sont agreges ; une heure
            # locale sans fuseau rendrait la correlation inter-applications ambigue.
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "correlation_id": get_correlation_id(),
        }

        for cle, valeur in record.__dict__.items():
            if cle in _ATTRIBUTS_STANDARD or cle.startswith("_") or cle in charge:
                continue
            charge[cle] = _masquer(cle, valeur)

        if record.exc_info:
            # La trace reste **cote serveur** : elle n'apparait jamais dans une reponse HTTP
            # (ARCHITECTURE.md §3.3).
            charge["exception"] = self.formatException(record.exc_info)
        if record.stack_info:
            charge["stack"] = self.formatStack(record.stack_info)

        charge["source"] = f"{record.module}:{record.lineno}"

        # `default=str` : un log ne doit jamais echouer parce qu'un `extra` n'est pas serialisable.
        return json.dumps(charge, ensure_ascii=False, default=str)


def configure_logging(niveau: str | None = None) -> None:
    """Installe le formatter JSON sur la racine et aligne les loggers d'uvicorn.

    Idempotente : appelable depuis `create_app()` et depuis un `conftest` sans empiler les
    handlers. Les handlers d'uvicorn sont retires au profit de la propagation vers la racine,
    sans quoi la moitie des lignes sortirait en texte libre et l'autre en JSON.
    """
    if niveau is None:
        # Import tardif : `core.config` n'importe pas `core.logging`, mais l'inverse ne doit pas
        # figer l'ordre d'import des modules du socle.
        from app.core.config import get_settings

        niveau = get_settings().LOG_LEVEL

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
