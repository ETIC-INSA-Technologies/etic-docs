"""Chronométrage par étape d'une requête — diagnostic de latence de la carte HubSpot.

Une requête de la carte traverse le relais de HubSpot avant d'atteindre l'API : le temps vu par
l'utilisateur additionne ce relais et le traitement serveur, et rien ne permettait de dire
lequel des deux pèse. Ce module mesure le second, étape par étape (`mesurer`), et
`ChronometrageCarteMiddleware` le publie pour **toute** réponse de `/api/v1/carte/*`, refus et
pannes compris :

- une ligne de log structurée `carte.chronometrage` (NFR-08), lisible dans les logs du conteneur ;
- le champ `chronometrage` ajouté au corps JSON : le relais de HubSpot ne rend pas les en-têtes de
  réponse à la carte, qui joint ce relevé à son propre chronométrage — l'écart entre les deux est
  le coût du relais ;
- l'en-tête standard `Server-Timing`, pour un appel direct (curl, relais local).

Les mesures vivent dans `request.state` : une requête, un relevé, aucun état global. Aucune
donnée personnelle n'y figure, seulement des noms d'étape et des durées.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from time import perf_counter
from typing import Any, Final

from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import get_correlation_id

logger = logging.getLogger(__name__)

EN_TETE_SERVER_TIMING: Final = "Server-Timing"

#: Routes chronométrées : celles de la carte (ARCHITECTURE.md §7).
PREFIXE_CARTE: Final = "/api/v1/carte/"

#: Champ ajouté au corps JSON de chaque réponse de la carte.
CLE_CORPS: Final = "chronometrage"

_ATTRIBUT_ETAPES: Final = "chronometrage_etapes"


def _etapes(request: Request) -> dict[str, float]:
    """Le relevé posé par le middleware ; un relevé jetable hors des routes de la carte."""
    etapes: dict[str, float] | None = getattr(request.state, _ATTRIBUT_ETAPES, None)
    if etapes is None:
        etapes = {}
        setattr(request.state, _ATTRIBUT_ETAPES, etapes)
    return etapes


def duree_ms(debut: float) -> float:
    """Millisecondes écoulées depuis `debut`, un instant `perf_counter()`, au dixième près."""
    return round((perf_counter() - debut) * 1000, 1)


@contextmanager
def mesurer_dans(etapes: dict[str, float], etape: str) -> Iterator[None]:
    """Ajoute la durée du bloc, en millisecondes, à `etapes[etape]` — y compris s'il échoue.

    Le relevé est un simple dictionnaire : une tâche de fond, qui n'a pas de requête, le tient
    elle-même (`services/analyse_phasage.py`).
    """
    debut = perf_counter()
    try:
        yield
    finally:
        etapes[etape] = etapes.get(etape, 0.0) + duree_ms(debut)


@contextmanager
def mesurer(request: Request, etape: str) -> Iterator[None]:
    """Ajoute la durée du bloc à l'étape `etape` du relevé de la requête."""
    with mesurer_dans(_etapes(request), etape):
        yield


class ChronometrageCarteMiddleware:
    """Relevé de chaque requête de la carte, publié au départ de sa réponse.

    Le relevé démarre à l'entrée de ce middleware, juste à l'intérieur de la corrélation : le
    total couvre session, limiteur de débit, base, routeur et sérialisation, pas l'envoi.

    Une réponse JSON est retenue le temps d'y ajouter `chronometrage` (`etapes`, `total_ms`,
    `requete`, `seuil_lent_ms`) ; une autre (fichier, flux) part telle quelle, avec son en-tête
    et sa ligne de log. `seuil_lent_ms` (`CARTE_SEUIL_LENT_MS`) dit à la carte à partir de quelle
    durée journaliser un appel : 0 dans l'environnement de test, où tout appel l'est.
    """

    def __init__(self, app: ASGIApp, *, seuil_lent_ms: int) -> None:
        self.app = app
        self.seuil_lent_ms = seuil_lent_ms

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope.get("path", "").startswith(PREFIXE_CARTE):
            await self.app(scope, receive, send)
            return

        etapes: dict[str, float] = {}
        scope.setdefault("state", {})[_ATTRIBUT_ETAPES] = etapes
        debut = perf_counter()
        depart: Message | None = None
        releve: dict[str, Any] = {}
        morceaux: list[bytes] = []

        async def envoyer(message: Message) -> None:
            nonlocal depart, releve
            if message["type"] == "http.response.start":
                releve = self._publier(scope, message, etapes, duree_ms(debut))
                if _a_un_corps_json(scope, message):
                    depart = message
                    return
            elif message["type"] == "http.response.body" and depart is not None:
                morceaux.append(message.get("body", b""))
                if message.get("more_body", False):
                    return
                brut = b"".join(morceaux)
                corps = _avec_releve(brut, releve)
                if corps is not brut:
                    MutableHeaders(scope=depart)["content-length"] = str(len(corps))
                await send(depart)
                depart = None
                await send({"type": "http.response.body", "body": corps})
                return
            await send(message)

        await self.app(scope, receive, envoyer)

    def _publier(
        self, scope: Scope, depart: Message, etapes: dict[str, float], total: float
    ) -> dict[str, Any]:
        """Pose `Server-Timing`, journalise le relevé et rend le champ du corps."""
        mesures = {**etapes, "total": total}
        MutableHeaders(scope=depart)[EN_TETE_SERVER_TIMING] = ", ".join(
            f"{nom};dur={duree}" for nom, duree in mesures.items()
        )
        logger.info(
            "carte.chronometrage",
            extra={
                "route": _route(scope),
                "statut": depart["status"],
                "etapes_ms": mesures,
            },
        )
        return {
            "etapes": dict(etapes),
            "total_ms": total,
            "requete": get_correlation_id(),
            "seuil_lent_ms": self.seuil_lent_ms,
        }


def _route(scope: Scope) -> str:
    """Gabarit de la route sous `/api/v1/carte/` (`signature/{document_id}/annuler`), sans
    identifiant ; le chemin brut si aucune route ne correspond."""
    route = scope.get("route")
    if route is None:
        return scope.get("path", "").removeprefix(PREFIXE_CARTE)
    # Gabarit relatif au montage de l'API (`/carte/contexte`).
    gabarit: str = getattr(route, "path", "")
    return gabarit.removeprefix("/carte/")


def _a_un_corps_json(scope: Scope, depart: Message) -> bool:
    """Réponse JSON qui porte un corps : ni `HEAD`, ni `204`/`304`, qui n'en ont pas."""
    if scope.get("method") == "HEAD" or depart["status"] in (204, 304):
        return False
    type_contenu = MutableHeaders(scope=depart).get("content-type", "")
    return type_contenu.startswith("application/json")


def _avec_releve(corps: bytes, releve: dict[str, Any]) -> bytes:
    """Le corps JSON avec son `chronometrage` en dernier champ ; tel quel s'il n'est pas un
    objet JSON. Inséré dans les octets, sans relire ni réencoder la réponse déjà sérialisée."""
    contenu = corps.strip()
    if not (contenu.startswith(b"{") and contenu.endswith(b"}")):
        return corps
    interieur = contenu[1:-1].strip()
    champ = f'"{CLE_CORPS}":{json.dumps(releve, separators=(",", ":"))}'.encode()
    return b"{" + interieur + (b"," if interieur else b"") + champ + b"}"
