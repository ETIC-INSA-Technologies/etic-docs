# ETIC Docs

Application de gestion documentaire des études d'**ETIC**, la Junior-Entreprise de l'INSA. Elle se
présente sous deux formes : une **carte dans HubSpot**, sur la fiche Transaction, et une
**interface d'administration web** sur `docs.etic-insa.com`. Les identités et les droits viennent
d'**ETIC Members** ; les fichiers vivent sur un **Drive partagé Google** ; PostgreSQL porte les
métadonnées et le **JSON d'étude**.

## État

Lots 1 et 2 **livrés**, et du Lot 3 l'envoi en signature électronique, le canal Slack des
intervenants, les notifications Slack de la signature et les alertes Slack ; trésorerie et automatisations ne sont pas cadrées. Périmètre : `ARCHITECTURE.md`
§1. Reste à faire :

- la **recette** sur HubSpot, le Drive et l'API Anthropic réels — scénario :
  `CAHIER_DES_CHARGES.md` §13.4 ; les essais réels de l'analyse du phasage (réflexion adaptative
  et sortie structurée, plafond de sortie, lecture des semaines d'un vrai phasage) en font partie ;
- la **recette de la signature** sur LiveConsent réel — `CAHIER_DES_CHARGES.md` §13.5 ;
- la **mise en service de l'app Slack**, un premier « Canal Slack » réel et une première
  notification de signature (`EXPLOITATION.md` §1,
  `INTEGRATIONS.md` §7 n° 26) ;
- le **test de restauration** et son compte rendu (`EXPLOITATION.md` §3) ;
- la vérification des droits du journal d'audit **sur ETIC Data même** (`\dp evenements_audit`,
  `DATABASE.md` §9) : la CI ne l'exerce que sur une base jetable ;
- les **points à confirmer** auprès des services externes (`INTEGRATIONS.md` §7).

## Documents

| Document | Contenu |
|---|---|
| `ONBOARDING.md` | Premier poste : outils, dépendances, plugin Claude Code, première vérification |
| `CAHIER_DES_CHARGES.md` | Le **quoi** et le **pourquoi** : exigences numérotées, décisions (§15) |
| `ARCHITECTURE.md` | Le **comment** : couches, conventions, routes, CI |
| `DATABASE.md` | Le schéma : tables, contraintes, index, ERD, rôles PostgreSQL, migrations |
| `INTEGRATIONS.md` | Contrats externes : HubSpot, ETIC Members, Google Drive, Anthropic, LiveConsent, Slack |
| `EXPLOITATION.md` | Déploiement, procédures, sauvegarde et restauration, configuration hors dépôt |
| `hubspot-card/README.md` | La carte HubSpot : contrat, développement, déploiement |
| `docs/etic-members/`, `docs/etic-data/` | Références d'ETIC Members et de l'instance PostgreSQL, non modifiées |
| `.env.example` | Toutes les variables d'environnement, commentées |
| `CLAUDE.md` | Consignes des sessions Claude Code |

En cas de désaccord, le cahier fait foi pour le fonctionnel, `ARCHITECTURE.md` pour le technique.

```
etic-docs/
├── backend/        FastAPI · SQLAlchemy 2 · Alembic
├── frontend/       Admin React 19 + TypeScript + Vite + Tailwind
├── hubspot-card/   Carte HubSpot (UI Extension React)
├── docs/           Références externes
└── scripts/        verifier.sh (contrôles de la CI), worktrees, démo locale
```

## Prérequis

