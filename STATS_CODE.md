# 📊 Statistiques de code — ETIC Docs

> Décompte précis réalisé avec [`cloc`](https://github.com/AlDanial/cloc) v2.10, qui sépare le
> **code** réel des **commentaires** et des **lignes vides**. Périmètre : les fichiers suivis par
> git et les nouveaux fichiers pas encore commités, **sauf tout ce qu'un `.gitignore` écarte** (même
> un fichier déjà suivi) — donc sans les worktrees de `.claude/worktrees/`. Mesuré sur le commit
> `f13a47a`.

---

## En bref

Le projet représente **~140 600 lignes de code**, réparties sur **649 fichiers**. Une fois les
tests mis à part :

| | Code effectif | Code de tests | Total |
|---|---:|---:|---:|
| 🐍 **Backend** (Python / FastAPI) | 35 620 | 38 432 | 74 052 |
| 🟦 **Admin** (TypeScript + CSS / React) | 25 521 | 8 767 | 34 288 |
| 🟧 **Carte HubSpot** (TypeScript / React) | 8 940 | 2 659 | 11 599 |
| 🗂️ **Config, scripts & doc** (JSON, Markdown, Shell…) | — | — | 20 670 |
| **Total** | **70 081** | **49 858** | **140 609** |

- Côté **backend**, les tests dépassent le code applicatif (**~108 %**) : la couverture est très
  dense.
- Côté **admin**, les tests pèsent **~34 %** du code effectif — **~58 %** si l'on écarte les types
  OpenAPI générés (voir plus bas).
- Côté **carte**, les tests pèsent **~30 %** du code effectif.

À cela s'ajoutent **~34 300 lignes de commentaires**, signe d'un code abondamment documenté
(surtout côté Python, où plus de 22 % des lignes non vides sont des commentaires).

---

## Backend (`backend/`)

Est compté comme **test** tout ce qui se trouve sous `backend/tests/` (y compris `conftest.py`).

| Catégorie | Fichiers | Code | Commentaires | Vides |
|---|---:|---:|---:|---:|
| Python effectif (`app/`, `alembic/`, `seeds/`…) | 195 | 35 620 | 15 769 | 9 645 |
| Python de tests (`tests/`) | 106 | 38 432 | 5 867 | 11 052 |
| **Total Python** | **301** | **74 052** | **21 636** | **20 697** |

---

## Admin (`frontend/`)

Est compté comme **test** tout fichier `*.test.ts` / `*.test.tsx`, ainsi que les utilitaires de
test de `src/test/` (`setup.ts`, `rendu.tsx`).

| Catégorie | Fichiers | Code | Commentaires | Vides |
|---|---:|---:|---:|---:|
| TypeScript effectif | 161 | 25 482 | 7 834 | 1 228 |
| &nbsp;&nbsp;↳ dont types générés (`src/types/openapi.gen.ts`) | 1 | 10 467 | 4 390 | 1 |
| &nbsp;&nbsp;↳ dont TypeScript écrit à la main | 160 | 15 015 | 3 444 | 1 227 |
| CSS | 1 | 39 | 31 | 10 |
| **Total effectif** | **162** | **25 521** | **7 865** | **1 238** |
| TypeScript de tests | 32 | 8 767 | 626 | 1 213 |
| **Total admin** | **194** | **34 288** | **8 491** | **2 451** |

> `cloc` regroupe `.ts` et `.tsx` sous « TypeScript ». `openapi.gen.ts` est produit à partir du
> schéma OpenAPI du backend (`scripts/gen-api.mjs`) : il gonfle le volume sans être du code
> maintenu à la main.

---

## Carte HubSpot (`hubspot-card/`)

Est compté comme **test** tout fichier `*.test.ts` / `*.test.tsx`. La configuration ESLint
(`eslint.config.js`) est rangée avec la config.

| Catégorie | Fichiers | Code | Commentaires | Vides |
|---|---:|---:|---:|---:|
| TypeScript effectif | 66 | 8 940 | 2 740 | 793 |
| TypeScript de tests | 15 | 2 659 | 90 | 371 |
| **Total carte** | **81** | **11 599** | **2 830** | **1 164** |

---

## Config, scripts & documentation

| Langage | Fichiers | Code | Commentaires | Vides |
|---|---:|---:|---:|---:|
| JSON | 16 | 9 650 | 0 | 4 |
| Markdown | 21 | 7 410 | 0 | 1 656 |
| Bourne Shell | 15 | 1 937 | 574 | 215 |
| Python (scripts hors `backend/`) | 2 | 697 | 145 | 135 |
| YAML | 4 | 580 | 421 | 85 |
| JavaScript | 3 | 138 | 49 | 11 |
| TOML | 3 | 102 | 54 | 12 |
| Dockerfile | 3 | 52 | 89 | 27 |
| INI | 1 | 37 | 17 | 12 |
| SVG | 3 | 28 | 0 | 0 |
| Mako | 1 | 24 | 0 | 9 |
| HTML | 1 | 15 | 6 | 0 |
| **Total** | **73** | **20 670** | **1 355** | **2 166** |

> Le JSON est dominé par les deux `package-lock.json` (carte : 5 384 lignes, admin : 3 413) ; le
> reste est surtout `backend/seeds/balises_reference.json` (611). Le Markdown, ce sont les
> documents de référence (cahier des charges, architecture, intégrations…).

---

## Détail global par langage

| Langage | Fichiers | Code | Commentaires | Vides |
|---|---:|---:|---:|---:|
| Python | 303 | 74 749 | 21 781 | 20 832 |
| TypeScript | 274 | 45 848 | 11 290 | 3 605 |
| JSON | 16 | 9 650 | 0 | 4 |
| Markdown | 21 | 7 410 | 0 | 1 656 |
| Bourne Shell | 15 | 1 937 | 574 | 215 |
| YAML | 4 | 580 | 421 | 85 |
| JavaScript | 3 | 138 | 49 | 11 |
| TOML | 3 | 102 | 54 | 12 |
| Dockerfile | 3 | 52 | 89 | 27 |
| CSS | 1 | 39 | 31 | 10 |
| INI | 1 | 37 | 17 | 12 |
| SVG | 3 | 28 | 0 | 0 |
| Mako | 1 | 24 | 0 | 9 |
| HTML | 1 | 15 | 6 | 0 |
| **Total** | **649** | **140 609** | **34 312** | **26 478** |

---

## Régénérer ces chiffres

```bash
# Fichiers suivis + nouveaux fichiers non ignorés, MOINS les fichiers suivis qu'un .gitignore
# écarte (git ls-files -c les garde sinon : un motif ajouté après coup ne les sort pas du dépôt)
F() { comm -23 <(git ls-files -co --exclude-standard "$@" | sort) \
               <(git ls-files -ci --exclude-standard "$@" | sort); }
CLOC() { npx --yes cloc --quiet --hide-rate "$@"; }

# Global
CLOC --list-file=<(F)

# Backend : effectif / tests
CLOC --list-file=<(F backend | grep -v '^backend/tests/') --include-lang=Python
CLOC --list-file=<(F backend/tests)

# Admin : effectif / tests / types générés
CLOC --list-file=<(F frontend | grep -vE '\.test\.tsx?$|^frontend/src/test/') --include-lang=TypeScript,CSS
CLOC --list-file=<(F frontend/src | grep -E '\.test\.tsx?$|^frontend/src/test/')
CLOC frontend/src/types/openapi.gen.ts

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
