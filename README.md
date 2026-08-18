# ETIC Docs

Application de gestion documentaire des études d'**ETIC**, la Junior-Entreprise de l'INSA.
Elle se présente sous deux formes : une **carte dans HubSpot**, sur la fiche Transaction, et une
**interface d'administration web** sur `docs.etic-insa.com`. Les identités et les droits viennent
d'**ETIC Members** ; les fichiers vivent sur un **Drive partagé Google** ; PostgreSQL porte les
métadonnées et le **JSON d'étude**.

---

## ⚠ État du dépôt — c'est un socle (Lot 1), pas une application finie

`ARCHITECTURE.md` §1 fait foi. En résumé :

| Ce qui est **réel et testé** | Ce qui est **stubbé** |
|---|---|
| Configuration, base, migrations, seed, journalisation structurée | Création d'une étude et rattachement à sa transaction (`§15.6` non tranché) |
| Authentification complète : SSO ETIC Members, gardes de permission, signature HubSpot, liaison de compte (AUTH-01 à AUTH-06) | Resynchronisation HubSpot du JSON d'étude (MET-09, `§15.5` non tranché) |
| Clients d'intégration avec timeouts et retries : HubSpot, Drive, annuaire, abstraction signature | Import de document (ADM-02, `§15.3` non tranché) |
| Numéro d'étude (MET-13/14), rôles HubSpot (MET-03), statuts de document (DATA-03), audit (NFR-04) | CRUD du référentiel des types de documents (ADM-03) |
| Schéma du JSON d'étude : validation, recalcul, versionnement (MET-06/07/11) | Contexte d'étude agrégé (GEN-01) — structure et types réels, agrégation à écrire |
| Paramètres (ADM-04), export JSON (MET-12) | Écrans métier du front et de la carte : coquille naviguable, états vides explicites |

**Un stub ne ment pas sur son état** : il répond `501` (`not_implemented`), jamais `200` avec une
donnée inventée. Tout point non livré porte un marqueur grep-able citant son exigence :

```bash
grep -rn "TODO(Lot 1" backend/ frontend/ hubspot-card/
grep -rn "TODO(Lot 2" backend/ frontend/ hubspot-card/
```

**Dix questions restent à trancher** (`CAHIER_DES_CHARGES.md` §15) : statut des documents importés
(§15.3), comportement de la carte sans compte ETIC Members (§15.4), répartition champ par champ du
JSON entre synchronisé et saisi (§15.5), procédure de création d'une étude (§15.6),
resynchronisation périodique (§15.7), valeurs par défaut des taux (§15.8), rétention et archivage
(§15.9), objectifs de performance (§15.10), contenu des sections trésorerie et intervenants
(§15.2). Tant qu'une question n'est pas tranchée, **le code ne la suppose pas** : il s'arrête et le
dit.

À cela s'ajoutent les **points à confirmer auprès des services externes**, recensés dans
`INTEGRATIONS.md` §6 — dont le plus urgent : **où se trouve l'identité de l'utilisateur HubSpot dans
une requête `hubspot.fetch()`**, et si cette source est couverte par la signature.

---

## Carte du dépôt — où lire quoi

Cinq documents, cinq responsabilités. En cas de désaccord entre deux d'entre eux, c'est la source de
vérité de la colonne de droite qui tranche.

