# ETIC Docs

Application de gestion documentaire des études d'**ETIC**, la Junior-Entreprise de l'INSA.
Elle se présente sous deux formes : une **carte dans HubSpot**, sur la fiche Transaction, et une
**interface d'administration web** sur `docs.etic-insa.com`. Les identités et les droits viennent
d'**ETIC Members** ; les fichiers vivent sur un **Drive partagé Google** ; PostgreSQL porte les
métadonnées et le **JSON d'étude**.

---

## ⚠ État du dépôt — Lots 1 et 2 livrés, à recetter

`ARCHITECTURE.md` §1 fait foi. Le Lot 1 (socle) et le Lot 2 — documents d'étude et documents
intervenants, leur génération, analyse du phasage technique par Claude — sont **livrés** ; leurs
recettes de bout en bout (`CAHIER_DES_CHARGES.md` §13.2 et §13.4) restent à jouer sur le portail
HubSpot, le Drive et l'API Anthropic réels. **`RECETTE_LOT2.md` en est la fiche de passage** : ce
qu'il faut activer avant de commencer, les onze étapes et ce qu'on doit voir à chacune. Le Lot 3 — signature LiveConsent, trésorerie,
automatisations, recherche vectorielle — n'est pas cadré : le cahier n'en retient que les
contraintes d'extensibilité (§3.4). État en résumé :

| Ce qui est **réel et testé** | Ce qui **reste** |
|---|---|
| Configuration, base, migrations (exercées sur PostgreSQL 18 à chaque CI : `upgrade`, `downgrade`, `upgrade`), seed, journalisation structurée | **Aucun stub** : plus aucun endpoint ne répond `501` |
| Authentification complète : SSO ETIC Members, gardes de permission, signature HubSpot, liaison de compte (AUTH-01 à AUTH-06) | La **recette de bout en bout** (`CAHIER_DES_CHARGES.md` §13.2) sur le portail HubSpot et le Drive réels : ses étapes sont couvertes par des tests, ce qui n'est pas la même chose que d'avoir été jouées |
| Clients d'intégration avec timeouts et retries : HubSpot, Drive, annuaire, abstraction signature | Le **compte rendu du test de restauration** (DEP-03), qui demande un dump réel |
| Référentiel des types et balises (ADM-03), import de documents (ADM-02), contexte d'étude agrégé (GEN-01), resynchronisation HubSpot (MET-09) | La vérification des droits du journal d'audit **sur ETIC Data même** (`\dp evenements_audit`) : la CI l'exerce sur une base jetable provisionnée à l'identique, pas sur la production |
| Création d'une étude CE / CC / BC depuis la carte ou l'admin, incohérences étude ↔ transaction (§5.1.1) ; identifiant d'étude (MET-13/14/15), rôles HubSpot (MET-03), statuts (DATA-03), audit (NFR-04) | |
| Schéma du JSON d'étude en version 4 (MET-06/07/11), paramètres dont la clé Claude chiffrée en écriture seule (ADM-04, NFR-02), export (MET-12) | |
| Édition libre du JSON avec contrôle d'incohérence à la confirmation (MET-17), synchronisation à l'action (MET-10), anti-rejeu des requêtes signées (NFR-09) | |
| Analyse du phasage technique par Claude : dépôt par lien à usage unique (AUTH-09), extraction déclarant ses manques (PHA-02), états persistés (PHA-03), complément depuis la transaction — prix du JEH, intervenants, répartition saisie — et cohérence bloquante (PHA-04), issues de l'attente (PHA-05), aperçu et application (PHA-06) | Les **essais sur l'API Anthropic réelle** : compatibilité de la réflexion adaptative avec la sortie structurée, plafond de sortie, lecture des semaines d'un vrai phasage |
| Génération : copie du template, remplacement des balises, export PDF (GEN-03/05), refus listant les données manquantes (GEN-04), régénération (GEN-06), contexte intervenant jamais persisté (GEN-07), rétribution (GEN-08) | L'**activation des API Google Docs et Slides** dans le projet Cloud : sans elle, `403 accessNotConfigured` remonté comme une panne du Drive |
| Documents intervenants (MET-16, MET-18), référentiel des types entièrement administré — rôles destinataires (MET-05), archivage, suppression d'un type inutilisé, templates choisis dans le Drive (ADM-03) | Deux générations **simultanées** du même document créeraient deux brouillons : course non fermée, limite connue |

**Un stub ne ment pas sur son état** : il répond `501` (`not_implemented`), jamais `200` avec une
donnée inventée, et il cite l'exigence qu'il porte. Tout point non livré porte un marqueur
grep-able `TODO(Lot <n> — <exigence>, §<section>)` — le Lot 3, non spécifié, peut ne citer
qu'une section (forme vérifiée par `backend/tests/test_stubs.py`) :

```bash
# Code suivi seulement : ni node_modules, ni documentation, ni les exemples du test de forme.
git grep -n "TODO(Lot 2 —" -- backend frontend hubspot-card ':!*.md' ':!*/test_stubs.py'  # rien
git grep -n "TODO(Lot 3 —" -- backend frontend hubspot-card ':!*.md' ':!*/test_stubs.py'
```

**Toutes les questions du cahier sont tranchées** (`CAHIER_DES_CHARGES.md` §15, 2026-09-18), et
celles qui fixaient l'évolution du code livré au Lot 1 sont désormais appliquées : statut choisi
obligatoirement à l'import (§15.3, ADM-02), pourcentages par défaut de frais de gestion et
d'éco-participation dans les paramètres (§15.8 amendée le 2026-10-04 : le JSON porte des
**montants**, saisis depuis la carte en % du prix total signé ou en euros), JSON d'étude sans saisie, alimenté par HubSpot et par le
phasage technique (§15.5, §5.4). La carte bloquée sans compte ETIC Members (§15.4) est le
comportement livré.

