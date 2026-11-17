# ETIC Docs

Gestion documentaire des études d'ETIC : API FastAPI (`backend/`), admin React/Vite (`frontend/`),
carte HubSpot (`hubspot-card/`). Le Lot 1 (socle) et le Lot 2 (documents d'étude et intervenants,
leur génération, y compris composée — cahier §5.7 —, analyse du phasage technique par Claude) sont
**livrés**. Du Lot 3 (cahier §3.4), seuls l'**envoi en signature électronique** (LiveConsent, cahier
§6.4), le **canal Slack des intervenants**, les **notifications Slack de la signature** et les
**alertes Slack** (cahier §6.7), et le **journal des erreurs** (cahier §8.7), sont spécifiés et livrés ; trésorerie et autres automatisations ne le sont pas. Les recettes de bout en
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
| HubSpot, Drive/Docs/Slides, LiveConsent, Anthropic, Slack | `INTEGRATIONS.md` (§1, §3, §4, §6, §8 ; §7 points à confirmer) |
| Auth, SSO, droits ETIC Members | `docs/etic-members/AUTHENTICATION.md` §0 d'abord, puis le dépôt frère |
| Carte HubSpot : contrat, diagnostic, scopes | `hubspot-card/README.md` |
| Déploiement, variables, sauvegardes | `EXPLOITATION.md` (§1 déploiement, §3 sauvegarde, §4 hors dépôt) ; `.env.example` |

**Écrire dans un document** (tous, décisions du cahier §15 comprises) : l'état présent, une
seule fois. Ni date ni historique (git les tient), ni inventaire de symboles ou paraphrase du code
(le code les tient), ni fait dont un autre document est propriétaire — on y renvoie par
`FICHIER.md §x.y`, et une section renvoyée n'est ni renumérotée ni supprimée (`ARCHITECTURE.md` §13 ;
`backend/tests/test_redaction_documents.py` le contrôle).

Un module, une convention ou une route d'`ARCHITECTURE.md`, une table de `DATABASE.md`, un contrat
d'`INTEGRATIONS.md` qui change : le document se met à jour **dans le même commit**.

## Dépôt frère : ETIC Members

ETIC Members est la source des identités, des droits et de plusieurs objets de l'API que ce dépôt
manipule aussi. Accessible sur le poste de développement : `/home/linov/etic_members`
(déclaré dans `.claude/settings.local.json`, non versionné ; ailleurs, s'en tenir aux contrats
recopiés).

**Y aller avant d'écrire du code qui touche à un objet partagé** — auth/SSO, RBAC, membres, rôles,
clients HTTP, journalisation, conventions Alembic. Même arborescence (`backend/app/{api,auth,core,
models,schemas,services}`), mêmes outils : ce qui y est déjà résolu se réutilise plutôt que se
réinventer, et un modèle divergent des deux côtés est un bug, pas un choix.

Ce n'est pas une dépendance de build ; une modification s'y fait selon son propre `CLAUDE.md`. Son
admin est dans `admin-frontend/` (pas `frontend/`). Les contrats qu'il publie sont recopiés dans `docs/etic-members/`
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
  (déjà dans `addopts`).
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
  au checkout principal ; un `package-lock.json` modifié reçoit du script des `node_modules`
  propres au worktree). Ne pas créer un worktree depuis une branche non fusionnée (seuls les
  sous-agents partent de la branche de leur session). Lecture, diagnostic, audit sans
  correction : sur `main`, rien à commiter.
- **Un worktree part du dernier commit** : il ne voit pas les modifications non commitées de `main`.
  Si la tâche en dépend, demander à l'utilisateur de les commiter avant de commencer.
- **Fin de tâche, sans attendre qu'on le demande** : `scripts/verifier.sh` vert, puis une relecture
  (outil Skill) **à la mesure du risque** :
  - **risque faible** — diff petit (≤ 150 lignes hors tests et `openapi.gen.ts`) **sans changement
    de contrat** : UI, textes, styles, documentation, tests seuls → un seul passage,
    `/code-review low` ;
  - **sinon** — route, schéma exposé ou contrat d'API, migration, action destructrice ou
    irréversible, intégration externe (HubSpot, Drive, IA), auth et droits, ou diff plus gros →
    `/simplify` puis `/code-review medium` ;
  - dans le doute, le circuit complet. Les réponses ne disent ni le niveau retenu ni pourquoi.

  Corrections appliquées et revérifiées, commit sur sa branche (`git add <ses fichiers>`). Puis
  **demander à l'utilisateur : « Fusionner `<branche>` dans main ? »**, avec le résumé et la
  dernière ligne de `verifier.sh`.
- **Sur son accord, fusionner en squash** : `ExitWorktree` (garder le worktree), puis sur `main`
  `git merge --squash <branche>` — un seul commit par tâche sur `main`, pas de commits
  intermédiaires ni de commit de fusion. Résoudre les conflits (documents compris),
  `scripts/verifier.sh` une fois, puis `git commit` : titre ≤ 72 caractères qui dit la tâche,
  corps qui résume ses commits (`git log --oneline main..<branche>`). Enfin `git worktree remove
  <chemin>` et `git branch -D <branche>` (`-D` : après un squash, git ne voit pas la branche comme
  fusionnée). **Pas de push** : un push sur `main` part en production, c'est l'utilisateur qui
  pousse.