| Document | Ce qu'on y trouve | Autorité |
|---|---|---|
| **`CAHIER_DES_CHARGES.md`** | Le **quoi** et le **pourquoi** : besoins, règles métier, exigences numérotées (`AUTH-…`, `MET-…`, `INT-…`, `NFR-…`) et leurs critères d'acceptation, risques, questions ouvertes `§15`. Numérotation `§X.Y` **stable**. | Fonctionnel |
| **`ARCHITECTURE.md`** | Le **comment** : couches, conventions, noms de modules, signatures des seams partagés, routes, CI, déploiement. **Contrat contraignant** — renommer un symbole listé impose de mettre ce document à jour dans le même commit. | Technique |
| **`DATABASE.md`** | Le schéma **effectif** de la base `eticdocs` : tables, colonnes, contraintes, index, ERD, rôles PostgreSQL, revue RGPD. Tenu à jour **dans le même commit** que la migration Alembic correspondante. | Données |
| **`INTEGRATIONS.md`** | Les contrats **externes** : HubSpot (scopes, signature), ETIC Members (SSO, annuaire), Google Drive, abstraction de signature, non-intégration Pennylane. Et la liste des **points à confirmer**. | Intégrations |
| **`README.md`** *(ce fichier)* | Installation, développement, tests, déploiement, **restauration de sauvegarde**, actions de configuration hors dépôt. | Exploitation |
| `Docs/ETIC Members/` | Documentation **de référence** d'ETIC Members (SSO, annuaire, architecture). **Non modifiée**, jamais dupliquée : on y renvoie. | ETIC Members |
| `.env.example` | **Toutes** les variables d'environnement, commentées une par une. | Configuration |

Arborescence du code (détail dans `ARCHITECTURE.md` §2) :

```
etic-docs/
├── backend/        FastAPI · SQLAlchemy 2 · Alembic — app/{core,models,schemas,auth,integrations,services,api}
├── frontend/       Admin React 19 + TypeScript + Vite + Tailwind + TanStack Query
├── hubspot-card/   Projet développeur HubSpot — UI Extension React (fiche Transaction)
├── docker-compose.yml   api · frontend (toujours) · postgres · backup (profil `dev`)
└── .github/workflows/   CI — quatre jobs bloquants
```

---

## Prérequis

| Outil | Version | Pour quoi |
|---|---|---|
| Docker + Docker Compose v2 | Compose ≥ 2.24 (`env_file` en forme longue, `configs.content`) | Stack complète |
| Python | **3.12+** | Backend |
| Node.js | **24 LTS** (« Krypton », version utilisée par la CI) | Front admin et carte HubSpot |
| PostgreSQL client (`psql`, `pg_restore`) | même **majeure** que le serveur | Restauration de sauvegarde |

---

## Démarrage rapide

```bash
git clone <url-du-depot> etic-docs && cd etic-docs

# 1. Configuration : toutes les variables sont documentées dans .env.example
cp .env.example .env
$EDITOR .env          # remplacer TOUTES les valeurs CHANGEME_…

# 2. Démarrage de la stack, base incluse (migrations et seed joués par le conteneur api)
docker compose --profile dev up -d --build

# 3. Vérification
curl -s http://127.0.0.1:8001/health
docker compose --profile dev ps
```

L'admin est alors servie sur `http://127.0.0.1:8081` et l'API sur `http://127.0.0.1:8001`.
**Les ports ne sont publiés que sur la boucle locale** : en production, c'est le reverse proxy du
VPS qui les expose (voir « Déploiement »).

> **`--profile dev` n'est pas un détail.** Le service `postgres` — et le service `backup` qui en
> dépend — porte le profil Compose `dev` : il ne démarre **que** si ce profil est activé. En
> production, la base `eticdocs` vit sur l'**instance PostgreSQL existante du VPS**
> (`CAHIER_DES_CHARGES.md` §10.1) et la commande est simplement `docker compose up -d --build`.
> Voir « Déploiement → Les deux modes de base de données ».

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
  l'instance PostgreSQL existante du VPS (production). Aucun fichier d'override.
- **`ADMIN_BASE_URL` est un contrat avec ETIC Members** : le backend en dérive la `redirect_uri`
  du SSO, `{ADMIN_BASE_URL}/api/v1/auth/callback` — soit
  `https://docs.etic-insa.com/api/v1/auth/callback`. ETIC Members la compare **octet pour octet**
  à l'URL enregistrée dans son admin ; changer le domaine impose de mettre à jour la déclaration
  **avant** le déploiement.