À cela s'ajoutent les **points à confirmer auprès des services externes**, recensés dans
`INTEGRATIONS.md` §7 — reconstruction de l'URI signée derrière le reverse proxy, rôle du compte de
service sur le Drive partagé, classement « sensible » des propriétés de contact lues à la
génération (et donc besoin d'un scope `sensitive.read`, à constater en recette du Lot 2),
conditions de traitement des données par Anthropic avant la mise en service du Lot 2.

---

## Carte du dépôt — où lire quoi

Les documents de référence et leurs responsabilités. En cas de désaccord entre deux d'entre eux, c'est la source de
vérité de la colonne de droite qui tranche.

| Document | Ce qu'on y trouve | Autorité |
|---|---|---|
| **`CAHIER_DES_CHARGES.md`** | Le **quoi** et le **pourquoi** : besoins, règles métier, exigences numérotées (`AUTH-…`, `MET-…`, `INT-…`, `NFR-…`) et leurs critères d'acceptation, risques, découpage en lots, décisions `§15` (toutes tranchées). Numérotation `§X.Y` **stable**. | Fonctionnel |
| **`ARCHITECTURE.md`** | Le **comment** : couches, conventions, noms de modules, signatures des seams partagés, routes, CI, déploiement. **Contrat contraignant** — renommer un symbole listé impose de mettre ce document à jour dans le même commit. | Technique |
| **`DATABASE.md`** | Le schéma **effectif** de la base `eticdocs` : tables, colonnes, contraintes, index, ERD, rôles PostgreSQL, revue RGPD. Tenu à jour **dans le même commit** que la migration Alembic correspondante. | Données |
| **`INTEGRATIONS.md`** | Les contrats **externes** : HubSpot (scopes, signature), ETIC Members (SSO, annuaire), Google Drive, abstraction de signature, non-intégration Pennylane, Anthropic (Lot 2). Et la liste des **points à confirmer**. | Intégrations |
| **`README.md`** *(ce fichier)* | Installation, développement, tests, déploiement, **restauration de sauvegarde**, actions de configuration hors dépôt. | Exploitation |
| `RECETTE_LOT2.md` | La **fiche de passage** de la recette du Lot 2 (`CAHIER_DES_CHARGES.md` §13.4) : prérequis à activer, étapes et résultat attendu à chacune. | Recette |
| `CLAUDE.md`, `.claude/` | Consignes de travail des sessions Claude Code, agents et skills de projet. | Outillage |
| `docs/etic-members/` | Documentation **de référence** d'ETIC Members (SSO, annuaire, architecture). **Non modifiée**, jamais dupliquée : on y renvoie. | ETIC Members |
| `docs/etic-data/README.md` | L'**instance PostgreSQL mutualisée** qui héberge la base `eticdocs` : hôte, rôles, cloisonnement, sauvegardes, restauration. | Base de données (infra) |
| `.env.example` | **Toutes** les variables d'environnement, commentées une par une. | Configuration |

Arborescence du code (détail dans `ARCHITECTURE.md` §2) :

```
etic-docs/
├── backend/        FastAPI · SQLAlchemy 2 · Alembic — app/{core,models,schemas,auth,integrations,services,api}
├── frontend/       Admin React 19 + TypeScript + Vite + Tailwind + TanStack Query
├── hubspot-card/   Projet développeur HubSpot — UI Extension React (fiche Transaction)
├── docs/           Références externes non modifiées — etic-members/ · etic-data/
├── scripts/        Outillage du poste — verifier.sh (jobs de la CI), worktrees, démo locale
├── docker-compose.yml   api · frontend (toujours) · postgres · backup (profil `dev`)
└── .github/             CI — sept jobs bloquants (workflows/ci.yml)
```

---

## Prérequis

| Outil | Version | Pour quoi |
|---|---|---|
| Docker + Docker Compose v2 | Compose ≥ 2.24 (`env_file` en forme longue, `configs.content`) | Stack complète |
| Python | **3.12+** | Backend |
| Node.js | **24 LTS** (« Krypton », version utilisée par la CI) | Front admin et carte HubSpot |
| PostgreSQL client (`psql`, `pg_restore`) | **18** — la majeure d'ETIC Data (`docs/etic-data/README.md`) | Restauration de sauvegarde |
| Réseau Docker `dokploy-network` | `docker network create dokploy-network` | Déclaré `external` par la stack : sur le VPS il existe déjà, sur un poste il faut le créer une fois |

---

## Démarrage rapide

```bash
git clone <url-du-depot> etic-docs && cd etic-docs

# 0. Réseau attendu par la stack (existe déjà sur le VPS, pas sur un poste)
docker network create dokploy-network 2>/dev/null || true

# 1. Configuration : toutes les variables sont documentées dans .env.example
cp .env.example .env
$EDITOR .env          # remplacer TOUTES les valeurs CHANGEME_…
                      # ET, section 2, basculer DATABASE_URL / DATABASE_URL_OWNER
                      # sur les lignes « DEV » (hôte `postgres`) : les valeurs
                      # actives visent ETIC Data, l'instance de production
                      # ET, sur un poste, APP_ENV=dev et `,http://localhost:5173`
                      # ajouté à CORS_ORIGINS (le fichier vise la production)

# 2. Démarrage de la stack, base incluse (migrations et seed joués par le conteneur api)
docker compose --profile dev up -d --build

# 3. Vérification
curl -s http://127.0.0.1:8001/health
docker compose --profile dev ps
```

L'admin est alors servie sur `http://127.0.0.1:8081` et l'API sur `http://127.0.0.1:8001`.
**Les ports ne sont publiés que sur la boucle locale** : en production, c'est le Traefik de Dokploy
qui expose l'application, en passant par le réseau Docker et non par ces ports (voir
« Déploiement »).

> **`--profile dev` n'est pas un détail.** Le service `postgres` — et le service `backup` qui en
> dépend — porte le profil Compose `dev` : il ne démarre **que** si ce profil est activé. En
> production, la base `eticdocs` vit sur **ETIC Data**, l'instance PostgreSQL mutualisée du VPS
> (`docs/etic-data/README.md`, `CAHIER_DES_CHARGES.md` §10.1), et la commande est simplement
> `docker compose up -d --build`. Voir « Déploiement → Les deux modes de base de données ».

> **L'application refuse de démarrer si un secret requis manque** ou est resté au placeholder
> `CHANGEME_` (NFR-02). C'est voulu : une API qui répond « healthy » avec des sessions forgeables est
> le pire mode de panne. Le message d'erreur nomme la variable fautive.

---

## Variables d'environnement

**Une seule source** : `.env.example`, où chaque variable est commentée (rôle, où l'obtenir,
caractère secret, valeur par défaut). La liste normative est celle d'`ARCHITECTURE.md` §3.2 ;
`.env.example` y ajoute les variables d'infrastructure (rôles PostgreSQL de `DATABASE.md` §9, ports,
sauvegarde).

Règles :

- **`.env` n'est jamais commité.** `.gitignore` couvre `.env`, `.env.*` (sauf `.env.example`), les
  clés Google, les certificats et les dumps.
- **Convention de placeholder** : toute valeur non renseignée commence par `CHANGEME_`. La garde de
  démarrage (`app/core/config.py::check_startup_configuration`) refuse de démarrer si un secret
  requis est vide **ou** commence par `CHANGEME_`.
- **Deux rôles PostgreSQL distincts** (`DATABASE.md` §9) : `DATABASE_URL` utilise `eticdocs_app`
  (exécution) et `DATABASE_URL_OWNER` utilise `eticdocs_owner` (migrations). L'application ne tourne
  jamais avec des droits DDL.
- **`DATABASE_URL` est le seul point de bascule** entre la base en conteneur (profil `dev`) et
  **ETIC Data** (production, hôte `etic-data-cb7s2d`). Aucun fichier d'override : seul l'hôte de
  l'URL change.
- **`ADMIN_BASE_URL` est un contrat avec ETIC Members** : le backend en dérive la `redirect_uri`
  du SSO, `{ADMIN_BASE_URL}/api/v1/auth/callback` — soit
  `https://docs.etic-insa.com/api/v1/auth/callback`. ETIC Members la compare **octet pour octet**
  à l'URL enregistrée dans son admin ; changer le domaine impose de mettre à jour la déclaration
  **avant** le déploiement.
- **Un secret ne quitte jamais le serveur.** Ni `ETIC_APP_SECRET`, ni `HUBSPOT_PRIVATE_APP_TOKEN`,
  ni `GOOGLE_SERVICE_ACCOUNT_JSON` n'apparaissent dans un bundle frontend ou dans un log.
- **Délais des appels Google** (`INTEGRATIONS.md` §3.3) : une lecture prend
  `EXTERNAL_TIMEOUT_SECONDS` (10 s) ; les trois appels lourds ont chacun le leur, et ne sont
  jamais rejoués — `GOOGLE_TIMEOUT_COPIE_SECONDS` (copie du template, 20 s),
  `GOOGLE_TIMEOUT_LOT_SECONDS` (lot `batchUpdate` de composition ou de remplacement, 20 s),
  `GOOGLE_TIMEOUT_EXPORT_SECONDS` (export PDF, 40 s). Chacun doit rester **sous 90 s**, le délai
  après lequel la carte abandonne une génération (`hubspot-card/README.md`) : la garde de
  configuration refuse une valeur de 90 ou plus. Les défauts sont à ajuster d'après les durées
  mesurées en recette (`INTEGRATIONS.md` §7, point 22).

