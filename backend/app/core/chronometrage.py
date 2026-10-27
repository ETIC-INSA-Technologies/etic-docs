"""Chronométrage par étape d'une requête — diagnostic de latence de la carte HubSpot.

Une requête de la carte traverse le relais de HubSpot avant d'atteindre l'API : le temps vu par
l'utilisateur additionne ce relais et le traitement serveur, et rien ne permettait de dire
lequel des deux pèse. Ce module mesure le second, étape par étape, et le publie de deux façons :

- une ligne de log structurée `carte.chronometrage` (NFR-08), lisible dans les logs du conteneur ;
- l'en-tête standard `Server-Timing`, que la carte relit et joint à son propre chronométrage
  quand un appel est lent — l'écart entre les deux est le coût du relais HubSpot.

Les mesures vivent dans `request.state` : une requête, un relevé, aucun état global. Aucune
donnée personnelle n'y figure, seulement des noms d'étape et des durées.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from time import perf_counter
from typing import Final

from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger(__name__)

EN_TETE_SERVER_TIMING: Final = "Server-Timing"

_ATTRIBUT_ETAPES: Final = "chronometrage_etapes"
_ATTRIBUT_DEBUT: Final = "chronometrage_debut"


def _etapes(request: Request) -> dict[str, float]:
    etapes: dict[str, float] | None = getattr(request.state, _ATTRIBUT_ETAPES, None)
    if etapes is None:
        etapes = {}
        setattr(request.state, _ATTRIBUT_ETAPES, etapes)
        setattr(request.state, _ATTRIBUT_DEBUT, perf_counter())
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
    """Ajoute la durée du bloc à l'étape `etape` du relevé de la requête.

    Le relevé démarre à la première mesure : le total couvre la requête depuis la vérification
    de signature, hors lecture des en-têtes par le serveur.
    """
    with mesurer_dans(_etapes(request), etape):
        yield


def publier(request: Request, response: Response, *, route: str) -> None:
    """Pose `Server-Timing` sur la réponse et journalise le relevé de la requête."""
    etapes = _etapes(request)
    debut: float = getattr(request.state, _ATTRIBUT_DEBUT)
    mesures = {**etapes, "total": duree_ms(debut)}
    response.headers[EN_TETE_SERVER_TIMING] = ", ".join(
        f"{nom};dur={duree}" for nom, duree in mesures.items()
    )
    logger.info("carte.chronometrage", extra={"route": route, "etapes_ms": mesures})