- **Un secret ne quitte jamais le serveur.** Ni `ETIC_APP_SECRET`, ni `HUBSPOT_PRIVATE_APP_TOKEN`,
  ni `GOOGLE_SERVICE_ACCOUNT_JSON` n'apparaissent dans un bundle frontend ou dans un log.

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
python -m seeds.seed                  # seed idempotent (create-only)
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
administrateur a modifié**.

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
# Backend — SQLite en mémoire, AUTH_MODE=mock : aucun PostgreSQL nécessaire
cd backend && pytest -n auto

# Front admin
cd frontend && npm test && npx oxlint && npx tsc -b
```

Aucun test ne sort sur le réseau : les appels externes sont mockés avec `respx`.

Contrôles de la CI, à rejouer localement avant de pousser :

```bash
ruff check backend && ruff format --check backend
cd backend && pytest -n auto
cd frontend && npm run gen:api && git diff --exit-code && npx tsc -b && npx oxlint
pip-audit --strict && (cd frontend && npm audit --audit-level=high)
```

**La CI a quatre jobs, tous bloquants** (`.github/workflows/ci.yml`, DEP-02) : backend
(ruff + pytest), contrat d'API (`openapi.gen.ts` + `tsc -b`), vulnérabilités
(`pip-audit` + `npm audit --audit-level=high`), frontend (`oxlint` + `tsc -b`). Aucune exception
n'est configurée ; toute exception future doit être justifiée en commentaire par son
**atteignabilité** — un scan qu'on peut ignorer n'est pas un scan.

---

## Déploiement sur le VPS (DEP-01)

### Ce que la stack fait et ne fait pas

La stack `docker-compose.yml` déclare quatre services : `api` et `frontend`, qui démarrent
toujours, plus `postgres` et `backup`, qui portent le **profil Compose `dev`** et ne démarrent donc
qu'en développement et en recette (section suivante).

Elle **n'embarque pas de reverse proxy** : TLS, certificats et routage sont assurés par le
**reverse proxy déjà installé sur le VPS**, devant lequel l'admin est servie en HTTPS sur
`https://docs.etic-insa.com`.

Conséquences concrètes :

- Les ports sont publiés sur **127.0.0.1 uniquement** (`API_HTTP_PORT`, `FRONTEND_HTTP_PORT`) : rien
  n'est exposé sur l'internet public par la stack.
- **PostgreSQL n'est publié sur aucun port** et vit sur un réseau Docker `internal`.
- Le VPS est **mutualisé avec ETIC Members** (risque 14.5) : chaque service déclare des **limites de
  CPU et de mémoire** pour qu'un incident de ressources ne traverse pas d'une application à l'autre.
  Vérifiez aussi qu'aucun port choisi n'entre en collision (`ss -ltnp`).

### Les deux modes de base de données

`CAHIER_DES_CHARGES.md` §10.1 place la base `eticdocs` sur l'**instance PostgreSQL existante** du
VPS, mutualisée avec ETIC Members — mutualiser l'instance, c'est mutualiser les **sauvegardes**, et
ne pas maintenir un dispositif parallèle est une exigence, pas un raccourci. `ARCHITECTURE.md` §12
le formalise : le service `postgres` de la stack est **réservé au développement local**.

| Contexte | Commande | Base | `postgres` / `backup` |
|---|---|---|---|
| Production (VPS) | `docker compose up -d --build` | instance PostgreSQL existante du VPS | **ne démarrent pas** (profil `dev` non activé) |
| Développement, recette | `docker compose --profile dev up -d --build` | conteneur `postgres` de la stack | démarrent |

**Un seul réglage change** : `DATABASE_URL` et `DATABASE_URL_OWNER` (`.env`, section 2). Aucun
`docker-compose.override.yml`, aucune ligne à commenter — un profil Compose et deux URL.

