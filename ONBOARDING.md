# Bienvenue sur ETIC Docs 👋

Tu viens de cloner le dépôt ? Ce guide est là pour t'aider à installer toutes les dépendances et te permettre de commcencer à travailler sur le repo serainement. Je te conseille de le lire en entier, mais tu peux aussi le donner à Claude pour qu'il réalise l'onboarding pour toi!

On ne recopie pas ici tout le détail : quand une commande est expliquée plus en profondeur
ailleurs (`README.md`, `hubspot-card/README.md`), on t'y renvoie.

## 1. Préparer ta machine

Le projet vit sous Linux. Si tu es sous Windows, passe par **WSL 2** (Ubuntu) et installe tout
**du côté WSL** : le dépôt dans ton dossier Linux (`~/…`, pas `/mnt/c/…`), Node aussi.
C'est la source de la plupart des surprises, alors autant partir du bon pied.

Ces outils-là sont à installer toi-même : ils touchent au système (`sudo`, services),
alors le script d'installation de l'étape 4 ne fait que les vérifier. Pas besoin de tout contrôler
à la main : si l'un d'eux manque ou est trop ancien, le script te le dira et s'arrêtera.

| Outil | Version | Comment l'installer (Ubuntu / WSL) |
|---|---|---|
| git, bash 4+, `flock`, `sha256sum`, curl | — | déjà là sur Ubuntu |
| Docker + Compose | Compose ≥ 2.24 | Docker Engine dans WSL : [guide Ubuntu](https://docs.docker.com/engine/install/ubuntu/), puis `sudo usermod -aG docker $USER` |
| Node.js | 24 LTS | par [nvm](https://github.com/nvm-sh/nvm), puis `nvm install 24` |
| GitHub CLI | — | `sudo apt install gh` |
| Claude Code | la dernière | `curl -fsSL https://claude.ai/install.sh \| bash` |
| Client PostgreSQL 18 | facultatif | seulement pour restaurer une sauvegarde |

Un conseil sous WSL : `verifier.sh` lance plusieurs suites de tests en parallèle et peut faire
geler la machine si la mémoire vient à manquer. Deux précautions :

- installe **earlyoom** (`sudo apt install earlyoom`). Quand la mémoire est presque pleine, il
  arrête le processus le plus gourmand, au lieu de laisser toute la machine se figer ;
- fixe une limite de mémoire à la VM (`memory=` et `swap=` dans le `.wslconfig` côté Windows).

## 2. Demander tes accès au responsable SI

Avant d'aller plus loin, envoie un petit message au responsable SI pour obtenir :

- l'accès au dépôt, et l'accès en lecture à `ETIC-INSA-Technologies/claude-outils` (le plugin
  Claude Code du projet) ;
- les valeurs du `.env` de développement ;
- les identifiants de test.hubspot@etic-insa.com créé exprès pour le **compte de test HubSpot** (52197696).
- si tu veux, un accès en lecture au dépôt frère `etic_members` (voir l'étape 7).

## 3. Cloner le dépôt

```bash
gh auth login && gh auth setup-git
git clone https://github.com/ETIC-INSA-Technologies/etic-docs.git ~/etic_docs && cd ~/etic_docs
```

Claude Code réutilisera ces identifiants GitHub pour installer son plugin : rien de plus à faire
de ce côté.

## 4. Lancer le script d'installation

Un seul script s'occupe de tout le reste. Lance-le depuis la racine du dépôt :

```bash
cd ~/etic_docs
scripts/installer-poste.sh
```

Il commence par vérifier que ta machine a bien tout ce qu'il faut (et te dit quoi installer
sinon), puis il :

- installe [uv](https://docs.astral.sh/uv/), qui installe à son tour le bon Python, puis crée
  le venv dans `backend/.venv` avec les versions exactes de `backend/uv.lock` ;
- installe les dépendances de l'admin et de la carte HubSpot, ainsi que le CLI HubSpot (`hs`) ;
- crée ton `.env` à partir de `.env.example` et le réseau Docker dont la stack a besoin.

Compte une à deux minutes. Tu peux le relancer quand tu veux, par exemple après un `git pull` qui
change les dépendances : il ne refait que ce qui est nécessaire.

## 5. Finir à la main

Le script termine par une petite liste « Reste à faire à la main ». Ce sont les choses qu'il ne
peut pas faire à ta place :

- **remplir ton `.env`** en suivant `README.md`, section « Démarrage rapide » : les `CHANGEME_…`
  avec les valeurs que le responsable SI t'a données, les lignes marquées « DEV », `APP_ENV=dev` et
  `CORS_ORIGINS`. Ce fichier ne se commite jamais ;
- **connecter le CLI HubSpot** au compte de test avec `hs account auth` (le détail est dans
  `hubspot-card/README.md`, section « Installation et déploiement », étape 2). Pour déployer la
  carte en production, connecte-le aussi au portail ETIC (8632125) avec un compte qui a les
  droits développeur.

Pour lancer l'API et l'admin ensuite, tout est dans `README.md`, sections « Démarrage rapide » et
« Développement ».

## 6. Installer le plugin Claude Code

Lance Claude Code à la racine du dépôt. Il devrait te proposer d'installer le plugin `methode`,
déclaré dans `.claude/settings.json`. Si ce n'est pas le cas, installe-le toi-même (une seule fois
par machine) :

```
/plugin marketplace add ETIC-INSA-Technologies/claude-outils
/plugin install methode@claude-outils
```

Installe ensuite l'agent `navigateur`, qui permet à Claude de regarder l'admin dans un Chromium
sans fenêtre :

```
/methode:installer-navigateur
```

S'il te manque Chromium, il te donnera la commande à lancer (`npx -y playwright@latest install
chromium`). L'agent apparaît à la session suivante.

⚠️ Ne lance **pas** `/methode:initialiser-methode` : le dépôt est déjà initialisé.

Et c'est tout pour Claude Code. Les skills du projet et l'agent `navigateur-hubspot` sont rangés dans `.claude/` : ils sont arrivés
avec le clone.

Deux petites choses à savoir, si tu touches à la carte :

- pour que `/voir-carte` puisse ouvrir HubSpot, l'agent `navigateur-hubspot` a besoin d'une
  session enregistrée. Lance une fois `scripts/connexion-navigateur-hubspot.sh` : une fenêtre
  s'ouvre, connecte-toi avec l'utilisateur du compte de test, puis ferme-la. Si l'agent te dit un
  jour que la session a expiré, relance simplement le script ;
- le serveur MCP `hubspot-test` permet à Claude de lire et d'écrire dans le compte de test. Il
  n'arrive pas avec le clone, il faut l'ajouter toi-même :
  1. dans un terminal, déclare-le (le `<client-id>` est à récupérer sur le compte hubsot de test) :
     ```bash
     claude mcp add --scope user --transport http hubspot-test https://mcp.hubspot.com \
       --client-id <client-id> --callback-port 8765
     ```
  2. dans Claude Code, tape `/mcp`, choisis `hubspot-test` puis « Authenticate » : HubSpot
     s'ouvre dans ton navigateur, connecte-toi avec l'utilisateur du compte de test.

## 7. (Facultatif) Ajouter ETIC Members

ETIC Members gère les identités et les droits. Il vaut le coup d'y jeter un œil avant de toucher
à l'authentification, aux rôles ou aux clients HTTP. Sans lui, tu as déjà l'essentiel : ses
contrats sont recopiés dans `docs/etic-members/` et `docs/etic-data/`.

Pour que Claude Code puisse le lire, clone-le à côté du dépôt, puis crée
`.claude/settings.local.json` (il n'est pas versionné) :

```json
{ "permissions": { "additionalDirectories": ["/home/<toi>/etic_members"] } }
```

## 8. Vérifier que tout fonctionne

Le moment de vérité :

```bash
scripts/demo-locale.sh start     # l'admin avec des données fictives, sans PostgreSQL ni SSO
scripts/demo-locale.sh stop
scripts/verifier.sh              # rejoue la CI ; la première fois, ça prend un moment
```

Pour savoir où tu en es, regarde la **dernière ligne** de `verifier.sh` :

- `✔` : tout est vert ;
- `⚠` : c'est vert, mais il manque quelque chose (Docker absent, dépendances en retard…). La
  commande à lancer est indiquée juste à côté ;
- `✘` : une étape a échoué. Le chemin de son journal est affiché : ouvre-le, la réponse y est.

## 9. Avant ta première tâche

Prends le temps de lire `README.md`. Son tableau « Documents » te dit quel document ouvrir
pour chaque sujet. La documentation est rangée en deux endroits :

- **à la racine**, la documentation activement utilisée pendant le développement, ces documents sont longs et décrivent tout le fonctionnement de l'app, lis seulement la section qui t'y intéresse
- **dans `docs/`**, la documentation externe

Pour le quotidien, retiens surtout ceci : une tâche se fait dans son propre worktree, puis se fusionne dans `main`. 
Et surtout fait très attention, **chaque push sur main part directement en production**.

Bon développement ! 🚀
