# 📊 Statistiques de code — ETIC Docs

> Décompte précis réalisé avec [`cloc`](https://github.com/AlDanial/cloc) v2.10, qui sépare le
> **code** réel des **commentaires** et des **lignes vides**. Périmètre : les fichiers suivis par
> git et les nouveaux fichiers pas encore commités, **sauf tout ce qu'un `.gitignore` écarte** (même
> un fichier déjà suivi) — donc sans les worktrees de `.claude/worktrees/` —, **et sauf les
> fichiers que personne n'écrit** : verrous de dépendances (`package-lock.json`, `uv.lock`) et
> types générés (`frontend/src/types/openapi.gen.ts`). Mesuré sur le commit `4c99413`.

---

## En bref

Le projet représente **~145 500 lignes de code**, réparties sur **717 fichiers**. Une fois les
tests mis à part :

| | Code effectif | Code de tests | Total |
|---|---:|---:|---:|
| 🐍 **Backend** (Python / FastAPI) | 41 058 | 43 942 | 85 000 |
| 🟦 **Admin** (TypeScript + CSS / React) | 19 400 | 12 598 | 31 998 |
| 🟧 **Carte HubSpot** (TypeScript / React) | 10 820 | 3 768 | 14 588 |
| 🗂️ **Config, scripts & doc** (Markdown, Shell, JSON…) | — | — | 13 880 |
| **Total** | **71 278** | **60 308** | **145 466** |

- Côté **backend**, les tests dépassent le code applicatif (**~107 %**) : la couverture est très
  dense.
- Côté **admin**, les tests pèsent **~65 %** du code effectif.
- Côté **carte**, les tests pèsent **~35 %** du code effectif.

À cela s'ajoutent **~33 800 lignes de commentaires**, signe d'un code abondamment documenté
(surtout côté Python, où plus de 22 % des lignes non vides sont des commentaires).

---

## Backend (`backend/`)

Est compté comme **test** tout fichier Python sous `backend/tests/` (y compris `conftest.py`) ;
les données de test en JSON sont rangées avec la config.

| Catégorie | Fichiers | Code | Commentaires | Vides |
|---|---:|---:|---:|---:|
| Python effectif (`app/`, `alembic/`, `seeds/`…) | 216 | 41 058 | 17 642 | 10 887 |
| Python de tests (`tests/`) | 115 | 43 942 | 6 555 | 12 516 |
| **Total Python** | **331** | **85 000** | **24 197** | **23 403** |

---

## Admin (`frontend/`)

Est compté comme **test** tout fichier `*.test.ts` / `*.test.tsx`, ainsi que les utilitaires de
test de `src/test/` (`setup.ts`, `rendu.tsx`).

| Catégorie | Fichiers | Code | Commentaires | Vides |
|---|---:|---:|---:|---:|
| TypeScript effectif | 180 | 19 376 | 4 034 | 1 501 |
| CSS | 1 | 24 | 18 | 4 |
| **Total effectif** | **181** | **19 400** | **4 052** | **1 505** |
| TypeScript de tests | 38 | 12 598 | 842 | 1 807 |
| **Total admin** | **219** | **31 998** | **4 894** | **3 312** |

> `cloc` regroupe `.ts` et `.tsx` sous « TypeScript ». Les types `src/types/openapi.gen.ts`
> (12 823 lignes de code), produits à partir du schéma OpenAPI du backend (`scripts/gen-api.mjs`),
> ne sont pas comptés : ils gonfleraient le volume sans être du code maintenu à la main.

---

## Carte HubSpot (`hubspot-card/`)

Est compté comme **test** tout fichier `*.test.ts` / `*.test.tsx`. La configuration ESLint
(`eslint.config.js`) est rangée avec la config.

| Catégorie | Fichiers | Code | Commentaires | Vides |
|---|---:|---:|---:|---:|
| TypeScript effectif | 74 | 10 820 | 3 168 | 923 |
| TypeScript de tests | 18 | 3 768 | 126 | 508 |
| **Total carte** | **92** | **14 588** | **3 294** | **1 431** |

---

## Config, scripts & documentation