---

## Développement

### Backend

```bash
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Une base est nécessaire pour l'exécution (pas pour les tests)
docker compose --profile dev up -d postgres    # depuis la racine du dépôt

alembic upgrade head                  # migrations — rôle eticdocs_owner
python -m seeds.seed                  # seed idempotent (create-only) : paramètres, types de référence
uvicorn app.main:create_app --factory --reload --port 8000
```

- Documentation interactive de l'API : `http://127.0.0.1:8000/docs`
  — **désactivée si `APP_ENV=prod`**, ainsi que `/redoc` et `/openapi.json`.
- Nommage : **français** pour le vocabulaire métier (`etude`, `numero`, `resynchroniser`), anglais
  pour le technique traversant (`get_db`, `require_permission`). Codes d'erreur machine en anglais,
  messages utilisateurs en français.

### Front admin

```bash
cd frontend
npm ci
npm run dev            # Vite, http://localhost:5173
```

Le serveur de dev appelle l'API sur `http://127.0.0.1:8000` ; l'origine `http://localhost:5173` doit
figurer dans `CORS_ORIGINS`.

**Types dérivés de l'OpenAPI** — c'est le mécanisme qui empêche un champ Pydantic renommé de devenir
un `undefined` au runtime :

```bash
npm run gen:api        # régénère src/types/openapi.gen.ts depuis create_app().openapi()
```

Le fichier généré est **commité**. La CI le régénère et exige `git diff --exit-code` : si vous
changez un schéma backend, régénérez et commitez, sinon la CI est rouge.

### Carte HubSpot

```bash
cd hubspot-card
hs project install-deps   # installe les dépendances de chaque composant (src/app/cards/)
hs project dev            # CLI HubSpot — nécessite un compte développeur configuré
```

> Les dépendances de la carte vivent dans `hubspot-card/src/app/cards/package.json`, pas à la
> racine du projet HubSpot : `hs project install-deps` est la commande officielle qui les installe
> toutes. `npm ci` ne fonctionne que depuis `src/app/cards/`.

Trois points d'attention :

- **CHA-02** : la carte n'utilise **que** des composants du SDK `@hubspot/ui-extensions`. Pas de CSS
  maison, pas de composant hors SDK.
- En développement local, HubSpot **ne signe pas** les requêtes proxifiées par défaut. La réponse
  correcte est d'injecter `CLIENT_SECRET` au lancement de `hs project dev`
  (`INTEGRATIONS.md` §1.3), **jamais** d'ajouter un mode « signature optionnelle » côté backend
  (NFR-01).
