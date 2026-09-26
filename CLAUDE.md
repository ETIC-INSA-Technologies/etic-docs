# ETIC Docs

Gestion documentaire des études d'ETIC : API FastAPI (`backend/`), admin React/Vite (`frontend/`),
carte HubSpot (`hubspot-card/`). `ARCHITECTURE.md` et `CAHIER_DES_CHARGES.md` font foi — à lire au
besoin seulement. Le Lot 1 (socle) est livré ; le Lot 2 (génération des documents d'étude et
intervenants, analyse du phasage technique par Claude) est cadré dans le cahier (§3.2) et à
implémenter ; le Lot 3 (§3.4) n'est pas spécifié. Un point non livré porte un marqueur
`TODO(Lot 2|3 — <exigence>, §<section>)` citant son exigence ; un endpoint non livré répond `501`.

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
- Suite complète en fin de tâche : `python -m pytest -q`.
- Lint et format, depuis la racine, comme la CI (bloquants tous les deux) :
  `ruff check backend .github/scripts && ruff format --check backend .github/scripts`
  (`ruff format backend .github/scripts` pour corriger).

Frontend (depuis `frontend/`) :
- Tests : `npm test`. Lint : `npm run lint`. Typecheck : `npm run typecheck`.

Carte HubSpot (depuis `hubspot-card/src/app/cards/`) :
- `npm run lint && npm run typecheck && npm run format:check` (prettier, bloquant en CI).
