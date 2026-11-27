# `frontend/` — admin web ETIC Docs (`docs.etic-insa.com`)

React 19 + TypeScript + Vite · Tailwind CSS 4 · TanStack Query v5 · `react-router-dom` v7 en
**data router**. Interface : **`@etic-insa/ui`** (shadcn sur Base UI, `lucide-react`, Geist) ;
session : **`@etic-insa/auth`** — les bibliothèques communes des admins ETIC (dépôt
`etic-packages`), en **version exacte** dans `package.json`. Contrat : `ARCHITECTURE.md` §8 ;
besoins : `CAHIER_DES_CHARGES.md` §8.

**La bibliothèque d'abord.** Tout ce qui est générique vient d'`@etic-insa/ui`, et l'on y prend
le composant le plus adapté plutôt qu'un contrôle natif. Le métier reste dans `src/components/`.
Un composant générique qui manque, ou un défaut de la bibliothèque, se règle dans
`etic-packages` (dépôt public : ni code métier, ni nom de client, ni URL interne, ni secret ; une
modification passe par `npx changeset`), jamais par une surcharge ici. Elle n'est utilisable
qu'une fois publiée : build, tests et CI installent le paquet npm, puis la version exacte se
monte dans `package.json`.

## Développement

```bash
npm ci
npm run dev        # http://localhost:5173, /api proxifié vers VITE_DEV_API_PROXY (défaut :8000)
npm run typecheck  # tsc -b
npm run lint       # oxlint
npm test           # vitest
npm run build      # tsc -b && vite build
```