- **Sous-agents** qui modifient du code : `subagent_type: "methode:implementeur"` (son worktree
  part du HEAD de la session ; plugin `methode`, dépôt `ETIC-INSA-Technologies/claude-outils`,
  déclaré dans `.claude/settings.json` ; il lit ce fichier pour les commandes, cibles et documents
  du projet) ; un audit sans correction : `general-purpose`, consigne de ne rien modifier et de
  rendre des constats vérifiés (`fichier:ligne`, preuve, gravité). Un agent qui écrit une
  migration nomme la cible `migrations` : sans Docker, `verifier.sh` sort alors en code 3 et le
  cycle PostgreSQL reste à jouer. La session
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
- **Modèle d'un sous-agent** : `implementeur`, `navigateur` et `navigateur-hubspot` sont
  sur Sonnet par défaut, comme les skills `/deployer-carte`, `/demo-locale` et `/voir-carte`.
  Leur passer `model: "opus"` quand la tâche demande du jugement, même critère que la relecture
  (route, schéma exposé ou contrat d'API, migration, action destructrice, intégration externe,
  auth et droits). `Explore` et `general-purpose` prennent sinon le modèle de la session : leur
  passer `model: "sonnet"` pour une recherche ou une tâche mécanique. Le rapport de la session dit
  le modèle retenu pour chaque agent.
- **Garde-fous** (hooks du plugin `methode`) : sur le checkout principal, arbre partagé, ils
  refusent toute modification d'un fichier suivi hors d'une fusion en cours (Edit/Write,
  cp/mv/rm, stash, reset --hard, restauration de l'arbre, clean, changement de branche, merge
  hors squash, pull, rebase, commit hors squash) ; partout, `git add -A`, `commit -a`, une
  installation en worktree, l'écriture d'un fichier du dépôt par le shell et un test tronqué par
  `| tail` ; ils demandent l'accord pour tout push et tout `gh pr merge`. Les écritures du MCP
  HubSpot de production demandent aussi l'accord (`.claude/settings.json`). Lire leur motif, ne
  pas les contourner.
- **Session isolée dans un worktree** : le harnais refuse les commandes trop complexes pour être
  vérifiées (variables, boucles, `$(…)`, heredoc, arithmétique) et les commandes git qui visent un
  autre dossier (claude-outils, etic-packages : avant `EnterWorktree` ou après `ExitWorktree`).
  Une commande simple par appel ; un fichier temporaire s'écrit avec Write dans le scratchpad.

## Conduite

- **Fin de tour** : d'abord, en une ligne, ce qu'on attend de l'utilisateur — rien (terminé), un
  accord (« Fusionner `<branche>` dans main ? »), une information, une décision (options et
  recommandation), ou le feu vert pour continuer (ce qui reste). Ensuite, court : ce qui change
  pour lui, ce qui n'est pas fait, comment reprendre. Ni récit du travail ni du circuit de
  vérification ; un détail technique seulement s'il sert sa réponse.
- **Reprise** : après une interruption, relire `git status` et `git log` avant d'agir, et
  revérifier une question ancienne plutôt que la reposer telle quelle. Sessions disparues après
  un redémarrage (restées dans leur worktree) : `/methode:reprendre-sessions`, ou
  `scripts/reprendre-sessions.sh` depuis un terminal, les rouvre, un onglet chacune.
- **Ne pas élargir la demande** : ne jamais assouplir une validation, retirer une explication ou un
  garde-fou existant sans l'avoir proposé à l'utilisateur.
- **Modifier le code avec Edit/Write**, pas par script Python : le suivi des fichiers et `/rewind`
  ne voient que les premiers (redirections, `tee` et `sed -i` sont refusés par hook).
- **Une commande à faire lancer par l'utilisateur** dit où (poste, VPS, conteneur, interface
  Dokploy ou HubSpot), ce qu'elle fait et le résultat attendu ; un document cité l'est par son
  chemin et sa section.
- **Secrets** : jamais recopiés dans une réponse, un fichier ou une consigne d'agent ; si
  l'utilisateur en colle un, le signaler pour qu'il le fasse tourner.
- **Outils différés** (`EnterWorktree`, `ListAgents`, `SendMessage`) : les
  charger par `ToolSearch` avant le premier appel.

## Exploitation

Un push sur `main` est redéployé en production par Dokploy dans la minute, migrations comprises.
Aucun accès aux logs ni à la base de production depuis le poste : l'utilisateur colle les logs.
Déploiement, variables d'environnement et routage : `EXPLOITATION.md` §1. Skills de projet :
`/deployer-carte [prod|dev]` (upload HubSpot : `prod` depuis `main` seulement, `dev` sur le compte
de test), `/demo-locale` (`scripts/demo-locale.sh start` : l'admin avec des données, connexion par
un faux ETIC Members, sources locales d'etic-packages par défaut, captures par l'agent `navigateur`),
`/voir-carte` (la carte terminée dans une fiche du compte de test, agent `navigateur-hubspot`).
MCP HubSpot : `claude_ai_HubSpot` = portail de **production** 8632125 ; `hubspot-test` = compte
de test développeur 52197696 — y faire tout essai d'écriture.

Répondre en français.
