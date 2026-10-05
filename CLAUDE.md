# ETIC Docs

Gestion documentaire des études d'ETIC : API FastAPI (`backend/`), admin React/Vite (`frontend/`),
carte HubSpot (`hubspot-card/`). Le Lot 1 (socle) et le Lot 2 (documents d'étude et intervenants,
leur génération, analyse du phasage technique par Claude) sont **livrés** ; leurs recettes de bout
en bout (cahier §13.2, §13.4) restent à jouer sur les services réels — `RECETTE_LOT2.md` est la
fiche de passage de §13.4. Le Lot 3 (cahier §3.4) n'est pas spécifié. Un point non livré porte un
marqueur `TODO(Lot <n> — …§<section>)` (Lot 2 : avec son exigence, `TODO(Lot 2 — <exigence>,
§<section>)`) ; un endpoint non livré répond `501`.

## Où lire quoi

Les documents font foi mais sont longs (70 à 100 Ko) : lire le plan (`grep -n '^## '`), puis la
section utile, jamais le fichier entier.

| Tâche | Document, section |
|---|---|
| Exigence, périmètre, décision tranchée | `CAHIER_DES_CHARGES.md` (§3 lots, §13 recette, §15 décisions) |
| Conventions backend, symboles, routes | `ARCHITECTURE.md` (§3 conventions, §7 routes, §11 tests) |
| Tables, colonnes, migrations, seed | `DATABASE.md` (§4 tables, §8 migrations) ; `README.md` § « Migrations » |
| HubSpot, Drive/Docs/Slides, Anthropic | `INTEGRATIONS.md` (§1, §3, §6 ; §7 points à confirmer) |
| Auth, SSO, droits ETIC Members | `docs/etic-members/AUTHENTICATION.md` §0 d'abord, puis le dépôt frère |
| Carte HubSpot : contrat, diagnostic, scopes | `hubspot-card/README.md` |
| Déploiement, variables, sauvegardes | `README.md` § « Déploiement sur le VPS », « Sauvegarde » |
| Audits passés (synthèse, rapports) | `.git/audit/<date>-<sujet>/SYNTHESE.md` (non versionné) |

Un symbole listé dans `ARCHITECTURE.md`, une table de `DATABASE.md`, un contrat d'`INTEGRATIONS.md`
qui change : le document se met à jour **dans le même commit** (`ARCHITECTURE.md` §13).

## Dépôt frère : ETIC Members