En production, la base `eticdocs` et les rôles `eticdocs_owner` / `eticdocs_app` sont créés **une
fois** sur l'instance existante. Le script d'initialisation du conteneur (`configs.init_roles` dans
`docker-compose.yml`) est la référence de ce qu'il faut exécuter : création du rôle applicatif,
`GRANT CONNECT` / `USAGE`, retrait de `CREATE` sur le schéma `public`, et droits par défaut sur les
objets créés par le propriétaire. La restriction `INSERT`/`SELECT` sur `evenements_audit` (NFR-04),
elle, est posée par la migration `0001_initial` — pas par ce script, qui tourne avant que la table
n'existe.

Deux points restent à vérifier avec l'exploitant du VPS : la **version majeure** de l'instance
PostgreSQL existante (elle doit être alignée sur `POSTGRES_IMAGE`, sans quoi `pg_dump` refusera de
sauvegarder une base plus récente que lui) et le fait que la base `eticdocs` soit bien **incluse
dans le périmètre des sauvegardes** de l'instance.

### Routage attendu du reverse proxy

Une seule origine publique, `docs.etic-insa.com`, routée par chemin :

| Chemin | Destination |
|---|---|
| `/api/…` et `/health` | `127.0.0.1:${API_HTTP_PORT}` (service `api`) |
| tout le reste | `127.0.0.1:${FRONTEND_HTTP_PORT}` (service `frontend`) |

Le proxy doit **écraser** (et non recopier depuis le client) les en-têtes `X-Forwarded-Proto`,
`X-Forwarded-Host` et `X-Forwarded-For`. Ce n'est pas cosmétique : la vérification de la signature
HubSpot v3 reconstruit l'URI **publique** signée par HubSpot à partir de ces en-têtes
(`INTEGRATIONS.md` §1.3). Un en-tête contrôlable par le client rendrait la signature contournable.

> **À CONFIRMER** avec l'exploitant du VPS : nature du reverse proxy en place (nginx, Traefik,
> autre), emplacement de sa configuration, et mécanisme d'obtention des certificats. Le cahier des
> charges dit « le reverse proxy existant » sans le nommer, et rien n'est supposé ici.

### Déployer et mettre à jour

```bash
cd /chemin/vers/etic-docs
git pull
docker compose up -d --build          # reconstruit, applique les migrations, redémarre
docker compose ps
docker compose logs -f api            # vérifier les migrations et le seed
curl -s http://127.0.0.1:8001/health
```

---

## Sauvegarde et restauration (DEP-03)

### Dispositif

La base `eticdocs` rejoint le **dispositif de sauvegarde existant du VPS** — il n'y a **pas de
dispositif parallèle à maintenir** (`CAHIER_DES_CHARGES.md` §10.1). C'est la raison même de
mutualiser l'instance PostgreSQL : en production, `eticdocs` est sauvegardée **par le dispositif de
l'instance**, et le service `backup` de la stack **ne démarre pas** (profil `dev`).

Le service `backup` sert donc au mode **stack autonome** (développement, recette) : il sauvegarde la
base du conteneur `postgres` et fournit un fichier exploitable. Les procédures ci-dessous
s'exécutent dans ce mode ; `docker compose run … backup` active le profil `dev` de lui-même. Pour
sauvegarder ou restaurer la base sur l'**instance du VPS**, les mêmes commandes `pg_dump` /
`pg_restore` s'exécutent depuis le VPS avec les identifiants de `DATABASE_URL_OWNER`, sans passer
par ce conteneur.

Ce que fait le service `backup`, toutes les `BACKUP_INTERVAL_SECONDS` :

1. `pg_dump --format=custom` vers un fichier **temporaire** (`.part`) ;
2. **vérification** du fichier par `pg_restore --list` ;
3. **renommage atomique** en `eticdocs-<horodatage>.dump` dans `BACKUP_DIR` ;
4. **élagage local** des dumps de plus de `BACKUP_KEEP_DAYS` jours — **uniquement après une
   vérification réussie**.

L'ordre de ces étapes est la leçon reprise d'ETIC Members : **la fraîcheur n'est pas la validité**.
Un dump tronqué qui respecte la rétention détruirait un dump valide. Ici, un dump non vérifiable est
supprimé et n'entraîne aucun élagage.

