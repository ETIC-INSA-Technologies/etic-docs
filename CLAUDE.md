# ETIC Docs

Gestion documentaire des études d'ETIC : API FastAPI (`backend/`), admin React/Vite (`frontend/`),
carte HubSpot (`hubspot-card/`). Le Lot 1 (socle) et le Lot 2 (documents d'étude et intervenants,
leur génération, y compris composée — cahier §5.7 —, analyse du phasage technique par Claude) sont
**livrés**. Du Lot 3 (cahier §3.4), seul l'**envoi en signature électronique** (LiveConsent, cahier
§6.4) est spécifié et livré ; trésorerie et automatisations ne le sont pas. Les recettes de bout en
bout (cahier §13.2, §13.4, §13.5) restent à jouer sur les services réels. Un point non livré porte un
marqueur `TODO(Lot <n> — …§<section>)` (Lot 2 : avec son exigence, `TODO(Lot 2 — <exigence>,
§<section>)`) ; un endpoint non livré répond `501`.

## Où lire quoi

Les documents font foi mais sont longs (70 à 100 Ko) : lire le plan (`grep -n '^## '`), puis la
section utile, jamais le fichier entier.

| Tâche | Document, section |
|---|---|
| Exigence, périmètre, décision tranchée | `CAHIER_DES_CHARGES.md` (§3 lots, §13 recette, §15 décisions) |
| Conventions backend, modules, routes | `ARCHITECTURE.md` (§3 conventions, §7 routes, §11 tests) |
| Tables, colonnes, migrations, seed | `DATABASE.md` (§4 tables, §8 migrations) ; `README.md` § « Migrations » |
| HubSpot, Drive/Docs/Slides, LiveConsent, Anthropic | `INTEGRATIONS.md` (§1, §3, §4, §6 ; §7 points à confirmer) |
| Auth, SSO, droits ETIC Members | `docs/etic-members/AUTHENTICATION.md` §0 d'abord, puis le dépôt frère |
| Carte HubSpot : contrat, diagnostic, scopes | `hubspot-card/README.md` |
| Déploiement, variables, sauvegardes | `EXPLOITATION.md` (§1 déploiement, §3 sauvegarde, §4 hors dépôt) ; `.env.example` |
| Audits passés (synthèse, rapports) | `.git/audit/<date>-<sujet>/SYNTHESE.md` (non versionné) |

**Écrire dans un document** (tous, sauf les décisions datées du cahier §15) : l'état présent, une
seule fois. Ni date ni historique (git les tient), ni inventaire de symboles ou paraphrase du code
(le code les tient), ni fait dont un autre document est propriétaire — on y renvoie par
`FICHIER.md §x.y`, et une section renvoyée n'est ni renumérotée ni supprimée (`ARCHITECTURE.md` §13 ;
`backend/tests/test_redaction_documents.py` le contrôle).

Un module, une convention ou une route d'`ARCHITECTURE.md`, une table de `DATABASE.md`, un contrat
d'`INTEGRATIONS.md` qui change : le document se met à jour **dans le même commit**.

## Dépôt frère : ETIC Members