ETIC Members est la source des identités, des droits et de plusieurs objets de l'API que ce dépôt
manipule aussi. Accessible en lecture sur le poste de Lino : `/home/linov/etic_members` (déclaré
dans `.claude/settings.local.json`, non versionné ; ailleurs, s'en tenir aux contrats recopiés).

**Y aller avant d'écrire du code qui touche à un objet partagé** — auth/SSO, RBAC, membres, rôles,
clients HTTP, journalisation, conventions Alembic. Même arborescence (`backend/app/{api,auth,core,
models,schemas,services}`), mêmes outils : ce qui y est déjà résolu se réutilise plutôt que se
réinventer, et un modèle divergent des deux côtés est un bug, pas un choix.

Ne rien y modifier : c'est une référence, pas une dépendance de build. Son admin est dans
`admin-frontend/` (pas `frontend/`). Les contrats qu'il publie sont recopiés dans `docs/etic-members/`
et `docs/etic-data/` : `scripts/synchro-contrats-members.sh [--appliquer]` compare et recopie.

## Tests et vérifications

**Fin de tâche : `scripts/verifier.sh [backend|contrat|admin|carte|migrations]`** (sans cible : tout).
Il rejoue les jobs de la CI (ruff, pytest, `gen:api`, oxlint, vitest, build, carte, cycle PostgreSQL
des migrations), une ligne par étape, et **ne relance pas une étape dont les fichiers n'ont pas changé**
depuis son dernier succès. `--corriger` applique d'abord ruff et prettier (en worktree seulement) ;
`--force` ignore le cache. **Lire la dernière ligne** : `✔` tout a été joué ; `⚠` vert mais quelque
chose reste à faire (étape non jouée faute de Docker, `openapi.gen.ts` régénéré à commiter, venv en
retard sur la CI — la commande de mise à niveau est donnée).
Un échec affiche la fin de son journal et le chemin du journal complet : le lire, ne pas relancer
pour voir la sortie. Ne pas lancer de suite complète à la main.

En itération, seulement le(s) fichier(s) concerné(s) :
- Backend, depuis `backend/` : `.venv/bin/python -m pytest tests/test_auth_admin.py`. Sans `-q`
  (déjà dans `addopts`) et sans `| tail` (il masque le code de retour et le nom du test fautif).
  L'interpréteur est toujours `backend/.venv/bin/python` (ruff : `backend/.venv/bin/ruff`).
- Admin, depuis `frontend/` : `npx vitest run src/pages/X.test.tsx`.
- Carte : npm depuis `hubspot-card/src/app/cards/`, mais `hs` depuis `hubspot-card/`.

Pièges fréquents : 100 colonnes, docstrings et commentaires compris (E501, que `ruff format` ne
corrige pas) ; Prettier ne concerne que la carte ; `openapi.gen.ts` se régénère après tout changement
de schéma exposé (`verifier.sh contrat` le fait).

## Travail en parallèle

- **Toute tâche qui modifie du code se fait dans un worktree** : `EnterWorktree` (outil différé :
  le charger par `ToolSearch`), puis `scripts/preparer-worktree.sh` (relie venv et `node_modules`
  au checkout principal — ne jamais y lancer `pip install` ni `npm install`, qui écriraient dans
  ceux de `main`). Lecture, diagnostic, audit sans correction : sur `main`, rien à commiter.
- **Un worktree part du dernier commit** (`worktree.baseRef: "head"` : celui de la session qui le
  crée) : il ne voit pas les modifications non commitées de `main`. Si la tâche en dépend,
  demander à Lino de les commiter avant de commencer.
- **Fin de tâche en worktree** : `scripts/verifier.sh`, puis commit sur sa branche
  (`worktree-<nom>`) — `git add <ses fichiers>`, message en français, titre ≤ 72 caractères, corps
  qui dit le pourquoi. Jamais sur `main`, jamais de push (un push sur `main` part en production).
  Le rapport donne la branche et la suite : `/code-review` depuis le worktree, puis fusion dans
  `main` — par Lino, ou par Claude quand Lino le demande (« merge », « fusionne ») :
  `git merge --no-ff` sur `main` après `scripts/verifier.sh` vert, toujours sans push.
- **Sous-agents** : tout sous-agent qui modifie du code se lance avec `subagent_type:
  "implementeur"` (son worktree part du HEAD de la session) ; un audit en lecture seule, avec
  `subagent_type: "auditeur"`. La session intègre elle-même les branches de ses agents dans la
  sienne : `git merge --no-ff <branche>` une par une, `scripts/verifier.sh` une fois, puis
  `git worktree remove <chemin>` et `git branch -d <branche>` (une commande git simple par appel :
  le harnais refuse les boucles). Trois agents ou plus, ou des agents en parallèle sur du code :
  skill `/lot-par-agents`.
- **Sur `main`, arbre partagé** : jamais de `git stash`, `reset`, `checkout -- .`, `add -A` ni
  `verifier.sh --corriger` (il refuse) ; ne lister que ses propres fichiers.

## Conduite

- **Fin de tour** : dire ce qui est fait, ce qui ne l'est pas, et comment reprendre. Après une
  interruption ou une reprise, relire `git status` et `git log` avant d'agir, et revérifier une
  question ancienne plutôt que la reposer telle quelle.
- **Ne pas élargir la demande** : ne jamais assouplir une validation, retirer une explication ou un
  garde-fou existant sans l'avoir proposé à Lino.
- **Modifier le code avec Edit/Write**, pas par heredoc ou script Python : le suivi des fichiers et
  `/rewind` ne voient que les premiers.
- **Une commande à faire lancer par Lino** dit où (poste, VPS, conteneur, interface Dokploy ou
  HubSpot), ce qu'elle fait et le résultat attendu ; un document cité l'est par son chemin et sa
  section.
- **Secrets** : jamais recopiés dans une réponse, un fichier ou une consigne d'agent ; si Lino en
  colle un, le signaler pour qu'il le fasse tourner.
- **Outils différés** (`EnterWorktree`, `ListAgents`, `SendMessage`, outils Playwright) : les charger
  par `ToolSearch` avant le premier appel.

## Exploitation

Un push sur `main` est redéployé en production par Dokploy dans la minute, migrations comprises.
Aucun accès aux logs ni à la base de production depuis le poste : Lino colle les logs. Déploiement,
variables d'environnement et routage : `README.md` § « Déploiement sur le VPS ». Skills de projet :
`/diagnostic-etude <numéro>` (anomalie sur une étude), `/deployer-carte` (upload HubSpot, depuis
`main` seulement), `/demo-locale` (voir l'admin avec des données, captures Playwright).

Répondre en français.