| Outil | Version |
|---|---|
| Docker + Compose | Compose ≥ 2.24 |
| Python | 3.12 (`backend/.python-version`) |
| [uv](https://docs.astral.sh/uv/) | celle de `backend/Dockerfile` (`FROM ghcr.io/astral-sh/uv:…`) |
| Node.js | 24 LTS |
| Client PostgreSQL (`psql`, `pg_restore`) | 18, pour la restauration |

## Démarrage rapide

```bash
git clone <url-du-depot> etic-docs && cd etic-docs
docker network create dokploy-network 2>/dev/null || true   # réseau attendu par la stack

cp .env.example .env
$EDITOR .env    # remplacer les CHANGEME_… ; section 2, basculer DATABASE_URL(_OWNER) sur
                # les lignes « DEV » ; APP_ENV=dev ; ajouter http://localhost:5173 à CORS_ORIGINS

docker compose --profile dev up -d --build    # base comprise ; l'api migre et sème au démarrage
curl -s http://127.0.0.1:8001/api/health
```

Admin sur `http://127.0.0.1:8081`, API sur `http://127.0.0.1:8001`. Le profil `dev` démarre la base
locale : en production, la base est sur ETIC Data et la commande est `docker compose up -d --build`
(`EXPLOITATION.md` §1). L'API refuse de démarrer si un secret requis manque ou commence par
`CHANGEME_`.

## Configuration

`.env.example` documente chaque variable ; la liste normative est dans `ARCHITECTURE.md` §3.2.

- `.env` n'est jamais commité ; un secret ne quitte jamais le serveur.
- Deux rôles PostgreSQL : `DATABASE_URL` (`eticdocs_app`, l'application) et `DATABASE_URL_OWNER`
  (`eticdocs_owner`, les migrations). Seul leur hôte change entre la base locale et ETIC Data.
- `ADMIN_BASE_URL` fixe la `redirect_uri` du SSO (`{ADMIN_BASE_URL}/api/v1/auth/callback`), déclarée
  à l'identique dans ETIC Members : changer de domaine impose de la redéclarer avant de déployer.

## Développement

Premier poste : `scripts/installer-poste.sh` vérifie les prérequis et installe uv, le venv et les
`node_modules` aux emplacements attendus (`ONBOARDING.md`). Le détail, par partie :

Backend — une base est nécessaire pour l'exécuter, pas pour les tests :

```bash
docker compose --profile dev up -d postgres
cd backend
uv sync --locked --extra dev && source .venv/bin/activate     # versions de uv.lock
alembic upgrade head && python -m seeds.seed
uvicorn app.main:create_app --factory --reload --port 8000    # doc de l'API : /docs
```

Dépendances du backend : bornes dans `pyproject.toml`, versions figées dans `uv.lock` (commité),
que la CI, l'image et le venv installent. Après une modification des dépendances de
`pyproject.toml` : `uv lock` et commiter les deux ; monter un paquet : `uv lock --upgrade-package
<paquet>` ; puis `uv sync --locked --extra dev` sur le checkout de main.

Admin — appelle l'API sur `127.0.0.1:8000` :

```bash
cd frontend
npm ci && npm run dev     # http://localhost:5173
npm run gen:api           # après tout changement de schéma backend : openapi.gen.ts, commité
```

Carte HubSpot — détail dans `hubspot-card/README.md` :

```bash
cd hubspot-card
hs project install-deps && hs project dev
```

- Vocabulaire métier en **français** (`etude`, `numero`), technique en anglais (`get_db`).
- La carte n'utilise que les composants du SDK `@hubspot/ui-extensions`. En local, HubSpot
  ne signe pas les requêtes : injecter `CLIENT_SECRET` à `hs project dev`, jamais de « signature
  optionnelle » côté backend (`INTEGRATIONS.md` §1.3).
- Pour voir l'admin avec des données fictives, sans PostgreSQL ni vrai ETIC Members :
  `scripts/demo-locale.sh` — la connexion passe par un faux ETIC Members de développement
  (`scripts/faux_etic_members.py`).
- La session de l'admin vient de la bibliothèque partagée `etic-packages` (`etic-insa-auth` côté
  API, `@etic-insa/auth` côté navigateur, en versions exactes) : un correctif d'authentification
  s'y publie d'abord, puis se monte ici (`ARCHITECTURE.md` §5.1). Même en dev, l'API exige
  `SESSION_SECRET`, `ENCRYPTION_KEY` et `ETIC_APP_SECRET`.

## Migrations

```bash
cd backend
alembic upgrade head                                   # appliquer
alembic downgrade -1                                   # revenir d'un cran
alembic revision --autogenerate -m "<numéro>_…"        # créer, à relire et ajuster à la main
alembic heads                                          # doit renvoyer une seule tête
```

Les migrations partent du schéma de départ `0026_schema_de_depart.py`. Chaque migration a son
`downgrade` et met à jour `DATABASE.md` dans le même commit ; règles complètes : `DATABASE.md` §8.
En déploiement, c'est l'entrypoint de l'image `api` qui migre puis sème, avant de servir.

## Tests et CI

```bash
scripts/verifier.sh                 # rejoue la CI : backend, contrat, admin, carte, migrations, images
scripts/verifier.sh backend carte   # seulement ces cibles
(cd backend && pytest -n 4)         # backend seul (SQLite en mémoire, aucun réseau)
(cd frontend && npm test)           # admin seul
```

`verifier.sh` ne relance pas une étape dont rien n'a changé et lit sa dernière ligne comme un
bilan : `✔` tout est vert, `⚠` vert avec une chose à faire (Docker absent, `openapi.gen.ts` à
commiter, dépendances différentes de leur lockfile ou vulnérables), `✘` échec avec le chemin du
journal. Chaque étape reprend un job de la CI : **`✔` sur toutes les cibles implique une CI
verte**, sauf un avis de sécurité publié entre ce passage et le push, et ce qui ne s'exerce que sur
GitHub (résolution des actions, cache, concurrence). Le détail est dans l'en-tête du script.

La CI (`.github/workflows/ci.yml`) a sept jobs ; tout échec rend le run rouge, mais ne
bloque pas le déploiement, par choix (`EXPLOITATION.md` §4, action 12). Les jobs 3 et 6 tournent aussi
chaque matin sur `main` ; sur `main`, aucun run n'en annule un autre.

| Job | Vérifie |
|---|---|
| `1 · Backend (ruff + pytest)` | lint, format, tests |
| `2 · Contrat d'API (openapi.gen.ts)` | `openapi.gen.ts` à jour |
| `3 · Vulnérabilités (pip-audit + npm audit)` | une étape par arbre : `uv.lock` du backend, lockfiles de l'admin et de la carte |
| `3 bis · Carte HubSpot (eslint + tsc + prettier + vitest)` | lint, types, format et tests de la carte |
| `4 · Frontend (oxlint + vitest + build)` | lint, tests et build de l'admin |
| `5 · Migrations PostgreSQL (upgrade + downgrade)` | migrations sur PostgreSQL 18, schéma comparé aux modèles, droits du journal d'audit |
| `6 · Images Docker (build + scan + démarrage)` | construction des deux images, scan Trivy (failles HIGH/CRITICAL corrigibles) et cycles de vie des images de base, démarrage du backend contre PostgreSQL (migrations, seed) et du frontend, sondes `/api/health` et `/healthz`, refus de `/api/…` et de `/health` par le frontend, repli SPA de l'admin |
## Exploitation

Tout est dans `EXPLOITATION.md` : déploiement Dokploy et routage Traefik (§1), import des balises
de référence et changement de clé de chiffrement (§2), sauvegarde et restauration (§3), actions à
faire dans les consoles tierces (§4). Un push sur `main` part en production.

## Conventions

- Couches séparées (`ARCHITECTURE.md` §2.1) : routeurs minces, logique dans `services/`, HTTP
  externe dans `integrations/`, modèles sans logique.
- Toute mutation sensible : contrôle de permission → transaction → `audit.enregistrer`.
- Un document de référence se met à jour dans le même commit que ce qu'il décrit.
- Les commentaires expliquent le *pourquoi*.
- Rien n'est supposé : un point non livré porte un `TODO(Lot <n> — …§<section>)` (Lot 2 : avec
  son exigence, `TODO(Lot 2 — <exigence>, §<section>)`) et son endpoint répond `501`, jamais une
  valeur inventée.
