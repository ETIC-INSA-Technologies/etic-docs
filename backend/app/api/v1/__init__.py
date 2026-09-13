"""Agrégation des routeurs de l'API v1 (`ARCHITECTURE.md` §7).

`api_v1` est un **contrat** : `main.py` fait `from app.api.v1 import api_v1` puis
`app.include_router(api_v1)`. Le nom ne change pas sans mettre à jour `ARCHITECTURE.md`
dans le même commit.

`/health` n'est pas ici : il est déclaré **à la racine** par `main.py` (DEP-01), hors du
préfixe `/api/v1`, pour qu'une sonde de disponibilité n'ait pas à connaître la version de
l'API.

L'enveloppe d'erreur est déclarée **à l'inclusion** plutôt que route par route (§3.3) : un
seul endroit à tenir, et aucune route ne peut l'oublier. Le front branche sa logique sur
`error.code` — ces réponses doivent donc figurer dans l'OpenAPI de toutes les routes.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    audit,
    auth,
    carte,
    documents,
    etudes,
    incoherences,
    parametres,
    types_document,
)
from app.schemas.common import REPONSES_ERREUR

api_v1 = APIRouter(prefix="/api/v1")

# Ordre d'inclusion sans effet fonctionnel (les préfixes sont disjoints) : il suit l'ordre du
# tableau des routes d'`ARCHITECTURE.md` §7, pour que les deux se relisent en parallèle.
api_v1.include_router(auth.router, responses=REPONSES_ERREUR)
api_v1.include_router(etudes.router, responses=REPONSES_ERREUR)
api_v1.include_router(incoherences.router, responses=REPONSES_ERREUR)
api_v1.include_router(documents.router, responses=REPONSES_ERREUR)
api_v1.include_router(types_document.router, responses=REPONSES_ERREUR)
api_v1.include_router(parametres.router, responses=REPONSES_ERREUR)
api_v1.include_router(audit.router, responses=REPONSES_ERREUR)
api_v1.include_router(carte.router, responses=REPONSES_ERREUR)

__all__ = ["api_v1"]
