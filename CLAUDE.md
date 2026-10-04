# ETIC Docs

Gestion documentaire des études d'ETIC : API FastAPI (`backend/`), admin React/Vite (`frontend/`),
carte HubSpot (`hubspot-card/`). `ARCHITECTURE.md` et `CAHIER_DES_CHARGES.md` font foi — à lire au
besoin seulement. Le Lot 1 (socle) et le Lot 2 (documents d'étude et intervenants, leur génération,
analyse du phasage technique par Claude) sont **livrés** ; leurs recettes de bout en bout (§13.2,
§13.4) restent à jouer sur les services réels — `AUDIT_LOT2.md` est la fiche de passage de §13.4. Le Lot 3 (§3.4) n'est pas spécifié. Un point non
livré porte un marqueur
`TODO(Lot 2|3 — <exigence>, §<section>)` citant son exigence ; un endpoint non livré répond `501`.

## Dépôt frère : ETIC Members

ETIC Members est la source des identités, des droits et de plusieurs objets de l'API que ce dépôt
manipule aussi. Il est accessible en lecture — chemin local (poste de Lino) : `/home/linov/etic_members`,
déclaré dans `.claude/settings.local.json` (non versionné).

**Y aller avant d'écrire du code qui touche à un objet partagé** — auth/SSO, RBAC, membres, rôles,
clients HTTP, journalisation, conventions Alembic. Même arborescence (`backend/app/{api,auth,core,
models,schemas,services}`), mêmes outils : ce qui y est déjà résolu se réutilise plutôt que se
réinventer, et un modèle divergent des deux côtés est un bug, pas un choix.

Ne rien y modifier : c'est une référence, pas une dépendance de build. Son admin est dans
`admin-frontend/` (pas `frontend/`). Les contrats qu'il publie sont recopiés dans `docs/etic-members/`
et `docs/etic-data/`. Avant de modifier un appel à ETIC Members (SSO, jetons, droits, annuaire) ou
la connexion à la base ETIC Data (rôles, sécurité), lancer `scripts/synchro-contrats-members.sh`
(`--appliquer` s'il signale un écart).

## Tests et vérifications

**Fin de tâche : `scripts/verifier.sh [backend|contrat|admin|carte|migrations]`** (sans cible : tout).
Il rejoue les jobs de la CI (ruff, pytest, `gen:api`, oxlint, vitest, build, carte, cycle PostgreSQL
des migrations), une ligne par étape, et **ne relance pas une étape dont les fichiers n'ont pas changé**
depuis son dernier succès. `--corriger` applique d'abord ruff et prettier (en worktree seulement) ;
`--force` ignore le cache.
Un échec affiche la fin de son journal et le chemin du journal complet : le lire, ne pas relancer
pour voir la sortie. Ne pas lancer de suite complète à la main.

En itération, seulement le(s) fichier(s) concerné(s) :
- Backend, depuis `backend/` : `.venv/bin/python -m pytest tests/test_auth_admin.py | tail -1`. Sans
  `-q` : il est déjà dans `addopts`, et `-qq` masque la ligne « N passed ». L'interpréteur est
  toujours `backend/.venv/bin/python` (ruff : `backend/.venv/bin/ruff`).
- Admin, depuis `frontend/` : `npx vitest run src/pages/X.test.tsx`.
- Carte : npm depuis `hubspot-card/src/app/cards/`, mais `hs` depuis `hubspot-card/`.

Pièges fréquents : 100 colonnes, docstrings et commentaires compris (E501, que `ruff format` ne
corrige pas) ; Prettier ne concerne que la carte ; `openapi.gen.ts` se régénère après tout changement
de schéma exposé (`verifier.sh contrat` le fait).

## Travail en parallèle

- **Par défaut, une session travaille sur `main`**, sans commiter. Si, au démarrage d'une tâche qui
  modifie du code, une autre session modifie déjà l'arbre (`ListAgents`, `git status` qui montre des
  fichiers étrangers à la tâche), passer dans un worktree (`EnterWorktree`), puis lancer
  `scripts/preparer-worktree.sh` (relie venv et `node_modules`).
- **Un worktree part du dernier commit** : il ne voit pas les modifications non commitées de `main`.
  Si la tâche en dépend, le dire à Lino avant de commencer.
- **Dans un worktree, commiter sur sa branche** (`worktree-<nom>`) en fin de tâche, après
  `scripts/verifier.sh` : jamais sur `main`, jamais de push. Le rapport donne la branche et la suite
  pour Lino : `/code-review` depuis le worktree, puis fusion dans `main` (c'est Lino qui fusionne).
- **Tout sous-agent qui modifie du code** se lance avec `subagent_type: "implementeur"` (worktree
  isolé, vérification et commit sur sa branche). Un lot ou un audit à plusieurs agents : skill
  `/lot-par-agents`.
- Sur un arbre partagé : jamais de `git stash`, `reset`, `checkout -- .`, `add -A` ni
  `verifier.sh --corriger` (il refuse sur `main`) ; en fin de tâche, ne lister que ses propres
  fichiers.

## Exploitation

Aucun accès aux logs ni à la base de production depuis le poste : Lino colle les logs. Déploiement,
variables d'environnement et routage : `README.md` § « Déploiement sur le VPS » (projet Dokploy, qui
rejoue les migrations au redéploiement). Skills de projet : `/diagnostic-etude <numéro>` (anomalie sur
une étude), `/deployer-carte` (upload HubSpot, depuis `main` seulement), `/demo-locale` (voir l'admin
avec des données, captures Playwright).

Répondre en français.