| Langage | Fichiers | Code | Commentaires | Vides |
|---|---:|---:|---:|---:|
| Markdown | 23 | 8 906 | 0 | 1 988 |
| Bourne Shell | 15 | 1 992 | 596 | 219 |
| JSON | 15 | 1 065 | 0 | 4 |
| Python (scripts hors `backend/`) | 3 | 943 | 185 | 201 |
| YAML | 4 | 581 | 421 | 85 |
| JavaScript | 4 | 143 | 54 | 11 |
| TOML | 3 | 102 | 56 | 12 |
| Dockerfile | 3 | 52 | 89 | 27 |
| INI | 1 | 37 | 17 | 12 |
| Mako | 1 | 24 | 0 | 9 |
| SVG | 2 | 18 | 0 | 0 |
| HTML | 1 | 17 | 9 | 0 |
| **Total** | **75** | **13 880** | **1 427** | **2 568** |

> Le Markdown, ce sont les documents de référence (cahier des charges, architecture,
> intégrations…). Le JSON est surtout `backend/seeds/balises_reference.json` (611 lignes) et
> `backend/tests/parite_frais.json` (198), le reste étant des manifestes (`package.json`,
> `tsconfig`, carte HubSpot). Les deux `package-lock.json` (8 818 lignes) ne sont pas comptés.

---

## Détail global par langage

| Langage | Fichiers | Code | Commentaires | Vides |
|---|---:|---:|---:|---:|
| Python | 334 | 85 943 | 24 382 | 23 604 |
| TypeScript | 310 | 46 562 | 8 170 | 4 739 |
| Markdown | 23 | 8 906 | 0 | 1 988 |
| Bourne Shell | 15 | 1 992 | 596 | 219 |
| JSON | 15 | 1 065 | 0 | 4 |
| YAML | 4 | 581 | 421 | 85 |
| JavaScript | 4 | 143 | 54 | 11 |
| TOML | 3 | 102 | 56 | 12 |
| Dockerfile | 3 | 52 | 89 | 27 |
| INI | 1 | 37 | 17 | 12 |
| CSS | 1 | 24 | 18 | 4 |
| Mako | 1 | 24 | 0 | 9 |
| SVG | 2 | 18 | 0 | 0 |
| HTML | 1 | 17 | 9 | 0 |
| **Total** | **717** | **145 466** | **33 812** | **30 714** |

---

## Régénérer ces chiffres

```bash
# Fichiers suivis + nouveaux fichiers non ignorés, MOINS les fichiers suivis qu'un .gitignore
# écarte (git ls-files -c les garde sinon : un motif ajouté après coup ne les sort pas du dépôt),
# MOINS les verrous de dépendances et les types générés
EXCLUS='(^|/)package-lock\.json$|\.lock$|openapi\.gen\.ts$'
F() { comm -23 <(git ls-files -co --exclude-standard "$@" | sort) \
               <(git ls-files -ci --exclude-standard "$@" | sort) | grep -vE "$EXCLUS"; }
CLOC() { npx --yes cloc --quiet --hide-rate "$@"; }

# Global
CLOC --list-file=<(F)

# Backend : effectif / tests
CLOC --list-file=<(F backend | grep -v '^backend/tests/') --include-lang=Python
CLOC --list-file=<(F backend/tests) --include-lang=Python

# Admin : effectif / tests
CLOC --list-file=<(F frontend | grep -vE '\.test\.tsx?$|^frontend/src/test/') --include-lang=TypeScript,CSS
CLOC --list-file=<(F frontend/src | grep -E '\.test\.tsx?$|^frontend/src/test/')

# Carte : effectif / tests
CLOC --list-file=<(F hubspot-card | grep -vE '\.test\.tsx?$') --include-lang=TypeScript
CLOC --list-file=<(F hubspot-card | grep -E '\.test\.tsx?$')

# Config, scripts & doc : tout le reste
CLOC --list-file=<(F | grep -vE '^backend/.*\.py$|^(frontend|hubspot-card)/.*\.(tsx?|css)$')
```

À lancer depuis la racine du checkout principal (dans un worktree, le résultat est le même : les
autres worktrees sont sous `.claude/worktrees/`, ignoré). `npx cloc` suffit (ou `npm install -g
cloc` puis `cloc` directement). Tout ce que les `.gitignore` écartent est exclu : dépendances
(`node_modules`, environnements virtuels), caches, builds, worktrees, sorties Playwright, logs — y
compris un fichier qui aurait été commité avant d'être ignoré. Pour vérifier qu'aucun fichier suivi
n'est ignoré par erreur (motif trop large) : `git ls-files -ci --exclude-standard` doit être vide.
