"""Agrégation des routeurs de l'API v1 (`ARCHITECTURE.md` §7).

`api_v1` est un **contrat** : `main.py` fait `from app.api.v1 import api_v1` puis
`app.include_router(api_v1)`. Le nom ne change pas sans mettre à jour `ARCHITECTURE.md`
dans le même commit.

La sonde `/api/health` n'est pas ici : `main.py` la déclare hors du préfixe `/api/v1`
(DEP-01), pour qu'une sonde de disponibilité n'ait pas à connaître la version de l'API.

L'enveloppe d'erreur est déclarée **sur `api_v1`** plutôt que route par route (§3.3) : un
seul endroit à tenir, et aucune route ne peut l'oublier. Le front branche sa logique sur
`error.code` — ces réponses doivent donc figurer dans l'OpenAPI de toutes les routes.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    audit,
    auth,
    balises,
    carte,
    correspondance_hubspot,
    documents,
    erreurs,
    etudes,
    generation,
    incoherences,
    parametres,
    phasage,
    photos,
    prompts_ia,
    signature,
    types_document,
)
from app.schemas.common import REPONSES_ERREUR

api_v1 = APIRouter(prefix="/api/v1", responses=REPONSES_ERREUR)

# Ordre d'inclusion sans effet fonctionnel (les préfixes sont disjoints) : il suit l'ordre du
# tableau des routes d'`ARCHITECTURE.md` §7, pour que les deux se relisent en parallèle.
api_v1.include_router(auth.router)
api_v1.include_router(etudes.router)
api_v1.include_router(incoherences.router)
api_v1.include_router(documents.router)
api_v1.include_router(phasage.router)
api_v1.include_router(generation.router)
api_v1.include_router(photos.router)
api_v1.include_router(types_document.router)
api_v1.include_router(balises.router)
api_v1.include_router(parametres.router)
api_v1.include_router(correspondance_hubspot.router)
api_v1.include_router(prompts_ia.router)
api_v1.include_router(audit.router)
api_v1.include_router(erreurs.router)
api_v1.include_router(carte.router)
api_v1.include_router(signature.router)

__all__ = ["api_v1"]
