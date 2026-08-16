# Carte HubSpot ETIC Docs

Projet développeur HubSpot (app privée + UI Extension React) affichant la carte **ETIC Docs** sur
la fiche **Transaction**.

Références : `CAHIER_DES_CHARGES.md` §6.1 et §7 (périmètre), §4.3 (identité), §12 (charte),
§14.1 (risque) ; `ARCHITECTURE.md` §5.2, §7 et §9.

---

## ⚠ À FAIRE EN TOUT PREMIER — vérification du plan HubSpot (risque 14.1)

**Ne commencez pas par uploader le projet. Commencez par cette vérification.** Elle conditionne
la faisabilité même de la carte, pas seulement son emplacement.

Ce que dit le cahier (§6.1, risque 14.1) : l'abonnement de l'association est **HubSpot Pro**, et
la disponibilité des UI Extensions React **et de l'emplacement barre latérale** doit être
vérifiée en début de projet.

Ce que dit la documentation HubSpot consultée le **15 août 2026** — et qui élargit le risque :

| Constat | Source | Conséquence |
|---|---|---|
| Depuis le 14 novembre 2024, « **tous les clients de niveau entreprise** peuvent construire et utiliser des app cards privées, quel que soit leur hub ». Le niveau **Professional n'est mentionné comme éligible dans aucune publication ultérieure** consultée. | Changelog HubSpot « App Cards for Private Apps Now Available Across All Enterprise Tiers » | Le risque n'est **pas** « la barre latérale sera peut-être indisponible » mais **« la construction d'app cards en app privée est peut-être indisponible sur Pro tout court »**. |
| Les **CRM cards classiques (legacy)** sont **supprimées le 31 octobre 2026**. | Changelog « Deprecating Support for Classic/Legacy CRM Cards » + Spring 2026 Spotlight | **Le plan de repli « CRM card classique » du cahier §6.1 n'est plus viable** : il expire dans moins de trois mois. Seul le repli « onglet en colonne centrale » reste valable. |
| L'installation et l'usage d'app cards (celles fournies par des applications) sont disponibles « sur tous les produits et plans ». | Base de connaissances « Installer et gérer les app cards » | **À ne pas confondre** : *utiliser* une app card ≠ *construire* une app card privée. C'est la seconde qui nous concerne. |

### Procédure de vérification (30 minutes, à faire avant tout développement)

1. Dans le portail ETIC : **Paramètres → Compte et facturation** — relever le **hub** et le
   **niveau exact** de chaque abonnement (Sales Hub Pro, Marketing Hub Pro…).
2. Dans **Paramètres → Intégrations → Applications privées**, vérifier la présence d'une entrée
   permettant de créer une application via les **projets développeur** (et non uniquement une
   app privée « à jeton »).
3. Test décisif : dérouler la section « Installation » ci-dessous jusqu'à `hs project upload`
   sur le portail réel. Un plan insuffisant fait échouer l'upload ou empêche la carte
   d'apparaître dans la bibliothèque de cartes.
4. Sur une fiche Transaction : **Personnaliser** → onglet visé → **+** → bibliothèque de cartes →
   filtre **App**. La carte doit y apparaître, **et être posable dans la colonne visée**.
5. Si un doute subsiste, ouvrir un ticket au support HubSpot en citant le portail et la question
   exacte : *« notre abonnement permet-il de construire des app cards (UI extensions) dans une
   app privée via les projets développeur, et à l'emplacement `crm.record.sidebar` ? »*.
   **Consigner la réponse** — c'est elle qui clôt le risque 14.1, pas une supposition.

### Plan de repli — comment basculer

| Situation constatée | Action |
|---|---|
| Barre latérale indisponible, app cards disponibles | Repli documenté ci-dessous : `crm.record.tab`. |
| App cards privées indisponibles sur Pro | **Le repli du cahier est caduc** (CRM cards classiques supprimées le 31/10/2026). Remonter la décision : montée de plan, ou accès aux documents par l'admin web seule. **Le backend n'est pas impacté** dans les deux cas. |

**Bascule vers l'onglet en colonne centrale — une seule ligne à changer :**

```jsonc
// src/app/cards/etic-docs-card-hsmeta.json
"location": "crm.record.sidebar"   →   "location": "crm.record.tab"
```