ETIC Members est la source des identités, des droits et de plusieurs objets de l'API que ce dépôt
manipule aussi. Accessible en lecture sur le poste de Lino : `/home/linov/etic-members` (déclaré
dans `.claude/settings.local.json`, non versionné ; ailleurs, s'en tenir aux contrats recopiés).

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

**Fin de tâche : `scripts/verifier.sh [backend|contrat|admin|carte|migrations|images]`** (sans cible : tout).
Il rejoue les jobs de la CI (ruff, pytest, `gen:api`, oxlint, vitest, build, carte, cycle PostgreSQL
des migrations), une ligne par étape, et **ne relance pas une étape dont les fichiers n'ont pas changé**
depuis son dernier succès. `--corriger` applique d'abord ruff et prettier (en worktree seulement) ;
`--force` ignore le cache. **Lire la dernière ligne** : `✔` tout a été joué ; `⚠` vert mais quelque
chose reste à faire (étape non jouée faute de Docker, `openapi.gen.ts` régénéré à commiter, venv ou
`node_modules` différents de leur lockfile — la commande de mise à niveau est donnée —,
vulnérabilité trouvée par `npm audit`, que la CI refusera, ou par `pip-audit` sur `uv.lock`).
Un échec affiche la fin de son journal et le chemin du journal complet : le lire, ne pas relancer
pour voir la sortie. Ne pas lancer de suite complète à la main.

En itération, seulement le(s) fichier(s) concerné(s) :
- Backend, depuis `backend/` : `.venv/bin/python -m pytest tests/test_auth_admin.py`. Sans `-q`
  (déjà dans `addopts`) et sans `| tail` (il masque le code de retour et le nom du test fautif).
  L'interpréteur est toujours `backend/.venv/bin/python` (ruff : `backend/.venv/bin/ruff`).
- Admin, depuis `frontend/` : `npx vitest run src/pages/X.test.tsx`.
- Carte, depuis `hubspot-card/src/app/cards/` : `npx vitest run CarteEtude.test.tsx` (et tout
  npm) ; mais `hs` depuis `hubspot-card/`.

Pièges fréquents : 100 colonnes, docstrings et commentaires compris (E501, que `ruff format` ne
corrige pas) ; Prettier ne concerne que la carte ; `openapi.gen.ts` se régénère après tout changement
de schéma exposé (`verifier.sh contrat` le fait) ; une dépendance du backend ajoutée ou bornée dans
`pyproject.toml` impose `uv lock` (depuis `backend/`) et le commit de `uv.lock` — la CI refuse un
lock en retard.

## Travail en parallèle

Méthode du plugin `methode` (dépôt claude-outils) : `docs/convention.md` du plugin la détaille.

- **Toute tâche qui modifie du code se fait dans un worktree créé depuis `main`** : `EnterWorktree`
  (outil différé : `ToolSearch`), puis `scripts/preparer-worktree.sh` (relie venv et `node_modules`
  au checkout principal — ne jamais y lancer `pip install` ni `npm install`, qui écriraient dans
  ceux de `main` ; un `package-lock.json` modifié reçoit du script des `node_modules` propres au
  worktree). Ne pas créer un worktree depuis une branche non fusionnée (seuls les
  sous-agents partent de la branche de leur session). Lecture, diagnostic, audit sans
  correction : sur `main`, rien à commiter.
- **Un worktree part du dernier commit** : il ne voit pas les modifications non commitées de `main`.
  Si la tâche en dépend, demander à Lino de les commiter avant de commencer.
- **Fin de tâche, sans attendre qu'on le demande** : `scripts/verifier.sh` vert, puis une relecture
  (outil Skill) **à la mesure du risque** :
  - **risque faible** — diff petit (≤ 150 lignes hors tests et `openapi.gen.ts`) **sans changement
    de contrat** : UI, textes, styles, documentation, tests seuls → un seul passage,
    `/code-review low` ;
  - **sinon** — route, schéma exposé ou contrat d'API, migration, action destructrice ou
    irréversible, intégration externe (HubSpot, Drive, IA), auth et droits, ou diff plus gros →
    `/simplify` puis `/code-review medium` ;
  - **aspect sensible pour la sécurité** — authentification, sessions, droits et contrôle d'accès ;
    secrets, clés, chiffrement ; entrée non fiable qui atteint une requête SQL, une commande
    shell, un chemin de fichier, du HTML ou une désérialisation ; upload, redirection, requête
    sortante vers une URL fournie ; cookies, CORS, CSP et en-têtes de sécurité ; exposition
    réseau, permissions, secrets ou droits de la CI et du déploiement → `/simplify`,
    `/code-review medium`, puis `/security-review` en dernier, sur le diff final. Ici :
    - auth, sessions, droits : `backend/app/auth/` (SSO ETIC Members, session, `require_permission`
      de `deps.py`, signature HubSpot de la carte, jetons de dépôt et de liage),
      `backend/app/api/v1/auth.py` (redirections et cookie du SSO), `frontend/src/auth/`,
      `frontend/src/app/ProtectedRoute.tsx` ;
    - secrets et chiffrement : `backend/app/core/config.py`, `backend/app/core/chiffrement.py`,
      `.env.example` ;
    - entrées non fiables : dépôt de fichiers (`api/v1/documents.py`, `api/v1/phasage.py`),
      rappel LiveConsent (`api/v1/signature.py`), appels de la carte (`api/v1/carte.py`),
      texte transmis à Claude (`integrations/ia/prompt.py`) ;
    - en-têtes, CORS, origine, débit : middlewares de `backend/app/main.py`,
      `backend/app/auth/origine.py`, `backend/app/core/limitation_debit.py`,
      `frontend/nginx.conf` ;
    - CI et déploiement : `.github/workflows/ci.yml`, `docker-compose.yml`, `*/Dockerfile`,
      scopes et URL permises de la carte (`hubspot-card/src/app/app-hsmeta.json`), rôles de la
      base ETIC Data (`docs/etic-data/`) ;
  - dans le doute, le circuit complet (avec `/security-review` si le doute porte sur la
    sécurité) ; le niveau retenu est dit dans la question de fusion.

  Corrections appliquées et revérifiées, commit sur sa branche (`git add <ses fichiers>`). Puis
  **demander à Lino : « Fusionner `<branche>` dans main ? »**, avec le résumé et la dernière ligne
  de `verifier.sh`.
- **Sur son accord, fusionner en squash** : `ExitWorktree` (garder le worktree), puis sur `main`
  `git merge --squash <branche>` — un seul commit par tâche sur `main`, pas de commits
  intermédiaires ni de commit de fusion. Résoudre les conflits (documents compris),
  `scripts/verifier.sh` une fois, puis `git commit` : titre ≤ 72 caractères qui dit la tâche,
  corps qui résume ses commits (`git log --oneline main..<branche>`). Enfin `git worktree remove
  <chemin>` et `git branch -D <branche>` (`-D` : après un squash, git ne voit pas la branche comme
  fusionnée). **Jamais de push** : un push sur `main` part en production, c'est Lino qui pousse.
- **Sous-agents** qui modifient du code : `subagent_type: "methode:implementeur"` (son worktree
  part du HEAD de la session) ; un audit en lecture seule : `subagent_type: "methode:auditeur"`
  (plugin `methode`, dépôt `ETIC-INSA-Technologies/claude-outils`, déclaré dans
  `.claude/settings.json` ; ces agents génériques lisent ce fichier pour les commandes, cibles et
  documents du projet). Un agent qui écrit une migration nomme la cible `migrations` : sans
  Docker, `verifier.sh` sort alors en code 3 et le cycle PostgreSQL reste à jouer. La session
  fusionne chaque branche d'agent dans la sienne dès son rapport, lance `verifier.sh`, puis
  supprime aussitôt le worktree et la branche de l'agent (une commande git simple par appel : le
  harnais refuse les boucles) ; les correctifs se font dans sa propre branche. Puis fin de tâche
  comme ci-dessus.