> Le répertoire `BACKUP_DIR` contient des données personnelles (NFR-05) : droits **0700**, et son
> contenu est balayé par le dispositif de sauvegarde du VPS. Les fichiers y sont écrits par le
> conteneur, donc appartenant à `root` sur l'hôte. **À CONFIRMER** avec l'exploitant : chemin exact
> attendu, et fréquence de balayage.

### Procédure de restauration — à tester AVANT la mise en production

DEP-03 exige que la restauration soit **documentée et testée**, avec un **compte rendu**. Une
sauvegarde jamais restaurée n'est pas une sauvegarde, c'est une intention.

#### A. Test de restauration (non destructif) — c'est ce test qui satisfait DEP-03

Il restaure dans une base **jetable**, sans toucher à `eticdocs`.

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
| 3 | Créer les permissions `eticdocs.manage` et `eticdocs.read` et les attribuer | Admin ETIC Members | AUTH-02 |
| 4 | Rattacher le scope `eticmembers.directory.read` (et `…directory.contact` **seulement si** AUTH-04 l'exige) | Admin ETIC Members (exige `eticmembers.access.manage` **et** `eticmembers.critical.manage`) | AUTH-07, AUTH-04 |
| 5 | Créer le projet développeur et l'**app privée** HubSpot, avec les **scopes de lecture seule** listés dans `INTEGRATIONS.md` §1.2 | Compte développeur HubSpot | `HUBSPOT_PRIVATE_APP_TOKEN`, `HUBSPOT_APP_SECRET` |
| 6 | **Vérifier** la disponibilité des UI Extensions React et de l'emplacement barre latérale sur le plan **HubSpot Pro** | HubSpot (risque 14.1) | Confirmation ou bascule sur le plan de repli |
| 7 | **Établir** où se trouve l'identité de l'utilisateur dans une requête `hubspot.fetch()` et si elle est couverte par la signature | Test réel sur le portail (`INTEGRATIONS.md` §1.4) | Déblocage d'AUTH-04/05/06 |
| 8 | Vérifier la **convention de nommage** des transactions existantes (4 premiers caractères = numéro d'étude) | HubSpot (risque 14.7) | Fiabilité de MET-13/14 |
| 9 | Créer le projet Google Cloud, activer **l'API Drive seule**, créer le **compte de service** et sa clé JSON | Google Cloud Console | `GOOGLE_SERVICE_ACCOUNT_JSON` |
| 10 | Créer le Drive partagé **« ETIC Docs »**, y ajouter le compte de service au rôle **minimal**, créer `Etudes/` et `Templates/` | Google Drive | `GOOGLE_SHARED_DRIVE_ID`, arborescence INT-03 |
| 11 | Créer la base `eticdocs` et les rôles `eticdocs_owner` / `eticdocs_app` sur l'**instance PostgreSQL existante** du VPS (§10.1), et vérifier sa **version majeure** | VPS | `DATABASE_URL`, `DATABASE_URL_OWNER` |
| 12 | Pointer `docs.etic-insa.com` (DNS) et configurer le **reverse proxy existant** : TLS, routage par chemin, en-têtes `X-Forwarded-*` **écrasés** | VPS / DNS | DEP-01 |
| 13 | Intégrer la base `eticdocs` (ou le répertoire `BACKUP_DIR`) au **dispositif de sauvegarde existant** du VPS | VPS | DEP-03 |
| 14 | **Exécuter le test de restauration** et produire son compte rendu | VPS (section ci-dessus) | DEP-03 |
| 15 | Déclarer les **quatre jobs de la CI** comme *required status checks* sur `main` | GitHub → Settings → Branches | DEP-02 réellement bloquant |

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
  un `TODO(Lot 1 — …, §…)`, un `501`, ou une mention « à confirmer » dans le document concerné —
  jamais une valeur inventée.