puis `hs project upload`. **Aucune ligne de code React ne change, et le backend n'est pas
touché.** Ce n'est pas une promesse : c'est garanti par la structure du code, et la garantie est
expliquée dans `src/app/cards/extension.ts` — les deux emplacements exposent le même `context`
(`CrmContext`) et les mêmes `actions` (`CrmHostActions & UiePlatformActions`) ; ils ne diffèrent
que par les **composants de données CRM** (`CrmPropertyList`, `CrmAssociationTable`, `CrmReport`…),
réservés à la colonne centrale et que **la carte n'utilise pas** (elle n'emploie que des
composants standard, comme l'impose CHA-02).

> **Conséquence à retenir** : introduire un jour un composant `Crm*` dans cette carte
> casserait le plan de repli **et** la charte CHA-02 d'un même geste.

---

## Structure du projet

```
hubspot-card/
  hsproject.json                        # nom, srcDir, platformVersion
  src/app/
    app-hsmeta.json                     # app privée : scopes (lecture seule) + permittedUrls
    cards/
      etic-docs-card-hsmeta.json        # définition de la carte : emplacement, objet, entrypoint
      EticDocsCard.tsx                  # point d'entrée : états, aiguillage, 3 sections
      extension.ts                      # types d'extension + garantie du plan de repli
      config.ts                         # URLs et constantes — SEUL endroit à modifier par env.
      format.ts                         # mise en forme (dates, statuts, provenance)
      api/
        types.ts                        # contrat attendu de /api/v1/carte/* (miroir de l'OpenAPI)
        client.ts                       # SEUL appelant de hubspot.fetch()
      hooks/
        useCarte.ts                     # chargement, resynchronisation, liage
      components/
        SectionCarte.tsx                # enveloppe de section + emplacement d'actions (Lot 2)
        EnTeteCarte.tsx                 # fraîcheur + HUB-04 + HUB-05
        ListeDocuments.tsx              # table partagée HUB-01 / HUB-02
        EtatLiageRequis.tsx             # popup SSO (AUTH-05)
        erreurs.tsx                     # tous les messages d'erreur, en un seul endroit
      sections/
        SectionDocumentsEtude.tsx       # HUB-01
        SectionTresorerie.tsx           # HUB-02
        SectionIntervenants.tsx         # HUB-03
      package.json, tsconfig.json, eslint.config.js, .prettierrc.json
```