Pour voir l'admin avec des données, sans base PostgreSQL ni vrai SSO : `scripts/demo-locale.sh
start` depuis la racine du dépôt (API sur SQLite, faux ETIC Members, Vite sur le port 5183 ;
skill `/demo-locale`).

**Sources locales d'etic-packages.** En `npm run dev` seulement, le plugin `eticPackagesSources`
d'`@etic-insa/ui/vite` (`vite.config.ts`) sert les **sources** du checkout d'`etic-packages` à la
place des paquets installés, `@etic-insa/auth` compris : une modification de la bibliothèque se
voit aussitôt, sans publication. Checkout cherché dans `ETIC_UI_SOURCES` (chemin de
`packages/ui/src`), sinon à côté du dépôt (`../etic-packages`, aussi depuis un worktree) ; il lui
faut ses `node_modules`, sans quoi Vite sert les paquets installés. Vite annonce au démarrage la
source retenue (« Bibliothèque : … »). `ETIC_UI_SOURCES=npm` force les paquets installés.

## Tests

Un fichier en itération : `npx vitest run src/pages/DocumentsPage.test.tsx` ; en fin de tâche,
`scripts/verifier.sh admin` depuis la racine du dépôt.

- Deux projets vitest : `logique` (`*.test.ts`, sous Node) et `composants` (`*.test.tsx`, sous
  happy-dom, `src/test/setup.ts`). `@etic-insa/ui` est pré-bundlé une fois
  (`deps.optimizer`) ; quatre workers au plus.
- `@etic-insa/ui/test` double `matchMedia` : chaque test part de l'affichage ordinateur, le
  téléphone s'opte par `setMobileViewport(true)`.
- `src/test/rendu.tsx` monte une page dans son environnement réel (`QueryClient`,
  `AuthProvider`, data router) et simule l'API au niveau de `fetch`, jamais en remplaçant un
  hook. `@etic-insa/ui/test/controles` lit et manipule les contrôles de la bibliothèque comme
  un utilisateur (un bouton retenu par son `verrou` est `aria-disabled`, pas `disabled`).
- Les tests portent les règles métier et les garde-fous de l'interface (R9) : quand l'interface
  change, les sélecteurs changent, pas les règles. La mise en page se contrôle au navigateur
  (`/demo-locale`), pas sous happy-dom.

## Repères d'architecture

| Sujet | Où |
|---|---|
| Client HTTP **unique** (`creerClientHttp` de `@etic-insa/auth`, `credentials: include`, `ErreurApi`, 401 signalé) | `src/api/client.ts` |
| Un module par ressource | `src/api/*.ts` |
| Un hook TanStack Query par ressource | `src/hooks/*.ts` |
| Session (`AuthProvider`, `SessionRequise`, `useAuth` de `@etic-insa/auth`) | `src/app/Root.tsx`, `src/app/ProtectedRoute.tsx` |
| Droits d'ETIC Docs et leurs libellés | `src/auth/permissions.ts` |
| Arborescence de routes (Root → public → ProtectedRoute → AccesAdmin → Layout, coquille et `ErrorBoundary`) | `src/router.tsx` |
| Coquille, liens, thème, bandeaux d'erreur (`@etic-insa/ui`) | `src/app/Layout.tsx`, `src/app/Root.tsx` |
| Liste paginée portée par l'URL ; tiroir piloté par l'URL | `src/hooks/useParametresListe.ts` (`creerEtatListeRouteur` d'`@etic-insa/ui`, tailles de page du contrat, `useTiroirListe`) ; `useDetailSheet` et `DetailSheet` de `@etic-insa/ui` |
| Valeur absente, écrite « - » (`setEmptyValue`) : `EmptyValue`, `DetailItem` et repli des formateurs d'`@etic-insa/ui`, sans repli local | `src/valeurAbsente.ts`, importé en premier par `src/main.tsx` et `src/test/setup.ts` |
| Garde de saisie (navigation, fermeture de l'onglet) | `useBlocker(useUnsavedChangesGuard(modifie))` (`@etic-insa/ui`) |
| Composants métier des pages | `src/components/` |
| Logos (ETIC, ETIC Docs) et leur emploi | `src/assets/*.svg`, `src/components/Logo.tsx` |
| Configuration à l'exécution (`window.__ENV__`) | `src/env.ts`, `public/env.js`, `docker-entrypoint.sh` |

**L'admin est réservée à `eticdocs.manage`.** `src/app/AccesAdmin.tsx` rend la page de profil
(`src/pages/ProfilPage.tsx`) à tout autre membre, quelle que soit l'URL : les pages n'ont donc
aucune variante lecture seule, et n'ont pas à tester de droit. Cette barrière est cosmétique — le
serveur refuse (403) toute route de données de l'admin sans `manage` et fait autorité, toujours ;
voir l'en-tête de `src/auth/permissions.ts`.

## Charte (CHA-01)

**Thèmes clair et sombre** d'`@etic-insa/ui`, au choix du compte ETIC Members (clair, sombre ou
système), commun à toute la suite : `useThemeApplique` (`src/app/Root.tsx`) l'applique,
`theme-boot.js` de la bibliothèque (copié dans `public/` par `npm run theme-boot`, avant `dev` et
`build`, ignoré par git) le peint avant le premier rendu ; le menu du compte et la page de profil
le changent. La page de dépôt reste en clair, comme la fenêtre HubSpot qui l'affiche
(`public/theme-depot.js`, `src/app/RacineDepot.tsx`).

**Couleurs** : les neutres de la bibliothèque, et un seul accent, l'orange HubSpot. Il est posé en
un point unique, `src/index.css`, par le contrat d'accent d'`@etic-insa/ui` : `--primary` (aplat),
`--primary-foreground` (texte posé dessus), `--primary-text` (l'orange employé comme texte) et
`--ring` (focus), en clair et en sombre — valeurs qui passent le contrôle de contraste de la
bibliothèque. `src/index.css` est la seule feuille de l'application : Tailwind, la bibliothèque,
l'accent et l'aspect de la page de dépôt, rien d'autre. Les pages s'écrivent avec les composants
et des utilitaires Tailwind, couleurs par jetons (`bg-primary`, `text-muted-foreground`,
`text-warning`…) ; le jeton `accent` de shadcn est une surface neutre de survol, pas l'orange.

Critère d'acceptation vérifiable, depuis `frontend/` :

```bash
grep -rEil --include='*.ts' --include='*.tsx' --include='*.css' '#[0-9a-f]{3,8}\b|bg-white' src
# doit renvoyer EXACTEMENT un fichier : src/index.css
grep -ci 'ff7a59' src/index.css
# doit renvoyer 1 : l'orange n'y est écrit qu'une fois
```

Les **images** échappent au contrôle : dans `src/assets/*.svg` et `public/favicon.svg`, l'orange
appartient au dessin des logos, que la charte ne pilote pas ; changer un logo, c'est changer le
fichier.

## Principes d'interface

Les règles que suit chaque écran, en plus de celles de la bibliothèque (README
d'`@etic-insa/ui` : accessibilité, `FormField` autour de chaque champ, `TooltipButton` pour un
bouton à icône seule…). Le code et les tests les citent par leur numéro (« R9 »). Un écran qui
s'en écarte le propose à l'utilisateur avant d'être écrit.

**Hiérarchie et actions**

- **R1 — Une action principale par écran.** Au plus un bouton `default` (orange) visible par
  page, tiroir ou dialogue, dans chacun de ses états : la tâche pour laquelle on vient. Les autres
  en `outline`, `ghost` ou dans « … ».
- **R2 — Le rare et le destructif dans « Plus d'actions ».** Supprimer, archiver, ouvrir dans un
  autre outil, maintenance : `actionsSecondaires` de `DetailHeader` ou menu de la ligne, jamais à
  côté de l'action principale. Toute destruction passe par `ConfirmDialog` (ou `DeleteButton`),
  qui nomme ce qui disparaît. Une action impossible reste visible, inactive, avec sa raison
  (`verrou`) ; elle n'est absente que si elle n'a aucun sens dans l'état.
- **R3 — Pas de bouton dans une ligne de tableau.** Le titre de la ligne est un
  `DataTableCellLink` ; ses actions sont dans un seul menu « … » sans bordure ni fond en fin de
  ligne (`DataTableRowActions`) ; le détail d'un objet secondaire s'ouvre dans un tiroir.
- **R4 — Tout ce qu'on voit a une adresse.** Onglet, filtres, recherche, tri, page, tiroir
  ouvert : dans l'URL ; un lien collé rouvre la même vue. Les chemins contractuels ne changent pas
  (`/etudes/:id`, `/phasage/depot`, `/api/v1/auth/callback`) ; une adresse renommée garde une
  redirection.
- **R5 — Une fiche répond d'abord à « où en est-il ? ».** En tête : identité, état, fraîcheur, et
  un seul bloc « À traiter » dont chaque ligne mène où agir (absent s'il n'y a rien) ; le contenu
  vient ensuite.
- **R6 — Un signal, un endroit.** Une incohérence, un document produit, un total n'apparaissent
  qu'une fois par écran ; ailleurs, une mention courte qui y renvoie. Seule exception, le
  récapitulatif qui précède une confirmation et dit ce qu'elle va changer.
- **R7 — Les états par `StatusBadge`, du même ton partout** (liste, fiche, tiroir), le ton d'un
  état étant fixé en un seul point par objet : `neutral` pour ce qui est au repos ou clos sans
  suite (brouillon, annulé, abandonné, archivé), `info` pour ce qui est en cours (envoyé,
  signature en cours, analyse prête), `success` pour ce qui est abouti (signé, levée, appliquée,
  à jour), `warning` pour ce qui attend une action (incohérence ouverte, expiré, incomplète,
  périmée), `destructive` pour un échec ou un refus. Un état ordinaire (type actif, paramètre par
  défaut) n'a pas de badge. Un type ou une catégorie n'est pas un état : `Badge` `outline`. La
  couleur ne porte jamais seule le sens.
- **R8 — Un tableau ne montre d'emblée que ce qui sert à décider.** Cinq colonnes au plus, titre
  compris ; le reste dans « Colonnes » (préférences gardées par personne). Filtrer sur une donnée
  montre sa colonne. Pas de tableau dans une cellule : un détail riche va dans le tiroir.

**Saisie et retours**

- **R9 — Une saisie n'est jamais perdue sans qu'on l'ait voulu.** Un formulaire modifié retient
  la navigation (`useUnsavedChangesGuard` et `UnsavedChangesDialog`), la fermeture de l'onglet, le
  changement d'onglet de la page et la fermeture d'un tiroir ou d'un dialogue (Échap, voile,
  croix). Pendant un envoi, rien ne se ferme. Chaque garde a son test.
- **R10 — Un formulaire, un enregistrement, un retour.** Un formulaire de page se termine par une
  `SaveBar` (collante s'il est long) : un seul « Enregistrer » pour la section, jamais un par
  champ. Tout geste qui écrit annonce sa réussite ou son échec là où il a été fait. Un bouton dit
  ce qu'il fait vraiment : une simulation s'appelle « Vérifier ».
- **R11 — Désigner un objet par ce qu'on en connaît.** On choisit une étude, un intervenant, une
  balise par `SearchSelect` ou `Combobox` (numéro, titre, nom), jamais en tapant un identifiant.
  Un objet cité est un lien vers lui ; les personnes sont nommées ; un identifiant brut n'est
  qu'une donnée secondaire (« Colonnes », repli « Détails techniques »).
- **R12 — La langue du métier.** Les termes du lexique ci-dessous. Aucun code technique à lire ni
  à saisir (code d'action, chemin de champ, clé de donnée, code d'erreur) hors des écrans faits
  pour (JSON, détails techniques). Pas de description de page qui explique le fonctionnement
  interne : un titre suffit, une aide ponctuelle va dans un `Toggletip`. Rien qui renvoie au
  cahier des charges.
- **R13 — Chaque attente, chaque vide, chaque échec a son écran.** `QueryBoundary` (squelette,
  erreur avec « Réessayer », vide) ; un introuvable s'affiche une fois, avec un lien de retour ;
  un vide dit l'étape suivante, et un vide **filtré** se distingue d'un vide réel en proposant de
  retirer les filtres. Une zone qui dépend d'un service externe (HubSpot, Drive, ETIC Members)
  tombe seule, sous son propre bandeau, jamais la page entière.
- **R14 — Une tâche longue a sa place et son fil.** Une tâche en plusieurs étapes (génération,
  analyse) se fait sur une page ou un onglet dédiés, en étapes nommées, une action principale
  par étape ; le bouton final dit par son `verrou` ce qui manque encore. Le résultat s'affiche là
  où la tâche a été lancée, ou la page y ramène en le mettant en évidence.

**Mise en page**

- **R15 — Deux thèmes et 390 px, dès le premier écran.** Couleurs par jetons, jamais de valeur
  hexadécimale ni de `bg-white`. Un écran n'est fini qu'une fois vu en clair, en sombre et à
  390 px, sans débordement horizontal hors du cadre défilant d'un tableau. Le bureau d'abord : la
  structure ne change sur téléphone (`useIsMobile`) que si le bureau n'y perd rien.
- **R16 — Une information, une seule fois par page.** Un lien vers la transaction, un montant, un
  statut, un message d'erreur, un « Réessayer » : à un seul endroit ; si deux blocs en ont
  besoin, l'un le porte et l'autre y renvoie ou s'en passe. Relire chaque écran en cherchant les
  doublons : titre de section qui répète le libellé du champ, lien répété à chaque ligne, chiffre
  repris d'une carte à l'autre.
- **R17 — Le parcours d'abord.** Ce qui sert à décider est visible ; ce qui sert à vérifier est
  replié (`Disclosure`) ou dans le détail (tiroir, fiche) ; ce qui sert rarement est derrière
  « … ». Une liste ne montre que ce qui permet de choisir la ligne ; la fiche porte le reste.
- **R18 — Ne pas surcharger, ne pas passer à la ligne.** Une barre d'outils tient sur une ligne à
  1 280 px : au-delà de trois ou quatre filtres, les autres passent dans un bouton « Plus de
  filtres » qui affiche le nombre de filtres actifs (`filtresSecondaires` de `DataTableToolbar`).
  Un en-tête de
  section : titre à gauche, une ou deux actions à droite, au-delà « … ». Pas de libellé de bouton
  sur deux lignes ; sur téléphone, la barre se replie proprement.
- **R19 — L'espace et l'alignement.** `gap-6` entre les blocs d'une page, `gap-4` dans un bloc,
  `gap-2` entre éléments liés. Pas une colonne chargée à côté d'une colonne vide : deux colonnes
  seulement si la latérale a de quoi se remplir. Texte à gauche, nombres à droite dans un
  tableau ; actions de page ou de section en haut à droite ; boutons d'un formulaire ou d'un
  dialogue en bas à droite, l'action principale en dernier ; vides et attentes centrés. La
  hiérarchie passe par la taille et la graisse, pas la couleur : l'orange ne sert qu'à l'action
  principale et aux liens, les tons d'état qu'aux états. Dans une cellule de tableau, un lien
  autre que le titre de la ligne est un `LienCellule` : la couleur du texte, souligné au
  survol. Une colonne de liens orange se lirait avant le titre.
- **R20 — Moderne et sobre.** Une carte par bloc de sens, jamais de carte dans une carte ;
  surfaces neutres, coins, ombres et transitions de la bibliothèque, sans en ajouter. Des icônes
  `lucide-react` là seulement où elles aident à reconnaître (navigation, bouton à icône seule,
  états). Les nombres clés en grand (`StatTile`), l'aide en petit et atténuée, jamais d'italique
  ni de paragraphe d'explication.

### Page, onglet, tiroir, dialogue, repli

| Forme | Règle | Pas pour |
|---|---|---|
| **Page** | un objet qui a une identité et qu'on rejoint par un lien (liste, fiche), ou une tâche longue qui demande toute la largeur (R14) | — |
| **Onglet** | facettes d'un même objet consultées séparément ; cinq au plus, chacune à son adresse (R4) ; la saisie d'un onglet est gardée au changement d'onglet (R9) | découper un seul formulaire |
| **Tiroir** (`Sheet` à droite) | consulter ou modifier un objet **secondaire** sans quitter la liste ou la fiche ; formulaire moyen admis ; adressé par un paramètre d'URL | une tâche à étapes, un éditeur plein écran |
| **Dialogue** | une décision ou une saisie courte (six champs au plus) qui aboutit en un geste ; **jamais** ouvert depuis un autre dialogue (un tiroir peut ouvrir une confirmation) | un long formulaire, une liste à parcourir |
| **Repli** (`Disclosure`) | une information rare **dans** une page : suivi, détails techniques, historique | une action fréquente |

### Lexique

Un objet, un nom, partout ; la colonne de droite ne s'écrit pas.

| Terme retenu | À ne pas écrire |
|---|---|
| **Étude** ; **numéro d'étude** (2601) | « Identifiant » pour l'étude, `#id` |
| **Transaction HubSpot** ; lien « Ouvrir dans HubSpot » | « deal », « fiche transaction », « HubSpot » seul comme lien |
| **Synchroniser** ; « Synchronisée il y a… », « Jamais synchronisée » ; À jour, Périmée | « Resynchroniser depuis HubSpot », « resynchro » |
| **Incohérence** (ouverte, levée) ; **écart** (ce qui diffère entre HubSpot et ETIC Docs) | « incohérence non résolue » |
| **JSON d'étude** ; onglet « Aperçu » pour sa lecture | « Contenu de l'étude » |
| **Document** (généré ou importé) ; **fichier** pour ce qu'on téléverse | « Fichier » pour le document |
| **Statut** : Brouillon, Envoyé, Signé ; « Marquer comme envoyé », « Marquer comme signé » | « Passer à « X » » |
| **Envoyer en signature**, **Relancer les signataires**, **Annuler l'envoi en signature** ; « Signature en cours » | « En attente des signatures », « à signer » |
| **Exporter en PDF** ; **PDF signé** | « Réexporter » |
| **Type de document** ; **code** (le code affiché, « CE AV ») ; **libellé** ; **famille** ; **type de référence** | « type » seul dans un titre |
| **Template** (le fichier Google Docs ou Slides d'un type) | « modèle », « Associé », « Rattaché » |
| **Balise** ; **clé** ; **donnée** ; **provenance** ; **format** | « source » à l'écran |
| **Retirer** (un lien, une balise d'un type) / **Supprimer** (détruire l'objet) | l'un pour l'autre |
| **Avenant** ; **document d'origine** ; « Faire un avenant » | « + » seul, « Faire un {type} » |
| **Analyse** d'un document déposé (phasage technique, PC, CE, BC) ; **résultat de l'analyse** ; « Déposer un document » | « phasage » pour tout document déposé, « aperçu » |
| **Compléter le contexte** → « Relancer l'analyse » | « Préciser à Claude », « Compléter par un contexte » |
| **Vérifier** ; **aperçu** (de la génération) ; **Générer** ; **Nouveau document** | « Vérifier avant de générer », « document produit » |
| **Corriger** (phases, livrables, éléments client) | deux noms pour le même geste |
| **Intervenant** ; **client** (le contact) ; **type de client** (particulier, entreprise) | « Client » pour le type de client |
| **JEH** ; **montant total sans frais** ; **frais de gestion** ; **éco-participation** ; **montant total** | un montant sans dire lequel fait foi |
| **Livrable** ; **élément à fournir par le client** | « éléments client », « L1 » sans nom |
| **Paramètres** ; **par défaut** ; « Rétablir la valeur par défaut » | « valeur usuelle », « réglage » |
| **Correspondance HubSpot** ; **Analyse IA** (sous-page des paramètres) | « Prompts IA » seul |
| **Journal** ; **événement** ; **acteur** ; **cible** ; **Date** | « Journal d'audit » dans le menu, « append-only », « Horodatage » |
| **Erreurs** ; **occurrence** ; « Marquer traitée » | « Journal des erreurs » dans le menu |
| **Super administrateur** | « superadmin » |
| **Annuler** (abandonner une saisie) | « Revenir », « Revenir à la saisie » |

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
