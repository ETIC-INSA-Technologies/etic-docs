"""Schemas Pydantic v2 — **contrat public** d'ETIC Docs.

C'est de ce paquet que le front derive ses types (`npm run gen:api` -> `openapi.gen.ts`,
`ARCHITECTURE.md` §8) : un champ renomme ici doit devenir une erreur de compilation cote front,
pas un `undefined` au runtime.

Aucun re-export n'est declare ici volontairement. Les modules s'importent par leur chemin complet
(`from app.schemas.common import Paginated`) : un `__init__` qui agrege tout le paquet cree des
cycles d'import des qu'un schema en reference un autre, et masque quel module fournit quoi.

Conventions :

- un fichier par feature, plus `common.py` pour les enveloppes transverses ;
- vocabulaire metier en francais (`numero`, `etude`, `phases`), vocabulaire technique en anglais ;
- les listes controlees valident contre `app.core.constants`, jamais contre une liste recopiee.
"""

__all__: list[str] = []
