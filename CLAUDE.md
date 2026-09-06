# ETIC Docs

Gestion documentaire des études d'ETIC : API FastAPI (`backend/`), admin React/Vite (`frontend/`),
carte HubSpot (`hubspot-card/`). `ARCHITECTURE.md` et `CAHIER_DES_CHARGES.md` font foi — à lire au
besoin seulement. Le dépôt est un socle (Lot 1) : les points non livrés répondent `501` et portent
un marqueur `TODO(Lot 1|2, …)` citant leur exigence.

## Dépôt frère : ETIC Members

ETIC Members est la source des identités, des droits et de plusieurs objets de l'API que ce dépôt
manipule aussi. Il est accessible en lecture — chemin local (poste de Lino) : `/home/linov/etic_members`,
déclaré dans `.claude/settings.local.json` (non versionné).

**Y aller avant d'écrire du code qui touche à un objet partagé** — auth/SSO, RBAC, membres, rôles,
clients HTTP, journalisation, conventions Alembic. Même arborescence (`backend/app/{api,auth,core,
models,schemas,services}`), mêmes outils : ce qui y est déjà résolu se réutilise plutôt que se
réinventer, et un modèle divergent des deux côtés est un bug, pas un choix.

Ne rien y modifier : c'est une référence, pas une dépendance de build.

## Tests et vérifications

Backend (depuis `backend/`) :
- En itération, uniquement le(s) fichier(s) concerné(s) : `python -m pytest -q tests/test_auth_admin.py`.
- Suite complète en fin de tâche : `python -m pytest -q`. Lint : `ruff check app tests`.

Frontend (depuis `frontend/`) :
- Tests : `npm test`. Lint : `npm run lint`. Typecheck : `npm run typecheck`.
