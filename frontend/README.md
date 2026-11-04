# `frontend/` — admin web ETIC Docs (`docs.etic-insa.com`)

React 19 + TypeScript + Vite · Tailwind CSS 4 · TanStack Query v5 · `react-router-dom` v7 en
**data router**. Contrat : `ARCHITECTURE.md` §8 ; besoins : `CAHIER_DES_CHARGES.md` §8.

## Développement

```bash
npm install
npm run dev        # http://localhost:5173, /api proxifié vers VITE_DEV_API_PROXY
npm run typecheck  # tsc -b
npm run lint       # oxlint
npm test           # vitest : node pour la logique, jsdom pour les composants
npm run build      # tsc -b && vite build
```

## Repères d'architecture

| Sujet | Où |
|---|---|
| Client HTTP **unique** (`creerClientHttp` de `@etic-insa/auth`, `credentials: include`, `ErreurApi`, 401 signalé) | `src/api/client.ts` |
| Un module par ressource | `src/api/*.ts` |
| Un hook TanStack Query par ressource | `src/hooks/*.ts` |
| Session (`AuthProvider`, `SessionRequise`, `useAuth` de `@etic-insa/auth`) | `src/app/Root.tsx`, `src/app/ProtectedRoute.tsx` |
| Droits d'ETIC Docs et leurs libellés | `src/auth/permissions.ts` |
| Arborescence de routes (Root → public → ProtectedRoute → Layout → PageBoundary) | `src/router.tsx` |
| Composants maison (aucune bibliothèque UI) | `src/components/` |
| Logos (ETIC, ETIC Docs) et leur emploi | `src/assets/*.svg`, `src/components/Logo.tsx` |
| Configuration à l'exécution (`window.__ENV__`) | `src/env.ts`, `public/env.js`, `docker-entrypoint.sh` |

**L'admin est réservée à `eticdocs.manage`.** `src/app/AccesAdmin.tsx` rend la page de profil
(`src/pages/ProfilPage.tsx`) à tout autre membre, quelle que soit l'URL : les pages n'ont donc
aucune variante lecture seule, et n'ont pas à tester de droit. Cette barrière est cosmétique — le
serveur refuse (403) toute route de données de l'admin sans `manage` et fait autorité, toujours ;
voir l'en-tête de `src/auth/permissions.ts`.

## Charte (CHA-01)

Thème clair, sobre. L'orange HubSpot est défini **en un seul point**, le thème Tailwind de
`src/index.css` (`--color-accent`). Critère d'acceptation vérifiable :

```bash
grep -rin --include='*.ts' --include='*.tsx' --include='*.css' 'ff7a59' src public
# doit renvoyer EXACTEMENT une ligne : src/index.css
```

(La commande est volontairement limitée à `src`/`public` : le présent fichier contient le motif
recherché et fausserait un décompte à l'échelle du dossier. Elle ignore les **images** —
`src/assets/*.svg` et `public/favicon.svg` : l'orange y appartient au DESSIN des logos, que la
charte ne pilote pas. Un logo ne suit pas `--color-accent` ; le changer, c'est changer le fichier.)

Toute nuance dérivée passe par un utilitaire Tailwind (`hover:brightness-95`, `bg-accent/10`),
jamais par une seconde valeur hexadécimale.

## Types dérivés de l'OpenAPI

`npm run gen:api` appelle `backend/scripts/export_openapi.py`, qui interroge
`create_app().openapi()` **sans démarrer de serveur**, et écrit `src/types/openapi.gen.ts` —
**fichier généré et commité**. `src/types/api.ts` n'en est qu'une **façade** : elle ne déclare
rien, elle renomme (`S["EtudeJsonV1"]` → `EtudeJsonPayload`…). Tout le reste du front importe la
façade et jamais le fichier généré.

```bash
(cd ../backend && uv sync --locked --extra dev)   # ou un venv actif : le script suit VIRTUAL_ENV
npm run gen:api                  # régénère src/types/openapi.gen.ts
git diff -- src/types/openapi.gen.ts   # doit être VIDE si le contrat n'a pas bougé
npx tsc -b                       # tout écart de contrat remonte à la compilation (build, job CI n°4)
```

L'interpréteur Python est choisi dans cet ordre : `$PYTHON`, puis `$VIRTUAL_ENV/bin/python`, puis
`python3` (cas de la CI). La sortie est déterministe (`sort_keys` côté backend) : c'est ce qui
permet au job CI n°2 d'exiger `git diff --exit-code` sans produire de faux positifs.

**Ne jamais réintroduire de types écrits à la main.** Un champ absent du contrat est un manque
**côté backend**, pas une forme à recopier ici : une forme recopiée cesse d'être vérifiée au
premier renommage Pydantic, et c'est précisément ce que §8 supprime.

Deux pièges du contrat, à connaître avant d'écrire un appel :

| Route | Ce qu'on croit | Ce que dit le contrat |
|---|---|---|
| `GET /api/v1/types-document`, `GET /api/v1/parametres`, `…/balises` | enveloppe `Paginated` | **tableau nu**, sans `limit`/`offset` |
| `GET /api/v1/documents?etude=` | numéro d'étude à 4 chiffres | **identifiant technique** (entier ≥ 1) |

Note d'outillage : `openapi-typescript` déclare un peer `typescript@^5.x` périmé ; le projet est en
TypeScript 6 et force la résolution via `overrides` dans `package.json`.

## Déploiement

`Dockerfile` multi-étapes (build Vite → nginx), servi sur le port **8080**. **TLS et routage de
domaine sont assurés par le reverse proxy existant du VPS** : ni certificat ni proxy inverse dans
cette image (`ARCHITECTURE.md` §12).

`docker-entrypoint.sh` écrit `/env.js` depuis la variable `API_BASE_URL` du conteneur à chaque
démarrage : la **même image** sert dev, staging et prod. `/env.js` est servi en
`no-store` — sans quoi un navigateur garderait la configuration d'un environnement précédent.
