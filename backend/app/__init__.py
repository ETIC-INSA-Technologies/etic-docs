"""ETIC Docs — backend FastAPI.

Point d'entree : `app.main.create_app()`.

Organisation des couches (contrat : `ARCHITECTURE.md` §2.1, non negociable) :

- `app.api.v1`      routeurs minces (chemin, permission, schemas, appel de service) ;
- `app.services`    toute la logique metier, les invariants, les transactions, l'audit ;
- `app.schemas`     validation Pydantic v2 et contrat public (source des types du front) ;
- `app.integrations` seul endroit qui parle HTTP vers l'exterieur ;
- `app.models`      persistance uniquement ;
- `app.core`        transverse : configuration, base, erreurs, logs, constantes.
"""

__all__: list[str] = []
