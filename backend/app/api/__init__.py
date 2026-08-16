"""Couche HTTP d'ETIC Docs — routeurs **minces** (`ARCHITECTURE.md` §2.1).

Un routeur déclare : chemin, permission, schéma d'entrée/sortie, appel d'un service,
sérialisation. **Aucune règle métier, aucune requête SQL.** Tout ce qui décide vit dans
`services/`, testable sans HTTP.

`api/v1/__init__.py` agrège tous les routeurs de la version 1 dans un unique
`api_v1 = APIRouter(prefix="/api/v1")`, monté par `main.py`.
"""