- Avant d'écrire un composant ou un motif d'interface, regarder d'abord les **exemples officiels
  HubSpot** : [github.com/HubSpot/ui-extensions-examples](https://github.com/HubSpot/ui-extensions-examples).
  La correspondance entre nos exigences et les exemples du dépôt est tenue dans
  `hubspot-card/README.md` (« Références officielles HubSpot »).

---

## Migrations de base de données

```bash
cd backend
alembic upgrade head                                  # appliquer
alembic downgrade -1                                  # revenir d'un cran
alembic revision --autogenerate -m "0003_…"           # créer (à RELIRE et ajuster à la main)
alembic current                                       # révision appliquée
alembic heads                                         # doit renvoyer UNE SEULE tête
```

Règles (`ARCHITECTURE.md` §4, `DATABASE.md` §8) :

- **Une seule tête** de révision ; toute divergence est fusionnée avant merge.
- Les migrations autogénérées sont **relues** : les index d'expression, les index GIN et les
  migrations de données ne sont pas autogénérés.
- **`downgrade` implémenté**, sauf impossibilité documentée dans la migration.
- Une migration qui change le schéma met à jour **`DATABASE.md` dans le même commit**.
- Les migrations tournent avec le rôle **`eticdocs_owner`** ; l'application tourne avec
  **`eticdocs_app`**.
- La migration qui crée `evenements_audit` **retire `UPDATE`, `DELETE` et `TRUNCATE`** au rôle
  applicatif — c'est la garantie, **au niveau de la base**, que le journal d'audit n'est pas
  modifiable (NFR-04), en plus de l'absence d'endpoint de modification. C'est fait dans
  `0001_initial.py`, conditionné au dialecte PostgreSQL (les tests tournent sur SQLite) : le script
  d'initialisation du conteneur ne peut pas le faire, la table n'existe pas encore à ce moment. Si
  le rôle `eticdocs_app` n'existe pas, la migration **ne casse pas** mais **avertit** — dans la
  sortie d'Alembic *et* dans le journal du serveur PostgreSQL. Un `WARNI [alembic…] NFR-04` au
  déploiement veut dire que la protection n'est pas posée : créer le rôle et rejouer.

**Qui joue les migrations : l'entrypoint de l'image `api`** (`backend/docker-entrypoint.py`), et
lui seul. À chaque démarrage du conteneur, il attend la base, prend un **verrou consultatif
PostgreSQL** (`pg_advisory_lock` — plusieurs répliques ne migrent jamais en concurrence), joue
`alembic upgrade head` puis `python -m seeds.seed`, et n'`exec` le serveur qu'en cas de succès :
l'API ne sert jamais sur un schéma en retard, et un échec de migration empêche le démarrage au lieu
de le dégrader. Le seed est *create-only* : **un redéploiement n'écrase jamais ce qu'un
administrateur a modifié**. Il pose les paramètres applicatifs et les seize **types de
référence** (PC, CE, RM…) avec leurs liens d'avenant de départ, et recrée un type de référence
manquant ; les types libres (factures…), templates et balises se règlent dans l'admin
(`DATABASE.md` §7), les balises des templates d'ETIC s'importent à la demande (« Importer les
balises de référence »).

Pour ouvrir un shell de maintenance **sans** migrer, court-circuiter l'entrypoint :

```bash
docker compose run --rm --entrypoint sh api
```

Pour produire le SQL d'un déploiement sans l'appliquer (utile si un exploitant applique les
migrations à la main sur l'instance mutualisée du VPS) :

```bash
cd backend && alembic upgrade head --sql > migration.sql
```

---

## Tests

```bash
# Backend — SQLite en mémoire, AUTH_MODE=mock : aucun PostgreSQL nécessaire. Quatre workers :
# au-delà, rien n'est gagné et la mémoire monte (`scripts/verifier.sh`, calcul de `workers`)
cd backend && pytest -n 4

# Front admin
cd frontend && npm test && npx oxlint && npx tsc -b
```

Aucun test ne sort sur le réseau : les appels externes sont mockés avec `respx`.

Contrôles de la CI, à rejouer localement avant de pousser — une commande, une ligne par étape :

```bash
scripts/verifier.sh                 # tout : backend, contrat, admin, carte, migrations
scripts/verifier.sh backend carte   # seulement ces cibles
scripts/verifier.sh --corriger      # applique d'abord ruff et prettier (worktree seulement)
```

Chaque étape reprend la commande du job correspondant de `ci.yml` (le cycle PostgreSQL des
migrations passe par Docker : `scripts/tester-migration.sh`). Une étape dont les fichiers, les
dépendances installées et la commande n'ont pas changé depuis son dernier succès n'est pas relancée
(`--force` pour l'exiger) ; ce cache est commun à tous les worktrees, et les étapes lourdes (pytest,
vitest, build, migrations) s'attendent sous un verrou commun. Un échec affiche le chemin de son
journal complet : `.git/verifier/` sur le checkout principal, `.git/worktrees/<nom>/verifier/` dans
un worktree. Une dernière ligne `⚠ Vert, mais : …` signale une étape non jouée (Docker absent), un
`openapi.gen.ts` régénéré à commiter, ou le constat d'un **contrôle** — rien n'est installé, la
commande qui y remédie est affichée :

| Contrôle | Quand | Ce qu'il signale |
|---|---|---|
| `node_modules` en retard (admin, carte) | à chaque exécution | paquets installés dans une autre version que celle du `package-lock.json` (lue dans chaque paquet installé, pas dans `node_modules/.package-lock.json`, qui peut mentir) |
| venv en retard (backend) | une fois par jour, réseau | paquets du venv plus anciens que ceux que la CI installerait (`pip install --dry-run`) |
| `npm audit` (admin, carte) | une fois par jour, réseau | vulnérabilité haute ou critique du lockfile, comme le job 3 |
| `pip-audit` (backend) | une fois par jour, réseau | vulnérabilité de l'environnement figé du venv — l'arbre de la CI est résolu à neuf, le contrôle du venv en retard couvre l'écart |

Un contrôle quotidien tourne en arrière-plan pendant les étapes ; il est rejoué quand ce qu'il lit
change (lockfile, venv) ou le lendemain, et un échec réseau est silencieux, retenu une heure. Un avis
de sécurité publié rend la CI rouge sans qu'aucun fichier change : ces contrôles le voient avant le
push. Reste propre à la CI : la construction des images Docker. Le script suit le gabarit du plugin
`methode` (claude-outils) : seul son bloc PROJET est propre à ETIC Docs, le moteur se met à jour par
`/methode:initialiser-methode mise-a-jour`.

Dans un worktree git (travail en parallèle), `scripts/preparer-worktree.sh` relie le venv et les
`node_modules` du checkout principal plutôt que de tout réinstaller. Il compare à chaque exécution
(et `verifier.sh` à chaque démarrage) les dépendances déclarées à celles de main. Un
`package-lock.json` modifié dans le worktree (mise à jour, correctif d'audit) : le lien est retiré
et `npm ci` installe des `node_modules` propres au worktree, réinstallés si le lockfile change
encore, reliés de nouveau à main s'il y revient. Toute autre divergence (le
`[project]` de `backend/pyproject.toml`) fait échouer, car on n'installe jamais rien à travers ces
liens.

Une session Claude Code entrée dans un worktree y range sa conversation : arrêtée avant d'en
ressortir (poste éteint), elle n'apparaît plus dans la liste des sessions d'`etic_docs`.
`scripts/reprendre-sessions.sh` rouvre, dans une fenêtre Windows Terminal, un onglet par worktree
sur sa dernière session non ouverte ailleurs (`--liste` : seulement les afficher). Sans le script :
`claude --resume`, puis Ctrl+W pour voir les sessions de tous les worktrees.

**La CI a sept jobs, tous bloquants** (`.github/workflows/ci.yml`, DEP-02). Leur `name:` est celui
qu'il faut déclarer, à l'identique, comme contrôle obligatoire (action n° 14) :

| Contrôle (nom exact) | Ce qu'il vérifie |
|---|---|
| `1 · Backend (ruff + pytest)` | `ruff check`, `ruff format --check`, `pytest -n auto` |
| `2 · Contrat d'API (openapi.gen.ts + tsc)` | `openapi.gen.ts` régénéré identique au fichier commité ; le front est compilé contre lui par le `tsc -b` du job 4 (le nom du contrôle est resté) |
| `3 · Vulnérabilités (pip-audit + npm audit)` | `pip-audit --strict` sur l'arbre résolu, `npm audit --audit-level=high` (front et carte) |
| `3 bis · Carte HubSpot (eslint + tsc)` | lint, types, format et tests vitest de la carte (le nom du contrôle est resté) |
| `4 · Frontend (oxlint + vitest + build)` | `oxlint`, `vitest`, `npm run build` (`tsc -b` + `vite build`, comme l'image) |
| `5 · Migrations PostgreSQL (upgrade + downgrade)` | sur `postgres:18` provisionné comme ETIC Data : `upgrade head`, contraintes et index de `0001`, refus d'`UPDATE`/`DELETE`/`TRUNCATE` sur `evenements_audit` pour `eticdocs_app`, seed idempotent, `downgrade base`, `upgrade head` |
| `6 · Images Docker (build)` | `docker build` de `backend/Dockerfile` et de `frontend/Dockerfile`, aux contextes de `docker-compose.yml`, puis démarrage du conteneur frontend et appel de `/healthz`. Seul contrôle qui exerce les images : les autres installent Python et Node par `setup-python` / `setup-node`, donc une montée d'image de base leur est invisible |

Renommer un job renomme son contrôle : l'ancien nom, resté obligatoire, bloquerait toute fusion.
Aucune exception n'est configurée ; toute exception future doit être justifiée en commentaire par son
**atteignabilité** — un scan qu'on peut ignorer n'est pas un scan.

---

## Dépendances — ce que l'audit couvre, et ce qu'il ne couvre pas

| Composant | Verrouillage | L'arbre audité est-il l'arbre livré ? |
|---|---|---|
| Front admin | `frontend/package-lock.json` commité ; `npm ci` en CI **et** dans `frontend/Dockerfile` | **Oui** : `npm ci` refuse de résoudre autre chose que le lockfile |
| Carte HubSpot | `hubspot-card/src/app/cards/package-lock.json` commité | **Oui** en CI ; à l'upload (`hs project upload`), c'est la plateforme HubSpot qui installe et construit |
| Backend | **Aucun lockfile** : seulement des bornes dans `backend/pyproject.toml` (plancher publié, plafond à la prochaine majeure) | **Non, pas garanti** |

**Le risque, côté backend.** Le job « Vulnérabilités » fige l'environnement qu'il vient d'installer
(`pip freeze --exclude-editable > requirements-resolues.txt`), l'audite, puis le jette : ce fichier
est **régénéré à chaque exécution** et n'est commité nulle part. L'image, elle, résout **de son
côté** au moment du build (`pip install .` dans `backend/Dockerfile`). Toute version publiée entre
le passage de la CI et le build Dokploy — correctif, régression, voire paquet compromis — part donc
en production sans que `pip-audit` l'ait vue, et deux builds du même commit peuvent embarquer des
versions différentes. Les plafonds de majeure bornent l'écart ; ils ne l'annulent pas.

En attendant mieux :

- relancer la CI sur le commit déployé **juste avant** un déploiement, pour que l'audit porte sur
  une résolution contemporaine du build ;
- en cas de doute sur une version, comparer ce que l'image a réellement installé
  (`docker compose exec api pip freeze`) à l'artefact d'audit de la CI.

L'option qui ferme le risque — non retenue à ce jour, c'est une décision d'exploitation : un lockfile
**commité** (`uv pip compile` ou `pip-compile --generate-hashes`, depuis `pyproject.toml`), consommé
à la fois par `pip-audit --requirement` et par le `Dockerfile` (`pip install --require-hashes -r …`
puis `pip install --no-deps .`), et rafraîchi par une PR outillée (Dependabot, Renovate). L'arbre
audité devient alors, octet pour octet, l'arbre livré.

---

## Déploiement sur le VPS (DEP-01)

### Ce que la stack fait et ne fait pas

ETIC Docs se déploie comme **projet Dokploy**, à l'image d'ETIC Members
(`docs/etic-members/ARCHITECTURE_REFERENCE.md` §10) : Dokploy construit et lance
`docker-compose.yml`, et son **Traefik** termine le TLS devant l'application.

La stack déclare quatre services : `api` et `frontend`, qui démarrent toujours, plus `postgres` et
`backup`, qui portent le **profil Compose `dev`** et ne démarrent donc qu'en développement et en
recette (section suivante).

Elle **n'embarque ni reverse proxy ni base de données** : TLS, certificats et routage viennent du
Traefik de Dokploy, devant lequel l'admin est servie en HTTPS sur `https://docs.etic-insa.com` ; la
base vit sur **ETIC Data**, un autre projet Dokploy.

Conséquences concrètes :

- **`api` et `frontend` sont rattachés à `dokploy-network`**, déclaré `external` dans
  `docker-compose.yml`. Ce n'est pas un détail d'infrastructure : c'est le **seul** réseau depuis
  lequel `etic-data-cb7s2d` se résout, et celui par lequel Traefik atteint les conteneurs. Un
  service qui n'y est pas ne voit pas la base et n'est pas routé.
- Les ports restent publiés sur **127.0.0.1 uniquement** (`API_HTTP_PORT`, `FRONTEND_HTTP_PORT`).
  Ils ne servent plus au routage — Traefik passe par le réseau — mais au **diagnostic** depuis le
  VPS (`curl 127.0.0.1:8001/health`) et au développement local. Rien n'est exposé sur l'internet
  public par la stack.
- **PostgreSQL n'est publié sur aucun port** : en production il n'appartient même pas à cette stack,
  et le conteneur du profil `dev` vit sur un réseau Docker `internal`.
- Le VPS est **mutualisé avec ETIC Members** (risque 14.5) : chaque service déclare des **limites de
  CPU et de mémoire** pour qu'un incident de ressources ne traverse pas d'une application à l'autre.
  Vérifiez aussi qu'aucun port choisi n'entre en collision (`ss -ltnp`).

### Les deux modes de base de données

`CAHIER_DES_CHARGES.md` §10.1 place la base `eticdocs` sur l'instance PostgreSQL mutualisée du VPS —
**ETIC Data**, documentée dans `docs/etic-data/README.md`. Mutualiser l'instance, c'est mutualiser
les **sauvegardes**, et ne pas maintenir un dispositif parallèle est une exigence, pas un raccourci.
`ARCHITECTURE.md` §12 le formalise : le service `postgres` de la stack est **réservé au
développement local**.

| Contexte | Commande | Base | `postgres` / `backup` |
|---|---|---|---|
| Production (Dokploy) | `docker compose up -d --build` | ETIC Data — `etic-data-cb7s2d:5432/eticdocs` | **ne démarrent pas** (profil `dev` non activé) |
| Développement, recette | `docker compose --profile dev up -d --build` | conteneur `postgres` de la stack | démarrent |

**Un seul réglage change** : `DATABASE_URL` et `DATABASE_URL_OWNER` (`.env`, section 2), où seul
l'hôte diffère — `etic-data-cb7s2d` ou `postgres`. Aucun `docker-compose.override.yml`.

Ce qui est **déjà fait** côté ETIC Data (provisionnement du 2026-08-30, `docs/etic-data/README.md`) :

- la base `eticdocs`, propriété d'`eticdocs_owner`, `CONNECT` retiré à `PUBLIC` ;
- les rôles `eticdocs_owner` (DDL, migrations) et `eticdocs_app` (DML, runtime), avec
  `ALTER DEFAULT PRIVILEGES` owner→app : les tables créées par une migration sont automatiquement
  utilisables par le runtime, sans `GRANT` manuel ;
- l'inclusion de `eticdocs` dans le périmètre de sauvegarde (`BACKUP_DATABASES` du service backup
  d'ETIC Members) ;
- la version du moteur : **PostgreSQL 18**, d'où `POSTGRES_IMAGE=postgres:18-alpine` pour que le
  conteneur de développement et le `pg_dump` du service `backup` soient sur la même majeure.

Il ne reste donc, au déploiement, qu'à récupérer les **mots de passe** des deux rôles et à les
placer dans `DATABASE_URL` / `DATABASE_URL_OWNER`.

Le script `configs.init_roles` de `docker-compose.yml` ne concerne **que** le conteneur du profil
`dev` : il rejoue localement ce qu'ETIC Data pose déjà en production (création du rôle applicatif,
`GRANT CONNECT` / `USAGE`, retrait de `CREATE` sur `public`, droits par défaut owner→app). La
restriction `INSERT`/`SELECT` sur `evenements_audit` (NFR-04), elle, est posée dans les deux modes
par la migration `0001_initial` — pas par ce script, qui tourne avant que la table n'existe.

### Routage attendu du Traefik de Dokploy

Une seule origine publique, `docs.etic-insa.com`, routée par chemin — les domaines se déclarent
dans l'interface Dokploy du projet, qui génère les étiquettes Traefik correspondantes :

| Chemin | Destination |
|---|---|
| `/api/…` et `/health` | service `api`, port **8000** (conteneur, via `dokploy-network`) |
| tout le reste | service `frontend`, port **8080** (conteneur, via `dokploy-network`) |

Le conteneur `frontend` écoute sur **8080**, pas sur 80 (`frontend/nginx.conf`, `EXPOSE 8080`) :
nginx y tourne en utilisateur non privilégié. C'est ce port qu'attend le domaine Dokploy.

**Les deux règles sont indispensables** — contrairement à ETIC Members, où chaque service a son
propre hôte (`auth.` pour l'API, `admin.` pour la SPA) et où deux domaines de chemin `/` suffisent,
ETIC Docs n'expose **qu'une origine** et se route donc **par chemin**. Sans la règle `/api`, Traefik
envoie `/api/v1/auth/me` à la SPA, nginx répond `index.html` en `200 text/html`, et le front croit
tenir une session : écran « Accès non autorisé » sans qu'aucune connexion n'ait jamais eu lieu, et
bouton « Se déconnecter » sans effet. Le contrôle se fait en une commande :

```bash
# Attendu : 401 application/json (pas de session) — surtout PAS 200 text/html.
curl -sS -o /dev/null -w '%{http_code} %{content_type}\n' https://docs.etic-insa.com/api/v1/auth/me
```

Le proxy doit **écraser** (et non recopier depuis le client) les en-têtes `X-Forwarded-Proto`,
`X-Forwarded-Host` et `X-Forwarded-For`. Ce n'est pas cosmétique : la vérification de la signature
HubSpot v3 reconstruit l'URI **publique** signée par HubSpot à partir de ces en-têtes
(`INTEGRATIONS.md` §1.3). Un en-tête contrôlable par le client rendrait la signature contournable.

> **À vérifier au premier déploiement** : que le routage par chemin est bien exprimable dans les
> domaines Dokploy du projet (une règle par chemin), **que le préfixe `/api` n'est PAS retiré**
> (l'API attend `/api/v1/…` en entier ; un `stripPath` actif donnerait des 404 JSON), et que
> Traefik réécrit — et non relaie — les en-têtes `X-Forwarded-*`. Le constat se fait sur une
> requête réelle, pas sur une supposition.

### Déployer et mettre à jour

Le déploiement nominal se fait **depuis Dokploy** (projet ETIC Docs → *Deploy*) : Dokploy récupère
la branche configurée, reconstruit les images et relance la stack. L'entrypoint du conteneur `api`
joue les migrations et le seed avant de servir la moindre requête.

En SSH, la même chose à la main — utile pour diagnostiquer :

```bash
cd /chemin/vers/etic-docs
git pull
docker compose up -d --build          # reconstruit, applique les migrations, redémarre
docker compose ps
docker compose logs -f api            # vérifier les migrations et le seed
curl -s http://127.0.0.1:8001/health  # port de diagnostic, boucle locale
```

> Un déploiement ne touche jamais à ETIC Data : l'instance est un **autre projet Dokploy**, avec son
> cycle de vie propre. Seules les migrations Alembic modifient la base, avec le rôle
> `eticdocs_owner`.

#### Importer les balises de référence

Le seed ne crée aucune balise (cahier §15.15). Celles qu'emploient les templates d'ETIC sont
listées, avec les types de référence qui les emploient, dans `backend/seeds/balises_reference.json`
(dans l'image), et s'importent **à la demande** — après le push qui a apporté la liste ou une
nouvelle version, une fois le déploiement terminé. L'import **complète** : il crée les balises
absentes et rattache celles qui manquent à leurs types, sans jamais modifier, détacher ni supprimer
une balise. Une balise retirée d'un type de la liste dans l'admin y est donc remise au prochain
import.

**Où** : Dokploy → projet ETIC Docs → conteneur `api` → terminal (le répertoire courant est
`/srv/eticdocs`). En SSH, la même commande précédée de `docker compose exec api`.

```bash
python scripts/importer_balises.py --simulation   # d'abord : ce que l'import ferait, rien d'écrit
python scripts/importer_balises.py                # puis l'import
```

La simulation joue tout, vérification des propriétés sur le portail HubSpot comprise (en lecture),
puis annule : son rapport est celui de l'import. **Attendu**, sur une base sans balise : toutes les
balises de la liste créées et leurs rattachements ajoutés, type par type, puis
`Bilan : … 0 écart(s), 0 refus.` Le rapport liste aussi :

- les **écarts** — une balise déjà en base dont la source ou le format diffère de la liste : elle
  est laissée telle quelle (et rattachée quand même) ; à trancher dans Admin → Balises ;
- les **libellés différents** — description changée dans l'admin : laissée telle quelle ;
- les **refus** — par exemple une propriété HubSpot absente du portail : la balise n'est pas créée,
  le reste de l'import passe ;
- les **types absents** de la base — leurs balises sont créées pour les autres types.

Une balise que l'admin avait retirée d'un type de la liste y est rattachée de nouveau : le rapport
la liste à part (« rattachées de nouveau après un retrait par l'admin ») ; à retirer encore dans
Admin → Types de documents si le retrait était voulu. Un second import ne crée ni ne rattache rien
(`rien à écrire`). L'import se journalise comme l'admin, par l'acteur système : une
`balise.creation` par balise créée, une `type.modification` par type complété
(`details.origine = "import"`). Les avertissements (HubSpot qui n'a pas répondu, avec sa cause)
sortent en JSON sur la sortie d'erreur, à côté du rapport. Code de sortie non nul : une erreur a
empêché l'import, et rien n'a été écrit.

#### Remise à zéro des types de référence (`0026`, une fois)

Le déploiement qui apporte les types de référence (cahier §15.19) **vide la base de
production**, sauf les paramètres : la migration `0026` efface documents, types, balises, études,
JSON, analyses, incohérences, journal d'audit, liaisons de comptes, sessions et jetons ; les
fichiers du Drive ne sont pas touchés. Le seed sème ensuite les seize types de référence.
`0026` est irréversible (son `downgrade` ne restaure rien).

**Avant le push**, prendre une sauvegarde fraîche de la base `eticdocs` : en production, lancer
une exécution du service de sauvegarde d'ETIC Members (`docs/etic-data/README.md` §
« Sauvegardes ») et en vérifier l'artefact (`pg_restore --list`, section A ci-dessous). C'est le
seul moyen de retrouver l'état d'avant. Après ce déploiement :

1. se reconnecter à l'admin (sessions effacées) ;
2. importer les balises de référence (ci-dessus) ; dans **Types de documents**, associer les
   templates aux types de référence, et recréer les types libres utiles (factures FA, FI, FS) et
   leurs balises ;
3. refaire la liaison de la carte HubSpot pour chaque membre (liaisons effacées) ;
4. rouvrir la carte sur chaque transaction en cours : l'étude s'y recrée.

#### Mise en place de `ENCRYPTION_KEY` (clé de chiffrement au repos)

Les jetons de session et la clé API du fournisseur d'IA sont chiffrés en base avec
`ENCRYPTION_KEY`, et non plus avec une clé dérivée de `SESSION_SECRET`, qui ne sert plus qu'à
signer le cookie. L'API **refuse de démarrer** hors dev sans cette variable, ou si elle est égale
à `SESSION_SECRET`. Il n'y a **aucune lecture de l'ancienne clé** : au premier déploiement qui
l'introduit (et à chaque changement de la clé), dans cet ordre :

1. générer la clé, `openssl rand -hex 32`, et la ranger dans le gestionnaire de secrets ;
2. l'ajouter dans Dokploy → variables d'environnement de `api` (`ENCRYPTION_KEY=…`), **avant** de
   déployer — sinon le conteneur `api` boucle sur le refus de démarrage, qui nomme la variable ;
3. déployer ;
4. se reconnecter à l'admin : les sessions ouvertes sont devenues illisibles et ont été fermées ;
5. ressaisir la clé API Claude dans **Paramètres**, où elle apparaît « Clé à ressaisir » :
   l'ancienne est illisible, et l'analyse du phasage refuse de partir (« clé illisible… à
   enregistrer de nouveau ») tant qu'elle ne l'est pas.

---

## Sauvegarde et restauration (DEP-03)

### Dispositif

En production, `eticdocs` est sauvegardée **par le service backup d'ETIC Members**, qui couvre
toute l'instance ETIC Data avec le rôle en lecture seule `etic_backup` : à chaque exécution, un
`pg_dump -Fc` **par base** plus un `pg_dumpall --globals-only`, chaque artefact vérifié par
`pg_restore --list`, chiffré et déposé dans le bucket S3 `etic-data-backups`
(`docs/etic-data/README.md`). La base `eticdocs` est **déjà** dans son périmètre : le service
découvre les bases dans le catalogue de l'instance (`BACKUP_DATABASES=auto`), il n'y a rien à y
déclarer. Il n'y a **pas de dispositif parallèle à maintenir**
(`CAHIER_DES_CHARGES.md` §10.1) : le service `backup` de cette stack **ne démarre pas** en
production (profil `dev`).

Le service `backup` sert donc au mode **stack autonome** (développement, recette) : il sauvegarde la
base du conteneur `postgres` et fournit un fichier exploitable. Les procédures ci-dessous
s'exécutent dans ce mode ; `docker compose run … backup` active le profil `dev` de lui-même.

Pour la **production**, on ne passe pas par ce conteneur : les dumps sont ceux d'ETIC Members, et la
restauration est une opération d'administration sur ETIC Data, avec le superutilisateur
`etic_admin`. Les artefacts vivent **chiffrés dans le bucket** : on les récupère depuis le conteneur
`backup` d'ETIC Members (`python -m app.maintenance.restore --list`, puis `--pull <artefact>` pour
un fichier déchiffré et vérifié), selon `docs/etic-data/README.md` — « Sauvegardes », qui fait foi.
Un artefact récupéré se restaure ainsi :

```bash
pg_restore -h etic-data-cb7s2d -U etic_admin -d eticdocs --clean --if-exists \
  --no-owner --no-privileges --role=eticdocs_owner --single-transaction <artefact>.dump
```

Après une telle restauration, reposer la restriction du journal d'audit (étape 5 de la section B
ci-dessous) : `--clean` a recréé les tables, donc effacé le `REVOKE` de NFR-04.

Ce que fait le service `backup`, toutes les `BACKUP_INTERVAL_SECONDS` :

1. `pg_dump --format=custom` vers un fichier **temporaire** (`.part`) ;
2. **vérification** du fichier par `pg_restore --list` ;
3. **renommage atomique** en `eticdocs-<horodatage>.dump` dans `BACKUP_DIR` ;
4. **élagage local** des dumps de plus de `BACKUP_KEEP_DAYS` jours — **uniquement après une
   vérification réussie**.

L'ordre de ces étapes est la leçon reprise d'ETIC Members : **la fraîcheur n'est pas la validité**.
Un dump tronqué qui respecte la rétention détruirait un dump valide. Ici, un dump non vérifiable est
supprimé et n'entraîne aucun élagage.

> Le répertoire `BACKUP_DIR` contient des données personnelles (NFR-05) : droits **0700**. Les
> fichiers y sont écrits par le conteneur, donc appartenant à `root` sur l'hôte. Il n'existe qu'en
> mode `dev` — en production, les dumps vivent là où le service backup d'ETIC Members les dépose.

### Procédure de restauration — à tester AVANT la mise en production

DEP-03 exige que la restauration soit **documentée et testée**, avec un **compte rendu**. Une
sauvegarde jamais restaurée n'est pas une sauvegarde, c'est une intention.

#### A. Test de restauration (non destructif) — c'est ce test qui satisfait DEP-03

Il restaure dans une base **jetable**, sans toucher à `eticdocs`. Pour valoir preuve, il porte sur
un **dump réel du dispositif de production** — un artefact `eticdocs` produit par le service backup
d'ETIC Members, copié dans `BACKUP_DIR` — et non sur un dump fabriqué pour l'occasion : c'est la
chaîne de sauvegarde qu'on teste, pas la commande `pg_restore`.

Toutes les commandes passent par le conteneur `backup` : c'est le seul qui monte `BACKUP_DIR` sur
`/dumps` **et** dispose des outils `pg_*` avec les variables `PG*` déjà positionnées. Son entrypoint
étant `sh -c`, on le remplace explicitement par `--entrypoint sh`.

```bash
cd /chemin/vers/etic-docs
DUMP=eticdocs-<horodatage>.dump

# 1. Vérifier que le dump est lisible et voir son contenu
docker compose run --rm --entrypoint sh backup -c \
    "pg_restore --list /dumps/$DUMP | head -30"

# 2. Créer une base jetable et y restaurer
docker compose run --rm --entrypoint sh backup -c \
    "createdb eticdocs_restore_test \
     && pg_restore --dbname=eticdocs_restore_test --no-owner --exit-on-error /dumps/$DUMP"

# 3. Contrôles : révision Alembic, tables présentes, volumétrie
docker compose run --rm --entrypoint sh backup -c \
    "psql -d eticdocs_restore_test \
       -c 'SELECT version_num FROM alembic_version;' \
       -c '\dt' \
       -c 'SELECT (SELECT count(*) FROM etudes) AS etudes,
                  (SELECT count(*) FROM documents) AS documents,
                  (SELECT count(*) FROM types_document) AS types,
                  (SELECT count(*) FROM evenements_audit) AS audit;'"

# 4. Nettoyer
docker compose run --rm --entrypoint sh backup -c "dropdb eticdocs_restore_test"
```

#### B. Restauration réelle (destructive) — en cas d'incident

```bash
cd /chemin/vers/etic-docs

# 1. Arrêter les écritures : plus aucune requête ne doit atteindre la base
docker compose stop api frontend

# 2. FILET DE SÉCURITÉ — dumper l'état courant, même s'il paraît corrompu.
#    Un état corrompu contient parfois ce qui manque à la sauvegarde.
docker compose run --rm --entrypoint sh backup -c \
    'pg_dump --format=custom --file=/dumps/avant-restauration-$(date -u +%Y%m%dT%H%M%SZ).dump'

# 3. Rejouer d'abord le test non destructif (section A) sur le dump choisi.
#    Ne jamais écraser une base de production avec un dump non vérifié.

# 4. Restaurer
docker compose run --rm --entrypoint sh backup -c \
    "pg_restore --dbname=eticdocs --clean --if-exists --no-owner --exit-on-error \
                /dumps/eticdocs-<horodatage>.dump"

# 5. Rétablir les droits du rôle applicatif sur le journal d'audit (NFR-04).
#    --clean a recréé les tables : la restriction doit être reposée.
docker compose run --rm --entrypoint sh backup -c \
    "psql -d eticdocs -c 'REVOKE UPDATE, DELETE, TRUNCATE ON evenements_audit FROM eticdocs_app;'"

# 6. Redémarrer — l'entrypoint rejoue `alembic upgrade head` (sans effet si le
#    dump est déjà à la tête) puis le seed idempotent
docker compose up -d api frontend

# 7. Vérifier
docker compose logs -f api
curl -s http://127.0.0.1:8001/health
```

**Après toute restauration, vérifier trois cohérences que la base seule ne garantit pas :**

1. **Base ↔ Drive** — les `documents` restaurés pointent vers des fichiers Drive qui, eux, n'ont pas
   été restaurés. Un document créé après la sauvegarde a laissé un fichier orphelin sur le Drive :
   c'est sans gravité, mais il faut le savoir avant de conclure à une anomalie.
2. **Révision Alembic** — `alembic current` doit correspondre à la tête du code déployé. Un dump
   plus ancien que le code fera tourner des migrations au redémarrage : c'est normal, mais cela doit
   être constaté, pas subi.
3. **Journal d'audit** — la restauration elle-même n'est pas une action de l'API et n'y figure pas.
   Elle se consigne dans le compte rendu ci-dessous.

#### C. Compte rendu du test de restauration (livrable DEP-03)

> **État : non exécuté à ce jour.** Le dispositif et la procédure sont en place ; le livrable exigé
> par DEP-03 est le compte rendu d'une restauration **réelle**, qui demande un dump de production et
> une instance de recette. C'est une action humaine, pas une tâche de code : tant que ce tableau
> n'est pas rempli, DEP-03 n'est pas satisfaite, et ce fichier le dit plutôt que d'afficher un
> gabarit vide qu'on pourrait prendre pour un résultat.

À produire au moins une fois **avant la mise en production**, puis après tout changement de version
majeure de PostgreSQL :

| Élément | À consigner |
|---|---|
| Date et opérateur | |
| Dump utilisé | nom du fichier, taille, horodatage |
| Durée de la restauration | |
| Résultat de `pg_restore --list` | lisible / illisible |
| Contrôles de volumétrie | nombre d'études, documents, types, entrées d'audit |
| Révision Alembic restaurée | et correspondance avec la tête du code |
| Anomalies constatées | et suites données |

---

## Actions de configuration à réaliser hors dépôt

Ces actions ne sont **pas** dans le code : elles se font dans des consoles tierces et conditionnent
le fonctionnement de l'application. À réaliser **en début de projet**.

| # | Action | Où | Ce qu'on en retire |
|---|---|---|---|
| 1 | Déclarer l'application satellite `eticdocs` | Admin ETIC Members → Applications (`eticmembers.access.manage`) | `ETIC_APP_CODE`, `ETIC_APP_SECRET` **(affiché une seule fois)** |
| 2 | Activer le SSO et déclarer la `redirect_uri` **`https://docs.etic-insa.com/api/v1/auth/callback`** — c'est exactement `{ADMIN_BASE_URL}/api/v1/auth/callback`, la valeur construite par `app/api/v1/auth.py` | Idem — comparaison **octet pour octet**, HTTPS obligatoire, ni slash final, ni query, ni fragment | Flux SSO fonctionnel |
| 3 | Créer les permissions `eticdocs.read`, `eticdocs.write` et `eticdocs.manage` et les attribuer — cumulatives, un seul niveau par groupe suffit : `read` aux membres qui consultent, `write` aux chargés et responsables commerciaux, `manage` au DSI seul (seul droit qui ouvre l'admin) | Admin ETIC Members | AUTH-02, AUTH-08 |
| 4 | Rattacher les scopes `eticmembers.directory.read`, `eticmembers.directory.contact` (**requis** depuis le 2026-10-19 par les contacts ETIC de la génération, e-mail et téléphone, `INTEGRATIONS.md` §2.4 — sans lui, une génération qui les emploie est refusée), `eticmembers.authz.read` (**requis** : sans lui, toute requête de carte échoue, `INTEGRATIONS.md` §2.3) et `eticmembers.directory.link` (**requis** pour inscrire `hubspot_id` au liage, `INTEGRATIONS.md` §2.4 — sans lui, `403` journalisé à chaque liage) | Admin ETIC Members (exige `eticmembers.access.manage` **et** `eticmembers.critical.manage`) | AUTH-07, AUTH-04, AUTH-06, GEN-19 |
| 5 | Créer le projet développeur et l'**app privée** HubSpot, avec les **scopes de lecture seule** listés dans `INTEGRATIONS.md` §1.2 | Compte développeur HubSpot | `HUBSPOT_PRIVATE_APP_TOKEN`, `HUBSPOT_APP_SECRET` |
| 6 | ~~**Établir** où se trouve l'identité de l'utilisateur dans une requête `hubspot.fetch()` et si elle est couverte par la signature~~ — **établi** (2026-09-06) : query string signée (`userId`, `portalId`, `userEmail`) | Test réel sur le portail (`INTEGRATIONS.md` §1.4) | Déblocage d'AUTH-04/05/06 |
| 7 | Vérifier la **convention de nommage** des transactions existantes (4 premiers caractères = numéro d'étude) | HubSpot (risque 14.7) | Fiabilité de MET-13/14 |
| 8 | Créer le projet Google Cloud, activer **l'API Drive seule**, créer le **compte de service** et sa clé JSON | Google Cloud Console | `GOOGLE_SERVICE_ACCOUNT_JSON` |
| 9 | Créer le Drive partagé **« ETIC Docs »**, y ajouter le compte de service au rôle **minimal**, créer `Etudes/` et `Templates/` | Google Drive | `GOOGLE_SHARED_DRIVE_ID`, arborescence INT-03 |
| 10 | ~~Créer la base `eticdocs` et les rôles `eticdocs_owner` / `eticdocs_app`~~ — **fait le 2026-08-30 sur ETIC Data** (`docs/etic-data/README.md`, PostgreSQL 18). Reste à **récupérer les deux mots de passe** dans le gestionnaire de secrets | ETIC Data / gestionnaire de secrets | `DATABASE_URL`, `DATABASE_URL_OWNER` |
| 11 | Créer le **projet Dokploy** ETIC Docs, pointer `docs.etic-insa.com` (DNS) et déclarer les domaines : TLS, routage par chemin, en-têtes `X-Forwarded-*` **écrasés** par Traefik | Dokploy / DNS | DEP-01 |
| 12 | ~~Intégrer la base `eticdocs` au dispositif de sauvegarde~~ — **fait** : `eticdocs` est dans le périmètre du service backup d'ETIC Members, qui découvre toutes les bases de l'instance ETIC Data (`BACKUP_DATABASES=auto`) ; il suffit que `etic_backup` ait `CONNECT` sur la base | ETIC Members / ETIC Data | DEP-03 |
| 13 | **Exécuter le test de restauration** et produire son compte rendu | VPS (section ci-dessus) | DEP-03 |
| 14 | Déclarer les **sept jobs de la CI** comme *required status checks* sur `main`, sous leur nom exact (tableau de la section « Tests ») : `1 · Backend (ruff + pytest)`, `2 · Contrat d'API (openapi.gen.ts + tsc)`, `3 · Vulnérabilités (pip-audit + npm audit)`, `3 bis · Carte HubSpot (eslint + tsc)`, `4 · Frontend (oxlint + vitest + build)`, `5 · Migrations PostgreSQL (upgrade + downgrade)`, `6 · Images Docker (build)` | GitHub → Settings → Branches | DEP-02 réellement bloquant |
| 15 | Mettre à jour **`ETIC_MEMBERS_AUTHORIZE_URL`** dans l'environnement déployé : `https://auth.etic-insa.com/api/v1/auth/sso/authorize`, **avant** le déploiement d'ETIC Members 2.0 (contrat `AUTHENTICATION.md` 2.0.0 : l'ancienne page `https://admin.etic-insa.com/authorize` est supprimée, la connexion est cassée sans cette mise à jour) | Dokploy → variables d'environnement de `api` | SSO fonctionnel avec ETIC Members 2.0 |
| 16 | Après toute **rotation du secret** de `eticdocs` dans ETIC Members : reporter le nouveau `ETIC_APP_SECRET` et redéployer **sous 24 h** (l'ancien secret cesse d'être accepté ensuite) — **immédiatement** si l'administrateur a cliqué « Invalider l'ancien secret » | Dokploy → variables d'environnement de `api` | Aucune coupure à la rotation |
| 17 | Ajouter **`ENCRYPTION_KEY`** (`openssl rand -hex 32`, distincte de `SESSION_SECRET`) **avant** le déploiement qui l'introduit, puis ressaisir la clé API Claude dans Paramètres — ordre détaillé dans « Déployer et mettre à jour » | Dokploy → variables d'environnement de `api` ; admin → Paramètres | Démarrage de l'API, analyse du phasage |
| 18 | **Importer les balises de référence** après le déploiement qui apporte `backend/seeds/balises_reference.json` (et après chaque nouvelle version de la liste) : `python scripts/importer_balises.py --simulation`, puis sans l'option — détail dans « Déployer et mettre à jour » | Dokploy → conteneur `api` → terminal | Balises des templates d'ETIC déclarées et rattachées à leurs types |

---

## Conventions de contribution

- **Séparation par couches non négociable** (`ARCHITECTURE.md` §2.1) : routeurs minces, logique dans
  `services/`, HTTP externe uniquement dans `integrations/`, persistance sans logique dans
  `models/`.
- **Séquence obligatoire de toute mutation sensible** : contrôle de permission → travail en
  transaction → `audit.enregistrer`.
- **Documents synchronisés dans le même commit** : un symbole d'`ARCHITECTURE.md` renommé, une
  migration qui change le schéma (`DATABASE.md`), un contrat externe qui bouge (`INTEGRATIONS.md`).
- **Les commentaires expliquent le *pourquoi***, surtout devant un contournement ou un compromis
  assumé. Le *quoi* se lit dans le code.
- **Aucune information manquante n'est supposée** (`CAHIER_DES_CHARGES.md` §1.1). En cas de doute :
  un `TODO(Lot 2 — <exigence>, §<section>)` (le Lot 3, non spécifié, peut ne citer que
  `§<section>`), un `501`, ou une mention « à confirmer » dans le document concerné —
  jamais une valeur inventée.