Cette arborescence suit le gabarit officiel `private-app-get-started-template` de
[HubSpot/hubspot-project-components](https://github.com/HubSpot/hubspot-project-components) pour
la version de plateforme **2026.03** : `hsproject.json` à la racine, dossier `src/app`
obligatoire, `app-hsmeta.json` au niveau de l'app, cartes dans `src/app/cards/` avec un
`package.json` par dossier de cartes et un fichier `*-hsmeta.json` par carte.

### Pourquoi `platformVersion: "2026.03"`

Version datée courante, publiée le 30 mars 2026, avec un cycle de support de 18 mois et deux
versions majeures par an (mars et septembre). La version **2025.1 est en fin de support depuis le
1er août 2026** (les builds échouent). `2026.09-beta` existe dans le dépôt de composants HubSpot
mais reste en bêta : elle n'est pas retenue pour un socle de production.

---

## Périmètre fonctionnel livré

| Exigence | Où |
|---|---|
| **HUB-01** Documents d'étude — type, statut, lien Drive | `sections/SectionDocumentsEtude.tsx` |
| **HUB-02** Gestion trésorerie — FA/FI/FS, statut, liens, **aucune génération** (§6.5) | `sections/SectionTresorerie.tsx` |
| **HUB-03** Gestion intervenants — bloc Personnes du JSON, lien fiche contact | `sections/SectionIntervenants.tsx` |
| **HUB-04** « Rafraîchir la synchro » + fraîcheur (date **et** provenance) | `components/EnTeteCarte.tsx` |
| **HUB-05** « Ouvrir l'admin » → `docs.etic-insa.com/etudes/{id}` | `components/EnTeteCarte.tsx`, `config.ts` |
| **HUB-06** Transaction sans étude → état vide explicite | `EticDocsCard.tsx` |
| **MET-14** Nom de transaction non conforme (`invalid_deal_name`) | `components/erreurs.tsx` |
| **MET-15** Écart de numéro (`study_number_mismatch`), sans renumérotation | `components/erreurs.tsx`, `EticDocsCard.tsx` |
| **AUTH-05** Popup SSO de liage (`account_link_required`) | `components/EtatLiageRequis.tsx` |
| **AUTH-06** Masquage cosmétique des actions d'écriture | `hooks/useCarte.ts` (`peutEcrire`) |
| **NFR-06** État dégradé lisible, jamais d'écran vide | `components/erreurs.tsx` |
| **AUTH-03** Tous les appels via `hubspot.fetch()` | `api/client.ts` — **seul** module réseau |
| **CHA-02** Uniquement des composants du SDK | toute la carte : aucun CSS, aucune balise HTML |

**Emplacements d'actions du Lot 2 (§7.1)** : chaque section reçoit un prop `actions` rendu dans
un `ButtonRow` sous son titre (`components/SectionCarte.tsx`). Ajouter une action du Lot 2 revient
à passer un nœud supplémentaire — aucune refonte, aucun changement de structure. Les points
d'insertion portent des `TODO(Lot 2 — §7.3)`, repérables par `grep`.

### Charte graphique (CHA-01 / CHA-02)

Le SDK UI Extensions impose ses propres couleurs, espacements et typographie : une extension ne
peut ni charger de CSS ni styler ses composants. L'accent orange `#FF7A59` de **CHA-01** ne
s'applique donc **pas** ici et n'apparaît nulle part dans ce dossier — c'est exactement ce que
prévoit **CHA-02** (« la charte s'applique dans les limites permises par le SDK »). La sobriété
demandée se traduit par le choix des composants : `Tile`, `Table`, `StatusTag`, `EmptyState`,
`ErrorState`, `Alert`.

---

## Scopes de l'app privée (INT-02, NFR-03 — moindre privilège)

Déclarés dans `src/app/app-hsmeta.json`, **tous en lecture seule** :

| Scope | Pourquoi il est nécessaire au Lot 1 |
|---|---|
| `oauth` | Scope de base, ajouté par défaut à toute application HubSpot. |
| `crm.objects.deals.read` | Lecture de la **transaction** : `dealname` (dont dérive le numéro d'étude, MET-13) et propriétés reprises dans le JSON d'étude (INT-01). |
| `crm.objects.contacts.read` | Lecture des **contacts** associés : intervenants et clients du bloc Personnes (HUB-03, MET-11) et destinataires par rôle (§5.2). |
| `crm.objects.companies.read` | Lecture de l'**entreprise** associée, requise par le contexte d'étude agrégé (GEN-01). |

**Aucun scope d'écriture** n'est demandé : ETIC Docs ne modifie rien dans HubSpot au Lot 1.
**Aucun scope non utilisé** n'est déclaré — c'est le critère d'acceptation d'INT-02.

Deux points à valider à la première installation :

- **Associations et libellés d'association (§5.2)** : la documentation des scopes HubSpot
  consultée **ne liste aucun scope `crm.associations.read` dédié** ; l'accès aux associations
  passe par les scopes de lecture des objets concernés. Les trois scopes ci-dessus devraient
  donc suffire à lire les associations transaction ↔ contacts et leurs libellés.
  **À confirmer** au premier appel réel du backend : si l'API renvoie `MISSING_SCOPES`, ajouter
  le scope indiqué par l'erreur **et mettre à jour `INTEGRATIONS.md` dans le même commit**.
- **`crm.schemas.deals.read`** n'est **pas** demandé : il ne sert qu'à lire la *définition* des
  propriétés, dont le Lot 1 n'a pas besoin. À n'ajouter que si un besoin réel apparaît.

### `permittedUrls` — indispensable au fonctionnement

`hubspot.fetch()` refuse (403) toute URL absente de `permittedUrls.fetch`. Les entrées sont
traitées comme des **préfixes** ; les jokers ne sont pas supportés et `localhost` est interdit.

```json
"permittedUrls": {
  "fetch":  ["https://docs.etic-insa.com/api/v1/carte/"],
  "iframe": ["https://docs.etic-insa.com/api/v1/auth/", "https://admin.etic-insa.com/"],
  "img":    []
}
```

`iframe` est requis par la popup SSO d'AUTH-05 (`openIframeModal`). Le domaine ETIC Members
(`admin.etic-insa.com`) y est déclaré **par prudence**, la documentation HubSpot ne précisant pas
si la vérification porte aussi sur les redirections. **À confirmer** au premier test de liage.

> Ces URL doivent rester **strictement cohérentes** avec `src/app/cards/config.ts`. Toute
> modification de l'une impose la modification de l'autre **dans le même commit**.

---

## Installation et déploiement

### 1. Installer le CLI HubSpot

```bash
npm install -g @hubspot/cli@latest      # version utilisée pour valider ce projet : 8.13.0
hs --version
```

### 2. Authentifier le compte

```bash
hs account auth
```

Ouvre le navigateur, demande de choisir le portail ETIC et enregistre un `hubspot.config.yml`.
Ce fichier contient une **clé d'accès personnelle** : il est déjà couvert par le `.gitignore` de
ce dossier et **ne doit jamais être commité**.

### 3. Installer les dépendances de l'extension

```bash
cd hubspot-card/src/app/cards
npm install
```

### 4. Développement local

```bash
cd hubspot-card
hs project dev
```

Sert la carte depuis le poste local dans le portail (compte de test de développeur recommandé).
Le backend appelé reste celui de `config.ts` : `hubspot.fetch()` interdit `localhost`, donc le
développement contre un backend local suppose un tunnel HTTPS public déclaré dans
`permittedUrls.fetch`.

### 5. Contrôles avant upload

```bash
cd hubspot-card/src/app/cards
npx tsc --noEmit          # types
npx eslint .              # lint
npx prettier --check .    # format

cd hubspot-card
hs project lint           # linter officiel HubSpot (config récupérée depuis HubSpot)
hs project validate       # validation de schéma — nécessite un compte authentifié
```

### 6. Uploader et déployer

```bash
cd hubspot-card
hs project upload
hs project deploy
```

### 7. Poser la carte sur la fiche Transaction

Un upload **ne fait pas apparaître la carte** : elle doit être ajoutée à la vue.

1. Ouvrir une fiche Transaction → **Personnaliser**.
2. Choisir la vue/onglet visé, puis **+**.
3. Dans la bibliothèque de cartes, filtrer par **App** et sélectionner **ETIC Docs**.
4. La placer dans la **colonne de droite** (emplacement souhaité) — ou dans la colonne centrale
   si le repli s'applique.
5. Enregistrer. La carte apparaît alors sur **toutes** les transactions de cette vue.

---

## Actions humaines requises côté portail HubSpot

À réaliser par un administrateur du portail — **aucune ne peut être faite depuis le dépôt**.

| # | Action | Pourquoi |
|---|---|---|
| 1 | **Vérifier le plan** (procédure en tête de ce document) et consigner la réponse. | Risque 14.1 — bloquant. |
| 2 | Authentifier le CLI sur le portail ETIC (`hs account auth`). | Upload du projet. |
| 3 | Après `hs project upload`, relever le **secret client de l'app privée** dans la fiche de l'application et le placer dans `HUBSPOT_APP_SECRET` côté backend. | **AUTH-03 / NFR-01** — c'est ce secret qui valide la signature v3 des requêtes de la carte. Sans lui, le backend rejette tout. |
| 4 | Relever le **jeton d'accès de l'app privée** → `HUBSPOT_PRIVATE_APP_TOKEN`. | INT-01 — lecture CRM par le backend. |
| 5 | Confirmer l'URL publique réelle de l'API et l'aligner sur `config.ts` **et** `permittedUrls.fetch`. | Sinon `hubspot.fetch()` renvoie 403. |
| 6 | Vérifier les **libellés d'association** du portail (§5.2) : `signataire` (= Client), `intervenant`, `signataire_decideur` (= Signataire), `payeur`. | ⚠ Noms internes trompeurs ; une confusion enverrait les documents contractuels au mauvais contact. |
| 7 | Vérifier la **convention de nommage** des transactions existantes (4 chiffres en tête). | Risque 14.7, MET-14 — une transaction non conforme est refusée. |
| 8 | Poser la carte dans les vues de transaction (étape 7 ci-dessus). | La carte n'apparaît pas d'elle-même. |
| 9 | Vérifier le format du lien de fiche contact généré (`/contacts/{portalId}/record/0-1/{id}`). | HUB-03 — HubSpot a fait évoluer ce format. |

Les secrets (#3, #4) sont fournis **par variables d'environnement** au backend et ne doivent
jamais être écrits dans ce dossier : une UI Extension est du code public côté navigateur.
La carte ne détient **aucune clé d'API** — c'est tout l'intérêt de `hubspot.fetch()`.

---

## Vérifications exécutées sur ce projet

| Contrôle | Résultat |
|---|---|
| `npx tsc --noEmit` | ✅ aucune erreur |
| `npx eslint .` | ✅ aucune erreur |
| `npx prettier --check .` | ✅ conforme |
| `hs project lint` (CLI 8.13.0, config officielle 2026.03) | ✅ `No linting issues found` |
| Parsing du projet par `@hubspot/project-parsing-lib` | ✅ app `etic_docs_app` (`APPLICATION`) + carte `etic_docs_carte_transaction` (`CARD`) reconnues, aucun `*-hsmeta.json` ignoré |
| `hs project validate` / `hs project upload` | ⛔ **impossible hors portail** — nécessitent un compte authentifié |

### Ce qui n'a pas pu être vérifié sans portail

La **validation de schéma** des fichiers `*-hsmeta.json` télécharge ses schémas depuis l'API
HubSpot et exige un `accountId` : elle est structurellement impossible hors ligne. Restent donc
à confirmer au premier upload : l'exactitude des noms de scopes, la casse acceptée pour
`objectTypes` (`"DEALS"`), et le rendu réel de la carte.

### Note sur l'outillage HubSpot

`hs project lint` (CLI 8.13.0) exige `jiti ≥ 2.6.1` et `typescript-eslint ≥ 8.46.4`. Sa
vérification de version lit la **plage déclarée** dans `package.json` et la rejette si sa borne
basse est inférieure au minimum : `"^8"` est refusé, `"^8.46.4"` accepté. **Le gabarit officiel
de HubSpot déclare `"^8"` et ne passe donc pas son propre linter** ; ce projet déclare `^8.46.4`
et ajoute `jiti`.

---

## Contrat avec le backend

Tous les appels passent par `hubspot.fetch()` vers `/api/v1/carte/*` (`ARCHITECTURE.md` §7) :

| Appel | Route |
|---|---|
| Contexte de l'étude | `GET /api/v1/carte/contexte?hubspot_deal_id=` |
| Documents référencés | `GET /api/v1/carte/documents?hubspot_deal_id=` |
| Resynchronisation (HUB-04) | `POST /api/v1/carte/resynchroniser` |
| Liage de compte (AUTH-05) | `POST /api/v1/carte/liaison` |

HubSpot relaie ces requêtes depuis ses serveurs, y appose la **signature v3**
(`X-HubSpot-Signature-v3`, `X-HubSpot-Request-Timestamp`) et l'identité de l'utilisateur
(`userId`, `userEmail`, `portalId`, `appId` en paramètres de requête). Le backend **vérifie la
signature avant tout traitement métier** (AUTH-03, NFR-01) et n'accorde jamais de confiance à ce
que la carte déclare d'elle-même.

Limites imposées par HubSpot à `hubspot.fetch()`, à connaître côté backend : 20 requêtes
simultanées par app et par compte (au-delà : 429), délai par défaut 15 s (maximum 120 s),
1 Mo par requête **et** par réponse, une nouvelle tentative automatique sur 5xx.

`src/app/cards/api/types.ts` est le **miroir côté carte** du contrat ; la source de vérité reste
l'OpenAPI généré par FastAPI. Tous les champs y sont lus **défensivement** : un champ absent
dégrade l'affichage, il ne casse jamais le rendu (NFR-06).

## Points ouverts assumés (non tranchés — §15)

Ils sont marqués par des `TODO` repérables par `grep` et **aucune décision n'a été prise à leur
place** :

- **§15.2** — contenu des sections « Gestion trésorerie » et « Gestion intervenants » au-delà de
  l'affichage minimal : affichage seul, sans indicateur ajouté.
- **§15.4** — comportement en cas de refus ou d'échec du liage de compte : la carte affiche un
  message explicite et permet de relancer le liage ; elle ne choisit ni le blocage total ni la
  lecture minimale.