- **Navigateur** : seulement par le sous-agent `subagent_type: "navigateur"` (portée utilisateur,
  `~/.claude/agents/`, installé par `/methode:installer-navigateur`), pas de MCP Playwright dans
  la session — il démarrait avec chaque session (~200 Mo chacune) et a contribué à saturer WSL.
  L'agent démarre le sien, le ferme, nettoie ses restes et rend ses captures sous
  `.playwright-mcp/`, que la session supprime après les avoir lues avant de lancer
  `bash ~/.claude/scripts/nettoyer-playwright.sh` (arrête les serveurs et navigateurs Playwright
  orphelins si l'agent a échoué). À n'appeler que pour voir un écran, pas pour ce que vitest
  couvre. Playwright est lent et coûteux : **contrôle final d'une fonctionnalité terminée**
  (après `verifier.sh` vert, avant la relecture), tous les contrôles dans un même passage, puis un
  recontrôle ciblé par défaut corrigé — pas pour développer la fonctionnalité. La carte dans une
  vraie fiche du compte de test : skill `/voir-carte` (agent `navigateur-hubspot`).
- **Modèle d'un sous-agent, à la mesure de sa tâche** (paramètre `model` de l'outil Agent, même
  critère que la relecture) : tâche bornée et mécanique **sans changement de contrat** — UI,
  textes, styles, documentation, tests seuls, petit diff — → `model: "sonnet"` ; route, schéma
  exposé ou contrat d'API, migration, action destructrice ou irréversible, intégration externe,
  auth et droits, ou tâche qui demande du jugement → pas de `model`, l'agent garde celui de la
  session. Dans le doute, le modèle de la session. Le rapport de la session dit le modèle retenu
  pour chaque agent.
- **Sur `main`, arbre partagé** : jamais de `git stash`, `reset`, `checkout -- .`, `add -A` ni
  `verifier.sh --corriger` (il refuse) ; ne lister que ses propres fichiers.

## Conduite

- **Fin de tour** : dire ce qui est fait, ce qui ne l'est pas, et comment reprendre. Après une
  interruption ou une reprise, relire `git status` et `git log` avant d'agir, et revérifier une
  question ancienne plutôt que la reposer telle quelle. Sessions disparues après un redémarrage
  (restées dans leur worktree) : `/methode:reprendre-sessions`, ou `scripts/reprendre-sessions.sh`
  depuis un terminal, les rouvre, un onglet chacune.
- **Ne pas élargir la demande** : ne jamais assouplir une validation, retirer une explication ou un
  garde-fou existant sans l'avoir proposé à Lino.
- **Modifier le code avec Edit/Write**, pas par heredoc ou script Python : le suivi des fichiers et
  `/rewind` ne voient que les premiers.
- **Une commande à faire lancer par Lino** dit où (poste, VPS, conteneur, interface Dokploy ou
  HubSpot), ce qu'elle fait et le résultat attendu ; un document cité l'est par son chemin et sa
  section.
- **Secrets** : jamais recopiés dans une réponse, un fichier ou une consigne d'agent ; si Lino en
  colle un, le signaler pour qu'il le fasse tourner.
- **Outils différés** (`EnterWorktree`, `ListAgents`, `SendMessage`) : les
  charger par `ToolSearch` avant le premier appel.

## Exploitation

Un push sur `main` est redéployé en production par Dokploy dans la minute, migrations comprises.
Aucun accès aux logs ni à la base de production depuis le poste : Lino colle les logs. Déploiement,
variables d'environnement et routage : `EXPLOITATION.md` §1. Skills de projet :
`/deployer-carte [prod|dev]` (upload HubSpot : `prod` depuis `main` seulement, `dev` sur le compte
de test), `/demo-locale` (voir l'admin avec des données, captures par l'agent `navigateur`),
`/voir-carte` (la carte terminée dans une fiche du compte de test, agent `navigateur-hubspot`).
MCP HubSpot : `claude_ai_HubSpot` = portail de **production** 8632125 ; `hubspot-test` = compte
de test développeur 52197696 — y faire tout essai d'écriture.

Répondre en français.
