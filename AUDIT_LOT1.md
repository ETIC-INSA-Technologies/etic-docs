# Audit du Lot 1 — écarts constatés et travaux à mener

**Date de l'audit** : 2026-09-06 · **Révision auditée** : `8361a34` (branche `main`, arbre propre)
**Suites données** : 2026-09-12 — l'ensemble des chantiers est traité, hors actions humaines et de
configuration explicitement signalées (M13, déclaration de l'application dans ETIC Members). Chaque
section porte son état ; les constats d'origine sont **conservés**, conformément à la règle 1 du
mode d'emploi.
**Méthode** : six revues par domaine d'exigences (authentification, règles métier, intégrations,
administration, carte HubSpot, transverses), croisées avec le dépôt frère ETIC Members, plus
l'exécution réelle des suites de tests et des contrôles de CI.

---

## 1. Mode d'emploi

Ce fichier est la **feuille de route de finition du Lot 1**. Il ne remplace ni
`CAHIER_DES_CHARGES.md` (qui fait foi sur les exigences et leurs critères d'acceptation) ni
`ARCHITECTURE.md` (qui fait foi sur les décisions techniques) : il recense ce qui **manque** entre
les deux et le code livré.

Pour chaque chantier :

- **Exigences** — les identifiants du cahier concernés, à relire avant d'écrire du code ;
- **Constat** — ce qui a été observé, avec `fichier:ligne` ;
- **Correction attendue** — la direction retenue, pas une implémentation imposée ;
- **Critère de sortie** — ce qui doit être vrai pour fermer le chantier, tests compris.

Règles de travail :

1. **Revérifier le constat avant d'agir.** Les numéros de ligne datent de la révision auditée et
   dériveront. Si un constat ne se reproduit plus, le noter ici plutôt que de le supprimer
   silencieusement.
2. **Ne pas élargir le périmètre.** Un chantier ferme un écart ; les refontes d'opportunité se
   discutent séparément.
3. **Un chantier n'est pas fini sans son test.** Les critères de sortie exigent une couverture
   parce que l'audit a montré que des suites vertes peuvent coexister avec des fonctionnalités
   inopérantes (cf. §2).
4. **Convention de stub inchangée** : un point réellement en attente d'arbitrage répond `501`,
   porte un marqueur `TODO(Lot 1|2, …)` et **cite la question `§15` qui le justifie**. Un stub sans
   question ouverte est un écart, pas une décision.
5. **Aucun code d'exigence dans l'UI.** Les identifiants `ADM-xx` / `MET-xx` / `NFR-xx` et les
   renvois au cahier ne sortent jamais dans un texte affiché à l'utilisateur — admin comme carte.
   Ils restent dans le code, les commentaires et cette documentation.

Commandes de vérification (aucun venv n'est versionné ; en créer un jetable hors du dépôt) :

```bash
# Backend, depuis backend/
python -m pytest -q            # 298 tests au moment de l'audit
ruff check app tests
ruff format --check .

# Frontend, depuis frontend/
npm test && npm run typecheck && npm run lint
PYTHON=<interpréteur du backend> npm run gen:api && git diff --exit-code   # contrat d'API

# Carte, depuis hubspot-card/src/app/cards/
npm run lint && npm run typecheck
```

---

## 2. État vérifié à la date de l'audit

| Contrôle | Résultat à l'audit (2026-09-06) | Après travaux (2026-09-12) |
|---|---|---|
| `pytest` backend | **298 passés** | **455 passés** |
| `ruff check` / `ruff format --check` | propres (92 fichiers) | propres (105 fichiers) |
| `vitest` frontend | **41 passés** (5 fichiers) | **63 passés** (10 fichiers) |
| `tsc -b` frontend / `tsc --noEmit` carte | propres | propres |
| `oxlint` / `eslint` + `prettier` (carte) | propre | propres |
| `npm run gen:api` + `git diff` | contrat d'API **à jour** | régénéré et stable |
| `npm audit --audit-level=high` | 0 vulnérabilité | 0 vulnérabilité |
| `pip-audit --strict` | **échec (exit 1)** — voir M10 | **passe** (arbre résolu figé) |

**Avertissement de lecture (à l'audit).** Ces suites vertes ne validaient que les composants pris
isolément. Elles ne couvraient ni la jonction carte ↔ API (§B1), ni le client Drive (§M5), ni la
résolution des droits de la carte (§B2). Trois des six actions sensibles de NFR-04 avaient des
constantes d'audit testées **sans site d'appel en production**, ce qui donnait l'illusion d'une
couverture complète.

**État au 2026-09-12.** Les trois angles morts sont couverts : `tests/test_contrat_carte.py` tient
la jonction carte ↔ API, `tests/test_drive.py` exerce le client Drive contre un service Google
simulé, et `test_nfr04_les_six_actions_sensibles_sont_journalisees_depuis_leur_endpoint` déclenche
les six actions **par HTTP**, doublé d'un test qui refuse toute constante d'action sans site d'appel
applicatif. Le seul contrôle qui reste hors de portée d'une suite est l'exercice des **migrations**
(la suite crée le schéma par `create_all` sur SQLite) : les `CHECK`, l'unicité, les index DATA-02 et
les `REVOKE` de NFR-04 ne sont validés qu'en recette, sur PostgreSQL.

## 3. Verdict

**Verdict d'origine (2026-09-06) : le Lot 1 n'est pas acceptable en l'état.** Le scénario de
recette bout-en-bout du cahier §13.2 ne passait qu'à l'étape 4 sur 6.

**Verdict au 2026-09-12 : les dix chantiers bloquants sont traités.** Les six étapes du scénario
sont couvertes **par des tests automatisés** ; leur validation définitive reste une **recette sur le
portail et le Drive réels**, qu'aucune suite ne remplace.

| Étape §13.2 | État | Où c'est vérifié |
|---|---|---|
| 1 · Rapprochement ou liage du compte HubSpot | **couverte** (B4, B5) | `test_auth_carte_liaison.py` — flux complet **sans cookie** sur la requête signée |
| 2 · « Rafraîchir la synchro » et fraîcheur à jour | **couverte** (B1, B2, B8) | `test_resynchronisation.py` — depuis l'admin **et** depuis une requête signée |
| 3 · Import d'un PDF, visible explorateur + carte + Drive | **couverte** (B9) | `test_import_document.py` — dossier Drive, explorateur, section de la carte |
| 4 · Un `read` consulte sans pouvoir écrire | **couverte** | `test_auth_admin.py` + tests d'écran (masquage page par page) |
| 5 · Journal contenant liage, resynchro et import | **couverte** (B10) | `test_audit.py` — les six actions déclenchées par HTTP |
| 6 · État dégradé explicite si HubSpot indisponible | **couverte** (M6) | un test d'indisponibilité **par service**, au client et à l'endpoint |

**Ce qui reste, et qui n'est pas du code** : la recette sur le portail HubSpot et le Drive réels
(§13.2 joué de bout en bout), le compte rendu de restauration exigé par DEP-03 (M13), et la
déclaration de l'application `eticdocs` et de ses permissions dans ETIC Members (§6, premier point)
— sans quoi l'introspection renverra toujours `permissions: []`.

Le socle est solide : voir §9, à préserver pendant les corrections.

---

## 4. Chantiers bloquants

### B1 — Le contrat de la carte ne correspond pas à l'API

**État au 2026-09-12 — traité.** `api/types.ts` décrit désormais ce que l'API sert :
`json_etude.fraicheur` (`sync_at` / `sync_source`), `json_etude.payload.personnes.intervenants`,
et les trois listes `contractuels` / `tresorerie` / `autres` — `estTresorerie` a disparu.
`CarteContexteOut` porte `permissions` (B2) et `ecart_numero` (M4). Garde-fou :
`backend/tests/test_contrat_carte.py` échoue si un champ lu par la carte quitte l'OpenAPI, et les
tests de `/carte/documents` assertent `nom_fichier`, `statut`, `lien_drive` et `etude_numero`.
`DocumentCarte.type_libelle` n'a pas été réintroduit : le référentiel des types n'est pas servi
(B7), la carte affiche donc le **code** du type plutôt qu'un libellé inventé.

**Exigences** : HUB-01, HUB-02, HUB-03, HUB-04, MET-08, MET-15.

**Constat.** `hubspot-card/src/app/cards/api/types.ts` décrit une API qui n'existe pas. Il porte
d'ailleurs son propre aveu ligne 13 (`TODO(Lot 1) : aligner ces types avec l'OpenAPI réel`).

| Attendu par la carte | Servi par le backend |
|---|---|
| `contexte.fraicheur.{updated_at, source}` (`api/types.ts:38-44,78`) | `json_etude.fraicheur.{sync_at, sync_source, age_secondes, perimee}` (`backend/app/schemas/etude.py:47-58`) |
| `contexte.permissions` (`api/types.ts:84`) | jamais émis (`backend/app/schemas/carte.py:16-30`) |
| `contexte.intervenants` (`api/types.ts:85`) | `json_etude.payload.personnes.intervenants[]` (`backend/app/schemas/etude_json/v1.py:217-234`) |
| `contexte.ecart_numero` (`api/types.ts:87`) | jamais émis |
| `Paginated<DocumentCarte>.items` (`api/client.ts:183-186`) | `{contractuels, tresorerie, autres, total}` (`backend/app/schemas/carte.py:33-48`) |
| `DocumentCarte.{nom, famille, type_libelle}` (`api/types.ts:99-103`) | `DocumentOut.nom_fichier`, pas de `famille` ni `type_libelle` (`backend/app/schemas/document.py:13-39`) |
| `ResultatResynchronisation.fraicheur` (`api/types.ts:118-120`) | `EtudeJsonOut` (`backend/app/api/v1/carte.py:116`) |

Effet en production : trois sections vides, en-tête « jamais synchronisé — provenance inconnue »,
bannière d'écart de numéro (MET-15) inatteignable. Le diagnostic du `hubspot-card/README.md` qui
attribue l'écran vide au seul `HUBSPOT_APP_SECRET` manquant est donc incomplet.

**Correction attendue.** Aligner les deux côtés **dans un même commit**, en privilégiant le
serveur comme source de vérité : consommer `contractuels` + `autres` (HUB-01) et `tresorerie`
(HUB-02) — le classement par famille est déjà fait côté serveur (`backend/app/api/v1/carte.py:100-109`),
donc supprimer `estTresorerie` (`EticDocsCard.tsx:50-52`) — lire `json_etude.fraicheur.sync_at` /
`sync_source` (HUB-04) et `json_etude.payload.personnes.intervenants` (HUB-03), et enrichir
`CarteContexteOut` de `permissions` (cf. B2) et `ecart_numero` (cf. M4). Le mieux est de dériver
les types de la carte de l'OpenAPI comme le fait déjà le front admin, plutôt que de les maintenir à
la main.

**Critère de sortie.** Un test de contrat échoue si un champ consommé par la carte disparaît de
l'OpenAPI. Les tests backend de `/carte/documents` assertent `lien_drive`, `statut` et le nom de
fichier réels, pas seulement la répartition par famille.

---

### B2 — Les droits de la carte ne sont jamais résolus

**État au 2026-09-12 — traité.** ETIC Members a livré `GET /api/ext/v1/authz/permissions`
(commit `1778aa6` du dépôt frère) : `resoudre_droits_carte` l'appelle avec les seuls en-têtes
d'application, la branche « jeton utilisateur » a disparu, et `status` arrête un compte
`disabled` (`account_disabled`) ou `alumni` (`account_alumni`). Aucun `TODO` orphelin ne reste.

**Exigences** : AUTH-06, HUB-04.

**Constat.** `backend/app/auth/deps.py:215-240` — `resoudre_droits_carte()` retourne
`frozenset(), False` en dur dès qu'aucun jeton utilisateur n'est disponible, ce qui est toujours le
cas pour une requête de carte. Conséquence : tout membre lié a zéro droit, et
`POST /carte/resynchroniser` répond `403` même à un `manage` (`backend/app/api/v1/carte.py:125`).
Côté carte, `peutEcrire` dépend de `contexte.permissions` (`hooks/useCarte.ts:180-183`), champ
jamais servi : le bouton n'est jamais rendu.

Le constat écrit dans le `TODO` est **factuellement exact** — vérification faite dans ETIC Members,
`/me` et `/me/permissions` exigent tous deux un Bearer utilisateur
(`etic_members/backend/app/api/ext/me.py:45,84`), et l'annuaire ne sert pas de permissions. Mais
AUTH-06 est une exigence Lot 1 qu'aucune question `§15` ne couvre : l'arbitrage manquant doit être
obtenu, pas subi.

**Correction attendue.** Trancher le mécanisme avec ETIC Members — soit mémoriser le jeton
utilisateur obtenu au liage SSO puis l'introspecter (le chemin nominal est déjà écrit,
`deps.py:235-239`), soit obtenir un endpoint app-credentials du type `permissions?member_id=`.
Ne coder aucun repli permissif. Si l'arbitrage ne peut être obtenu, ouvrir une question `§15` dans
le cahier plutôt que de laisser un `TODO` orphelin.

**Critère de sortie.** Un `manage` lié déclenche la resynchronisation depuis la carte ; un `read`
lié reçoit `403` et ne voit pas le bouton ; les deux cas sont testés.

---

### B3 — La lecture de la carte n'est gardée par aucune permission

**État au 2026-09-12 — traité, avec B2.** `/carte/contexte` et `/carte/documents` exigent
`eticdocs.read` ; le test qui entérinait le contraire asserte le `403`.

**Exigences** : AUTH-02 (« un utilisateur sans droit ETIC Docs n'accède à aucune donnée »).

**Constat.** `backend/app/api/v1/carte.py:70` et `:87` — `/carte/contexte` et `/carte/documents`
ne dépendent que de `get_principal_carte`, qui vérifie l'**identité** (signature + liaison) mais
jamais les droits. Un membre ETIC Members sans aucune permission ETIC Docs lit donc toutes les
études et tous les documents référencés. Le test `backend/tests/test_carte.py:207-226` entérine ce
comportement (« la carte lit mais n'écrit pas ») au lieu de le refuser.

**Correction attendue.** Exiger `PERMISSION_READ` sur les deux routes de lecture. À faire
**conjointement avec B2**, faute de quoi la carte devient inaccessible à tout le monde.

**Critère de sortie.** Un principal de carte sans permission reçoit `403` sur `/contexte` et
`/documents` ; le test existant est corrigé pour asserter le refus.

---

### B4 — Le liage de compte ne peut pas aboutir en production

**État au 2026-09-12 — traité.** `POST /carte/liaison` (session + signature) est remplacé par
`POST /carte/liaison/demarrer`, **signé et sans cookie**, qui rend un lien portant un jeton à
usage unique (15 min, `auth/liage_carte.py`). `/auth/login?liage=…` dépose l'identité HubSpot
dans la session ; `/auth/callback` la consomme et écrit la liaison, là où le membre vient d'être
authentifié, puis rend une page de retour au lieu de rediriger vers l'admin. Le commentaire
trompeur de `useCarte.ts` est corrigé. Un test reproduit le flux complet **sans cookie sur la
requête signée**, plus l'usage unique, le conflit d'association et le jeton forgé.
`X-Frame-Options` n'est plus un sujet : le liage s'ouvre dans un onglet, jamais en iframe, et
`permittedUrls.iframe` est vide.

**Exigences** : AUTH-05.

**Constat.** `backend/app/api/v1/carte.py:140-155` exige simultanément une session satellite
(`get_principal`, donc un cookie) **et** une signature HubSpot. Or `hubspot.fetch()` est relayé par
les serveurs HubSpot et ne transporte aucun cookie du navigateur
(`hubspot-card/src/app/cards/api/client.ts:205-207`) : la route répond `401` par construction. Le
test `backend/tests/test_auth_carte_liaison.py:264-288` ne passe que parce que `AUTH_MODE=mock`
fabrique la session depuis un en-tête.

Le commentaire `hubspot-card/src/app/cards/hooks/useCarte.ts:156-160` (« le backend a persisté la
liaison pendant le callback SSO ») est faux : `backend/app/api/v1/auth.py:80-98` n'écrit aucune
liaison.

**Correction attendue.** Corréler la popup SSO et la requête signée par un identifiant à usage
unique — état de liage créé à l'ouverture de la popup, consommé par la requête signée — plutôt que
par un cookie qui ne peut pas voyager. Corriger le commentaire trompeur dans le même commit.

**Critère de sortie.** Un test reproduit le flux complet **sans cookie de session** et vérifie que
la liaison est persistée, puis que la requête signée suivante est attribuée au membre sans nouvelle
interaction. À vérifier également : `X-Frame-Options: DENY` et `frame-ancestors 'none'`
(`backend/app/main.py:144-152`) sont posés sur toutes les réponses alors que la carte ouvre
`/api/v1/auth/login` en `openIframeModal` (`hubspot-card/src/app/cards/config.ts:39`).

---

### B5 — Noms des paramètres d'identité HubSpot divergents

**État au 2026-09-12 — traité.** L'identité est lue dans les seuls paramètres que **HubSpot
ajoute lui-même** (`userId`, `portalId`, `userEmail`), et **uniquement** dans la query string :
ni en-tête, ni corps JSON — le corps est rédigé par la carte, donc une valeur qu'elle choisit
elle-même. Test dédié : une identité posée dans le corps d'une requête parfaitement signée est
rejetée.

**Exigences** : AUTH-03, AUTH-04.

**Constat.** Le backend attend `hubspot_user_id` / `hubspot_portal_id` / `hubspot_user_email`
(`backend/app/auth/hubspot_signature.py:191-193`, marqué `TODO(Lot 1 — AUTH-03)` ligne 199) ; la
carte n'envoie que `hubspot_deal_id` (`hubspot-card/src/app/cards/api/client.ts:63-80,173-187`) et
le SDK HubSpot nomme ses métadonnées de proxy `userId` / `userEmail` / `portalId`. En l'état,
**toute** requête de carte se solde par `401 identite_hubspot_absente`.

**Correction attendue.** Lever le `TODO` contre la documentation HubSpot en vigueur et aligner les
deux côtés dans le même commit.

**Sécurité, à traiter en même temps.** `backend/app/auth/hubspot_signature.py:196-231` lit
`hubspot_user_id` depuis la query string ou le corps JSON. Être couvert par la signature empêche
l'altération **en transit**, pas la fabrication par le code de la carte : un utilisateur pourrait
faire signer un `hubspot_user_id` arbitraire et usurper la liaison d'un autre membre. N'accepter que
la valeur injectée par le proxy HubSpot, et documenter pourquoi elle n'est pas falsifiable — la
docstring actuelle (`:205-209`) sous-entend une garantie qu'elle n'apporte pas.

**Critère de sortie.** Une requête portant une identité fournie par le client et non par le proxy
est rejetée, avec un test dédié.

---

### B6 — GEN-01 : le contexte d'étude agrégé n'est pas écrit

**État au 2026-09-12 — traité.** `contexte_etude.agreger()` assemble les cinq sources de GEN-01 :
transaction, contacts **avec leur rôle métier**, entreprise, JSON d'étude et officiers d'annuaire
(AUTH-07). La traduction des libellés d'association passe exclusivement par
`roles_hubspot.role_metier_connu` — un contact portant deux libellés connus apparaît une fois par
rôle, un libellé hors périmètre est conservé avec `role_metier: null` plutôt que masqué. Les deux
sources externes sont indépendantes : une panne de l'une nomme son service dans
`sources_indisponibles` et laisse l'autre servir, sans jamais inventer de valeur par défaut.
Couverture : `tests/test_contexte_etude.py`, dont un test d'indisponibilité **par source** et un
test prouvant qu'aucun nom interne HubSpot ne ressort du contrat.

**Exigences** : GEN-01, AUTH-07 (exposition des trois identités d'annuaire).

**Constat.** `backend/app/services/contexte_etude.py:42-64` répond `501` ; endpoint
`backend/app/api/v1/etudes.py:131-135`. Le marqueur `TODO(Lot 1 — GEN-01)` **ne cite aucune
question `§15`** — et pour cause, il n'y en a aucune. Le cahier classe GEN-01 en Lot 1 (§13.1) avec
un critère d'acceptation explicite. Toutes les briques amont existent et sont testées :
`HubSpotClient.transaction/contacts_associes/entreprise_associee`
(`backend/app/integrations/hubspot.py:137,156,192`), `AnnuaireClient.officiers()`
(`backend/app/integrations/annuaire.py:145-176`), `etudes_json.obtenir`, `roles_hubspot`. Seul
l'assemblage manque. C'est aussi ce qui prive AUTH-07 de toute exposition.

**Correction attendue.** Implémenter `agreger()` contre `backend/app/schemas/contexte.py` (déjà
définitif). Traduire les libellés d'association **exclusivement** via
`roles_hubspot.role_metier_connu` (MET-03). Alimenter `sources_indisponibles` sur `IntegrationError`
plutôt que d'inventer une valeur par défaut (NFR-06).

**Critère de sortie.** Pour une étude de test, le service retourne un contexte complet et typé,
couvert par des tests ; un test par source externe indisponible vérifie le mode dégradé.

---

### B7 — ADM-03 : le référentiel des types est stubbé, lecture comprise

**État au 2026-09-12 — traité.** Les six fonctions sont réelles : lecture (avec
`actifs_seulement` pour les écrans de saisie), création, modification partielle, désactivation
**logique**, lecture et remplacement intégral des balises. Toute écriture est journalisée
(`type.modification`, avec `details.operation`). Aucune route `DELETE` n'existe, et un test le
vérifie. Côté admin, l'écran porte le CRUD complet — formulaire de création/modification,
association et détachement d'un template Drive, édition des balises — et le `StubNotice` mensonger
a disparu, ainsi que les deux messages faux de `services/` et `api/v1/`. Le code est normalisé
(`ce ` → `CE`) : l'unicité étant sensible à la casse, deux graphies auraient créé deux types que
l'explorateur aurait filtrés à vide. Couverture : `tests/test_types_document.py` (20 cas) et
`frontend/src/pages/TypesDocumentPage.test.tsx`.

**Exigences** : ADM-03, MET-04, MET-05, NFR-04.

**Constat.** `backend/app/services/types_document.py:43-100` — les six fonctions lèvent `501`, y
compris `lister`, `obtenir` et `lister_balises`. Aucune question `§15` ne couvre ADM-03, et §8.3 ne
renvoie au Lot 2 que la **sémantique d'exécution** des balises, pas leur administration. Les six
types existent pourtant en base (`backend/alembic/versions/0002_seed_types_document.py:35-84`).

Conséquences en cascade : les critères de MET-04 (« visibles dans l'admin ») et MET-05 (« propriété
modifiable dans l'admin ») sont inatteignables ; le filtre « type » de l'explorateur est inutilisable
(M2) ; l'action sensible « modification du référentiel » de NFR-04 n'existe pas (B10).

**Aggravant — deux messages faux.** `backend/app/services/types_document.py:38-39` affirme « le
référentiel est consultable, mais pas modifiable » ; `backend/app/api/v1/types_document.py:8-9`
affirme « c'est son administration qui n'est pas livrée » ; et
`frontend/src/pages/TypesDocumentPage.tsx:53-57` affiche à l'écran « La consultation du référentiel
fonctionne », juste au-dessus de l'encart d'erreur qui la contredit. Un stub ne doit pas mentir sur
son état.

**Correction attendue.** Livrer d'abord les trois routes de **lecture** — aucun arbitrage ne les
bloque — puis le CRUD avec désactivation **logique** (`actif=False`, jamais de `DELETE`) et
journalisation `type.modification`. Corriger les trois messages dans le même commit.

**Critère de sortie.** Les six types sont listés dans l'admin ; création, modification et
désactivation fonctionnent et sont journalisées ; aucune route de suppression n'existe.

---

### B8 — MET-09 : livrer le minimum tranché de la resynchronisation

**État au 2026-09-12 — traité.** `etudes_json.resynchroniser()` lit la transaction et ses
associations (INT-01), reconstruit le **bloc Personnes** depuis les libellés d'association (MET-03)
et met `sync_at` / `sync_source="hubspot"` à jour (MET-08), en journalisant
`json.resynchronisation` (NFR-04). Phases, livrables, éléments client, synthèse, dates et taux sont
**préservés tels quels** : ce sont des données saisies, et les écraser ferait perdre un devis à
chaque synchronisation. Un renommage de transaction répond `409 study_number_mismatch` **sans
renuméroter** (MET-15) ; un `dealname` non conforme répond `400 invalid_deal_name` (MET-14). Ordre
des opérations : lecture externe **d'abord**, écriture ensuite — une indisponibilité de HubSpot
sort en `502` sans écriture partielle ni entrée d'audit. Le `TODO(Lot 1, §15.5)` subsiste, réduit à
ce qui reste réellement ouvert : la destination des autres propriétés de transaction (montant,
date de clôture, étape), lues et tracées dans l'audit pour que l'arbitrage se fasse sur des données
observées. Couverture : `tests/test_resynchronisation.py`.

**Exigences** : MET-09, MET-08, HUB-04, INT-01, NFR-04, ADM-05.

**Constat.** `backend/app/services/etudes_json.py:180-210` répond `501` en s'adossant à §15.5. Or
§15.5 ne laisse ouverte que la **répartition champ par champ** ; le cahier en fixe déjà le
minimum : « A minima : bloc Personnes, données de transaction et numéro d'étude (dérivé du
`dealname`, MET-13) synchronisés ; phases, livrables et synthèse saisis ». La docstring du stub
énumère elle-même ce périmètre comme « déjà acquis ». Bloquer l'opération entière est donc un
sur-blocage : il fait tomber HUB-04, la moitié « synchronisation » de MET-08, le critère d'INT-01,
l'action d'audit `json.resynchronisation` et l'étape 2 du scénario de recette.

Corollaire : `HubSpotClient` n'a **aucun consommateur en production** — ni ici, ni dans GEN-01 (B6).

**Correction attendue.** Implémenter la synchronisation sur le seul périmètre tranché : bloc
Personnes, données de transaction, contrôle du numéro par `numero_etude.verifier_numero_inchange`
**sans renumérotation** (MET-15). Laisser intacts phases, livrables et synthèse. Mettre à jour
`sync_at` / `sync_source="hubspot"` et journaliser `json.resynchronisation`. Conserver un
`TODO(Lot 1, §15.5)` pour l'affinage champ par champ restant, dont la portée est alors réduite à ce
qui est réellement ouvert.

**Critère de sortie.** Un test bout-en-bout depuis une transaction HubSpot simulée (respx) vérifie
que les données synchronisées et la fraîcheur sont à jour, que les champs saisis sont préservés et
que l'entrée d'audit est produite. Un test d'indisponibilité HubSpot vérifie l'absence d'écriture
partielle.

---

### B9 — ADM-02 : livrer le chemin complet de l'import

**État au 2026-09-12 — traité.** `documents.importer()` dépose le fichier **en flux** dans
`Etudes/ETUDE <numéro>` — dossier créé s'il n'existe pas (INT-03) —, insère la ligne `documents`
(INT-04 : aucun contenu binaire en base) et journalise `document.import`. Tout ce qui peut refuser
l'import (étude, type, type désactivé, nom de fichier) est vérifié **avant** le dépôt Drive ; si
l'insertion échoue après le dépôt, la transaction est annulée et l'identifiant du fichier orphelin
est journalisé pour être retrouvable. Le nom de fichier est réduit à son nom de base : il ne décide
pas de l'emplacement du dépôt. Côté admin, la modale porte un formulaire réel (étude par **numéro**,
type actif, fichier). Le statut, seul point ouvert de §15.3, est **paramétrable**
(`documents.statut_import_defaut`, semé par `seeds/seed.py`) avec repli sur le statut initial de la
machine à états — paramétrable plutôt que bloquant, et un paramètre hors domaine ne bloque pas
l'import. Couverture : `tests/test_import_document.py` et `frontend/src/pages/DocumentsPage.test.tsx`.

**Exigences** : ADM-02, INT-03, INT-07, HUB-01, HUB-02, NFR-04.

**Constat.** `backend/app/services/documents.py:175-192` lève `501` avant tout traitement, en
s'adossant à §15.3. Or §15.3 ne porte que sur le **statut** attribué aux documents importés — et le
schéma d'entrée expose déjà un `statut` optionnel (`backend/app/api/v1/documents.py:88`). Le reste
de l'exigence (dépôt Drive + référencement en base + apparition dans l'explorateur et la carte) est
tranché et non livré, alors que `DriveClient.televerser_dans_etude` existe
(`backend/app/integrations/drive.py:204-209`). Côté UI, la modale ne contient aucun formulaire
(`frontend/src/pages/DocumentsPage.tsx:216-228`) et `useImporterDocument`
(`frontend/src/hooks/useDocuments.ts:35`) n'est appelé nulle part.

**Correction attendue.** Livrer le chemin complet : téléversement dans
`ETIC Docs/Etudes/ETUDE <numéro>` avec création du dossier si absent (INT-03), insertion de la ligne
`documents`, audit `document.import`, formulaire côté admin. Le statut par défaut reste le point
ouvert de §15.3 : le rendre paramétrable plutôt que bloquant.

**Critère de sortie.** L'étape 3 du scénario de recette §13.2 passe : le fichier apparaît dans le
bon dossier Drive, dans l'explorateur et dans la section adéquate de la carte, avec un lien
fonctionnel.

---

### B10 — NFR-04 : trois des six actions sensibles ne sont jamais journalisées

**État au 2026-09-12 — traité, mécaniquement par B7/B8/B9.** Deux tests ferment le piège de
couverture : l'un déclenche les **six** actions depuis leurs endpoints réels et vérifie que chaque
entrée désigne son acteur et sa cible ; l'autre échoue si une constante `ACTION_*` n'a **aucun site
d'appel applicatif** — exactement le défaut qui rendait la suite verte pendant que la moitié de
NFR-04 n'existait pas. `auth/liaison.py` n'a plus son propre littéral `"compte.liage"` : il importe
la constante du vocabulaire.

**Réserve d'exploitation maintenue** : l'immutabilité en base reste conditionnée à l'existence du
rôle `eticdocs_app`, et la suite de tests n'exerce pas les migrations. À vérifier en recette.

**Exigences** : NFR-04.

**Constat.** Remontée endpoint → appel d'audit :

| Action exigée (§11.2) | Journalisée ? | Chemin |
|---|---|---|
| Import de document | **NON** | stub, `backend/app/services/documents.py:186` (B9) |
| Édition du JSON d'étude | OUI (`json.edition`) | `backend/app/services/etudes_json.py:155` |
| Resynchronisation | **NON** | stub, `backend/app/services/etudes_json.py:204` (B8) |
| Modification du référentiel des types | **NON** | stub, `backend/app/services/types_document.py:43-100` (B7) |
| Liage de compte | OUI (`compte.liage`) | `backend/app/auth/liaison.py:99` |
| Changement de statut d'un document | OUI (`document.statut`) | `backend/app/services/documents.py:146` |

**Piège de couverture.** Les constantes `ACTION_DOCUMENT_IMPORT`, `ACTION_JSON_RESYNCHRONISATION` et
`ACTION_TYPE_MODIFICATION` (`backend/app/services/audit.py:54-58`) n'ont aucun site d'appel en
production, mais sont utilisées comme étiquettes dans `backend/tests/test_audit.py:170,251,288`. Une
lecture rapide des tests laisse croire que les six actions sont couvertes.

**Correction attendue.** Ce chantier se ferme mécaniquement avec B7, B8 et B9. Ajouter en fin de
parcours un test qui vérifie que **chacune des six actions** produit une entrée depuis son endpoint
réel, et non depuis un appel direct au service d'audit.

**Critère de sortie.** Les six actions produisent une entrée exacte (horodatage, acteur, action,
cible) déclenchée par un appel HTTP.

**Réserve d'exploitation à ne pas perdre.** L'immutabilité en base
(`REVOKE UPDATE, DELETE, TRUNCATE`, `backend/alembic/versions/0001_initial.py:76-101`) est
conditionnée à l'existence du rôle `eticdocs_app` ; à défaut, la migration émet un avertissement et
poursuit. Un déploiement peut donc réussir sans que NFR-04 soit garanti au niveau base. À vérifier
en recette, ou à automatiser.

---

## 5. Chantiers majeurs

### M1 — Pagination de l'explorateur inopérante (ADM-01)

`frontend/src/pages/DocumentsPage.tsx:77-85` — `majFiltre` supprime `offset` **inconditionnellement**
(ligne 83), alors qu'elle est aussi l'unique callback de la pagination (ligne 211). Cliquer
« Suivant » réécrit l'URL sans `offset` : l'explorateur reste bloqué page 1, visible dès 26
documents. `EtudesPage.tsx:174` et `AuditPage.tsx:85` portent la garde correcte, absente ici.
**Correction** : `if (cle !== "offset") suivant.delete("offset");` + test de non-régression sur le
clic « Suivant ».
**Traité au 2026-09-12** — garde posée, et deux tests la tiennent : « Suivant » émet bien
`offset=25`, et un changement de filtre ramène en première page.

### M2 — Filtre « type » inutilisable et erreur silencieuse (ADM-01)

`frontend/src/pages/DocumentsPage.tsx:129-144` — le `select` n'est peuplé que par
`useTypesDocument()`, qui échoue en `501` (B7). Un lien profond `?type=CE` reste actif côté requête
alors que le `select` s'affiche vide : l'utilisateur croit le filtre réinitialisé. `types.error`
n'est ni affiché ni signalé (ligne 75), contrairement au commentaire lignes 73-74 qui annonce un
repli en saisie libre **inexistant dans le code**.
**Correction** : lever B7 ; d'ici là, afficher l'état dégradé et soit implémenter le repli annoncé,
soit retirer le commentaire.
**Traité au 2026-09-12** — B7 est levé, le `select` est donc peuplé. Le repli annoncé **existe
désormais** : quand le référentiel est indisponible, le champ devient une saisie libre du code,
conserve la valeur du lien profond et le dit en microcopie. Testé.

### M3 — Retour vers la page demandée perdu après le SSO (AUTH-01, HUB-05)

`backend/app/api/v1/auth.py:68` stocke `sso_suivant` **déjà absolutisé** (`base + suivant`), puis la
ligne 96 le repasse dans `_destination_apres_connexion`, qui exige un `/` initial (lignes 47-48) :
la fonction retourne `ADMIN_BASE_URL` nu. Un utilisateur arrivant sur `/etudes/42` depuis la carte
est reconnecté sur la racine, ce qui neutralise le mécanisme soigné côté front
(`ProtectedRoute.tsx:136-140`). Aucun test ne couvre un callback réussi avec `suivant`.
**Correction** : rediriger vers la destination telle quelle, repli sur la base si absente ; test de
bout en bout.
**Traité au 2026-09-12** — la validation reste à l'entrée (`_chemin_de_retour`), la session mémorise
un chemin **relatif**, et le callback l'absolutise. Deux tests couvrent un callback réussi avec
`suivant` et le refus d'une URL absolue.

### M4 — MET-15 : l'écart de numéro n'est signalé nulle part

**État au 2026-09-12 — traité.** `GET /carte/contexte` relit le `dealname` dans HubSpot et sert
`ecart_numero` (`numero_en_base` / `numero_derive` — clé alignée sur `details` de
`study_number_mismatch`, la carte lisait `numero_base`). Le contrôle est **non levant** : HubSpot
indisponible ou nom non conforme ⇒ aucun écart affirmé, incident journalisé, lecture préservée
(NFR-06). L'écart détecté est journalisé, jamais corrigé.

Trois défauts cumulés : `etudes.controler_coherence_numero`
(`backend/app/services/etudes.py:106-112`) n'a **aucun appelant applicatif** ; `CarteContexteOut` ne
porte pas `ecart_numero` (cf. B1) ; et les clés divergent — le backend émet `numero_en_base`
(`backend/app/services/numero_etude.py:151`), la carte lit `numero_base`
(`hubspot-card/src/app/cards/components/erreurs.tsx:67`). L'écart n'est pas non plus journalisé.
**Correction** : exposer `ecart_numero`, l'alimenter depuis le `dealname`, aligner la clé,
journaliser, tester.

### M5 — Aucun test du client Drive (INT-03, INT-05, NFR-06)

`backend/app/integrations/drive.py` (391 lignes) n'est couvert par aucun test.
**Correction** : couvrir la création automatique du dossier `ETUDE <numéro>` puis sa mise en cache,
le rejet d'un numéro non conforme, la présence de `q` / `corpora` / `driveId` /
`supportsAllDrives`, et la traduction d'une `HttpError` en `IntegrationError(service="drive")`.
**Traité au 2026-09-12** — `tests/test_drive.py` (23 cas) exerce le **vrai** client contre un
service Google simulé au niveau de l'objet `service` (`tests/faux_drive.py`) : `googleapiclient` ne
passe pas par `httpx`, donc `respx` ne le voit pas. Tous les points listés sont couverts, plus
l'échappement des apostrophes dans `q` et le refus d'une configuration illisible.

### M6 — NFR-06 : indisponibilité non simulée pour deux services sur trois

Seul ETIC Members est réellement couvert
(`backend/tests/test_auth_carte_liaison.py:303-340`). Pour HubSpot, le seul test de panne porte sur
un service fictif `"essai"` (`backend/tests/test_integrations.py:29,191`) ; pour le Drive, rien.
**Correction** : un test d'indisponibilité par service, au niveau du client et — une fois B6/B8/B9
livrés — au niveau de l'endpoint (`502 external_service_unavailable`, aucune écriture, aucun audit).
**Traité au 2026-09-12** — au **client** : HubSpot et annuaire dans `test_integrations.py`, Drive
dans `test_drive.py`. À l'**endpoint** : resynchronisation (HubSpot indisponible ⇒ `502`, JSON
inchangé, aucun audit), import (Drive indisponible ⇒ `502`, rien en base), contexte d'étude (source
nommée dans `sources_indisponibles`, lecture préservée).

### M7 — `IntegrationError` sans handler global

`backend/app/core/errors.py:290-357` n'installe des handlers que pour `AppError`,
`RequestValidationError`, `StarletteHTTPException` et `Exception`. La traduction en `502` dépend de
chaque appelant, et un seul la fait (`backend/app/auth/liaison.py:186`). Sans filet, les appels
branchés par B6/B8/B9 sortiront en `500`.
**Correction** : handler `IntegrationError` déléguant à `traduire_en_app_error`
(`backend/app/integrations/base.py:88`), plus un test.
**Traité au 2026-09-12** — handler posé dans `main.py` (et non dans `core/errors.py` : `core` ne
dépend pas de `integrations`, l'inverse ferait un cycle), testé sur une route réelle dont l'appel
externe échoue. Tout appel sortant ajouté plus tard sort en `502` sans que personne y pense.

### M8 — Drive : exceptions Google non traduites

`backend/app/integrations/drive.py:360-379` n'intercepte que `HttpError`, `TimeoutError` et
`OSError`. `httplib2.ServerNotFoundError` (échec DNS) et
`google.auth.exceptions.TransportError` / `RefreshError` (clé de service invalide, horloge décalée)
ne dérivent d'aucune des trois et remonteraient en `500`. Par ailleurs les `json.loads` des lignes
350 et 358 ne sont pas protégés : un `GOOGLE_SERVICE_ACCOUNT_JSON` malformé lève `JSONDecodeError`
au lieu de l'`IntegrationError("configuration_invalide")` prévue juste à côté.
**Correction** : élargir les captures ; envelopper les deux `json.loads`.
**Traité au 2026-09-12** — `httplib2.HttpLib2Error` et `google.auth.exceptions.GoogleAuthError`
(donc `ServerNotFoundError`, `TransportError`, `RefreshError`) sont traduits ; les deux `json.loads`
passent par `_charger_json`, qui rend `configuration_invalide` sans jamais citer le contenu — il
porte une clé privée. Quatre cas de panne de transport et quatre de configuration sont testés.

### M9 — La CI ignore entièrement la carte HubSpot (DEP-02)

**État au 2026-09-12 — traité.** Le `hashFiles` visait `hubspot-card/package-lock.json` ; le
lockfile est à `hubspot-card/src/app/cards/`. La condition a disparu, et un job dédié
(`3 bis · Carte HubSpot`) exécute `npm ci`, `lint`, `typecheck` et `format:check`.

`.github/workflows/ci.yml:178` conditionne l'étape à
`hashFiles('hubspot-card/package-lock.json')`, alors que le lockfile versionné est à
`hubspot-card/src/app/cards/package-lock.json` : la condition est **toujours fausse** et l'étape est
silencieusement sautée. Par ailleurs `hubspot-card/src/app/cards/package.json` définit `lint` et
`typecheck` qu'aucun job n'appelle. Le critère de DEP-02 n'est donc pas rempli pour le troisième
composant du dépôt.
**Correction** : corriger le chemin du `hashFiles` et ajouter `npm ci && npm run lint && npm run
typecheck` sur `hubspot-card/src/app/cards`.

### M10 — `pip-audit --strict` échoue à chaque commit (DEP-02)

Vérifié en reproduisant le job : `pip-audit --strict` sort en **exit 1** avec
`etic-docs-backend: Dependency not found on PyPI and could not be audited`, y compris en
installation éditable comme en CI. `--skip-editable` ne suffit pas : `--strict` échoue aussi sur
toute dépendance ignorée (`distribution marked as editable`). Le job 3 est donc rouge en permanence,
ce qui, sous DEP-02, bloque toute livraison.
**Correction** : auditer l'arbre de dépendances sans le paquet local (par exemple en visant le
projet plutôt que l'environnement), ou renoncer à `--strict` en assumant explicitement le
compromis en commentaire. Ne pas se contenter de masquer l'échec.
**Traité au 2026-09-12** — le job fige l'arbre résolu avec `pip freeze --exclude-editable` puis
l'audite avec `pip-audit --strict --requirement`. Les dépendances transitives restent couvertes,
`--strict` reste posé, et seul le paquet du dépôt — qui n'a aucun avis de sécurité à recevoir — est
hors périmètre. Vérifié : sortie 0, « No known vulnerabilities found ».

### M11 — `docker-compose.yml` et l'entrypoint du front ne parlent pas la même langue (DEP-01)

`docker-compose.yml:204-208` fournit `VITE_API_BASE_URL` et `ADMIN_BASE_URL` ;
`frontend/docker-entrypoint.sh:24-25` lit `API_BASE_URL` et `APP_ENV`. Donc `ADMIN_BASE_URL` est
**exigée** (`:?`) par un service qui l'ignore, `VITE_API_BASE_URL` est inopérante, et `APP_ENV`
n'atteint jamais la SPA. Le défaut est signalé en commentaire à trois endroits mais non corrigé — une
incohérence documentée reste une incohérence, et DEP-01 exige une procédure *reproductible*.
**Correction** : `API_BASE_URL: ${VITE_API_BASE_URL-}` et `APP_ENV: ${APP_ENV:-prod}` ; retirer
`ADMIN_BASE_URL` du service `frontend` ; refléter le nom retenu dans `.env.example`.
**Traité au 2026-09-12** — les trois corrections sont appliquées, et `.env.example` explique
pourquoi les deux noms diffèrent (l'image est construite une fois et configurée à l'exécution :
aucune variable `VITE_*` n'y survit au build) au lieu de signaler l'incohérence.

### M12 — Procédure d'effacement RGPD exécutable au tiers (NFR-05)

`DATABASE.md:312` prescrit quatre étapes. L'API n'expose **aucune** route de suppression (inventaire
des 28 routes) : les étapes « supprimer la liaison de compte » et « traiter les fichiers Drive et
leurs références » ne peuvent se faire que par SQL direct et console Drive, ce qui contredit la
dernière phrase de la procédure (« Toute exécution de la procédure est journalisée »).
**Correction** : livrer les endpoints de suppression correspondants, journalisés — ou réécrire la
procédure pour dire ce qui est réellement fait, par qui, avec quel outil, et acter que ces étapes ne
sont pas journalisées.
**Traité au 2026-09-12 — seconde branche retenue.** `DATABASE.md` §10 porte désormais un tableau
étape par étape indiquant l'outil et si l'étape laisse une trace : l'étape 1 passe par l'API et est
journalisée, les étapes 2 et 3 sont des actes d'administration hors application et le disent.
Ouvrir des routes de suppression aurait exposé, pour un besoin qu'aucun code du Lot 1 n'appelle, une
surface qui finit toujours par être appelée ; la question de l'outillage se rouvrira avec §15.9
(rétention et archivage).

### M13 — DEP-03 : le compte rendu de restauration est un gabarit vide

`README.md:570-585`. Le dispositif et les procédures sont documentés (`README.md:437-568`), mais le
livrable exigé par le critère d'acceptation — le compte rendu d'un test de restauration réel — n'existe
pas.
**Correction** : exécuter la restauration en recette et consigner le compte rendu. Action humaine,
pas de code.
**Non traité — action humaine.** `README.md` porte maintenant un encadré « État : non exécuté à ce
jour » au-dessus du gabarit : un tableau vide ne doit pas pouvoir se lire comme un résultat. C'est
le seul chantier de cette feuille de route qu'aucune modification du dépôt ne peut fermer.

### M14 — MET-01/MET-02 : un doublon produirait un `500`

`grep IntegrityError` ne renvoie rien dans `backend/app` : une violation de `uq_etudes_numero` ou
`uq_etudes_hubspot_deal_id` remonterait en `internal_error` au lieu du `409` explicite, alors que
`backend/app/core/errors.py:115-119` définit déjà `conflict()`. Non déclenchable aujourd'hui (la
création est stubbée), mais le sera dès la livraison de §15.6.
**Correction** : intercepter `IntegrityError` au bord de l'écriture, la traduire en conflit citant la
valeur fautive, tester l'insertion en doublon.
**Traité au 2026-09-12** — `core/db.py::conflit_si_doublon` traduit la violation en `409` citant la
valeur fautive et, quand le SGBD la nomme, la contrainte — sans jamais laisser fuir de SQL. Posé au
bord des écritures du référentiel (ADM-03) et de l'import ; `tests/test_integrite.py` couvre les
doublons d'étude (MET-01, MET-02) que §15.6 rendra déclenchables.

### M15 — ADM-04 : aucun paramètre créable depuis l'écran

`frontend/src/pages/ParametresPage.tsx:204-236` ne rend que les clés existantes, et aucune n'est
semée (`backend/seeds/seed.py`, migrations sans insert `parametres`). Sur une base fraîche, la page
affiche « Aucun paramètre enregistré » et le critère (« modifier au moins un paramètre persisté »)
n'est démontrable que par un `PUT` hors interface. Le backend est, lui, réel et testé.
**Correction** : formulaire de création de clé, ou semer au moins un paramètre par défaut.
**Traité au 2026-09-12 — seconde branche retenue.** `seeds/seed.py` sème
`documents.statut_import_defaut`, le seul paramètre dont le socle dépend (§15.3) : le critère
d'ADM-04 est démontrable depuis l'écran, sur une base neuve. Le seed reste *create-only* — une
valeur réglée par un administrateur n'est jamais réécrite par un redéploiement. L'édition depuis
l'écran est couverte par `frontend/src/pages/ParametresPage.test.tsx`.

### M16 — `test_stubs.py` ne garantit pas ce qu'il annonce

`backend/tests/test_stubs.py:169-185` vérifie que cinq fichiers **nommément listés** contiennent la
chaîne `TODO(Lot 1`. Il n'énumère pas les endpoints `501` : un nouveau stub ajouté ailleurs passerait
sans marqueur, alors que la docstring affirme le contraire. La liste `STUBS_ADMIN` est elle aussi
manuelle.
**Correction** : dériver l'inventaire des stubs de l'OpenAPI (routes déclarant `501`) ou du code
(`grep not_implemented`), puis exiger un marqueur pour chacun.
**Traité au 2026-09-12** — l'inventaire est **dérivé du code** par analyse AST (tout appel à
`not_implemented` dans `services/`, docstrings et imports exclus). Trois tests en découlent :
l'ensemble des modules porteurs d'un stub doit être exactement celui déclaré dans `STUBS_ADMIN`,
chaque stub doit porter un marqueur `TODO(Lot 1` **citant une question §15**, et aucun code
d'exigence ne doit transiter dans l'enveloppe d'un stub.

### M17 — NFR-02 : le refus de démarrage n'est couvert par aucun test

`backend/app/core/config.py:229-321` collecte tous les problèmes et refuse de démarrer avec un
message explicite, mais seul `AUTH_MODE` est testé (`backend/tests/test_sante.py:53-73`).
**Correction** : test paramétré (secret vidé, laissé à `CHANGEME_*`, `APP_ENV=staging`) asserant la
levée et la présence du nom de la variable dans le message.
**Traité au 2026-09-12** — `tests/test_configuration_demarrage.py` part d'une configuration de
production **valide** (garde-fou du fichier : sans elle, les autres cas passeraient pour de
mauvaises raisons) et en casse une pièce à la fois : secret absent, placeholder, secret trop court,
SQLite hors dev, CORS vide / local / en clair, admin en clair, contournement d'authentification.
Chaque cas vérifie que le message **nomme la variable**, et un test vérifie qu'il ne cite aucun
secret.

### M18 — NFR-08 : le format de log et le masquage des secrets ne sont pas testés

`backend/app/core/logging.py:107-143` n'est couvert par aucun test.
**Correction** : formater un `LogRecord` porteur d'un `extra` sensible, `json.loads` la sortie,
asserter `correlation_id`, `level`, `source` et le masquage. Corriger au passage l'asymétrie du
masquage : `logging.py:107-111` ne masque que les clés de premier niveau, là où
`services/audit.py:124-164` est récursif.
**Traité au 2026-09-12** — le masquage descend désormais dans les structures imbriquées (profondeur
bornée), et `tests/test_logging.py` couvre le format, le `correlation_id`, le masquage par nom de
clé, le masquage imbriqué, un `extra` non sérialisable et la trace qui reste côté serveur.

### M19 — Couverture front insuffisante sur les critères audités

Aucun test ne couvre le masquage des actions d'écriture pour un `read` page par page, la pagination
(M1 aurait été détecté), l'édition d'un paramètre, ni l'éditeur JSON en lecture seule et le rendu
d'un rejet `json_schema_invalid`.

**Traité au 2026-09-12.** Quatre fichiers d'écran (`DocumentsPage`, `ParametresPage`,
`EtudeDetailPage`, `TypesDocumentPage`) montent la page dans son environnement réel — QueryClient,
contexte d'authentification, data router — et simulent l'API au niveau de `fetch`, jamais en
remplaçant un hook : ce sont le vrai client HTTP et les vraies formes de réponse qui sont traversés.
Les quatre points listés sont couverts, plus la création et la désactivation d'un type, l'absence de
toute suppression, et l'analyse de la saisie des balises. Le front passe de 41 à 63 tests.

---

## 6. Points mineurs et dette documentaire

**État au 2026-09-12** : tous traités **sauf** le premier (déclaration de l'application côté ETIC
Members — action hors dépôt) et le dernier de la liste des couvertures manquantes (exercice des
migrations, qui demande PostgreSQL). Le traitement est indiqué après chaque point.

- **Prérequis d'exploitation** : l'application `eticdocs` et les permissions `eticdocs.read` /
  `eticdocs.manage` ne sont déclarées **nulle part** dans ETIC Members. Sans elles, l'introspection
  renverra toujours `permissions: []` et l'admin sera en `403` systématique. → **Non traité :
  action de configuration hors dépôt**, à faire dans l'admin ETIC Members.
- **`.env.example`** livrait un `CORS_ORIGINS` contenant `http://localhost:5173`, rejeté quand
  `APP_ENV=prod`, sans que le quickstart le signale. → **Traité** : avertissement explicite au-dessus
  de la valeur.
- **17 renvois vers un chemin inexistant** `docs/ETIC Members/…` (répertoire réel :
  `docs/etic-members/`), dont la coquille `ARCIHTECTURE_REFERENCE.md`. → **Traité** : 23 renvois
  corrigés dans le cahier, `ARCHITECTURE.md`, `INTEGRATIONS.md`, `.env.example` et quatre modules
  Python.
- **`README.md`** annonçait « Dix questions restent à trancher » et en énumérait neuf. → **Traité** :
  neuf, énumérées dans l'ordre, avec la façon dont le code traite un point ouvert — `501` quand il
  s'arrête, **paramétrable** quand il peut fonctionner sans trancher.
- **`ARCHITECTURE.md`** : la CI y était décrite en quatre jobs sans `vitest`, et le service `backup`
  n'était pas signalé comme portant le profil `dev`. → **Traité**.
- **Scope Drive** : `INTEGRATIONS.md` présentait le choix comme « À CONFIRMER » alors que le code
  fige `auth/drive`. → **Traité** : la décision est consignée avec sa raison (les templates déposés
  par des humains, qu'ADM-03 doit lire, sont hors de portée de `drive.file`).
- **Scope annuaire** : `eticmembers.directory.contact` était présenté comme conditionnel. →
  **Déjà corrigé dans l'arbre** : `INTEGRATIONS.md` le porte en « Requis en l'état du code », avec la
  condition de son retrait.
- **Revue RGPD incomplète** : `evenements_audit.details` omis. → **Traité** (ligne ajoutée), et la
  procédure d'effacement elle-même réécrite (M12).
- **Codes d'exigence dans les enveloppes d'erreur** : `exigence: "ADM-02"` transitait dans `details`.
  → **Traité** : les stubs d'ADM-02 et de MET-09 ont disparu avec B8/B9, le dernier stub ne cite
  qu'une **section ouverte** (`§15.6`), et un test refuse désormais tout code d'exigence dans
  l'enveloppe d'un stub.
- **Route `/auth/callback` du front morte** : un échec de `state` rendait une enveloppe JSON brute
  dans le navigateur. → **Traité** : le callback renvoie vers `/auth/callback?error=<code>` du front,
  qui rend l'écran prévu. Seul le code machine transite — l'écran est rédigé côté front.
- **Navigation vide pour un `manage` sans `read`** : le backend n'impliquait pas `read` depuis
  `manage`, alors qu'AUTH-02 définit `manage` comme « lecture + toutes actions ». → **Traité** :
  l'implication vit dans `Principal.a_permission`, au seul endroit qui décide d'un droit, et
  `/auth/me` comme la carte servent les permissions **effectives** — le masquage de l'interface
  reflète donc exactement ce que le serveur autoriserait.
- **Pas d'anti-rejeu par nonce** sur la signature HubSpot. → **Réévalué et assumé** : la seule action
  d'écriture de la carte, « Rafraîchir la synchro », est idempotente — la rejouer réécrit les mêmes
  données. Un registre de nonces deviendra nécessaire avec la première action **non idempotente**
  (Lot 2). Le raisonnement est consigné à côté de la constante.
- **Rapprochement sur `status="all"`** : un membre `disabled` ou `alumni` peut être lié. →
  **Assumé et documenté** : le refus se prononce à la résolution des droits, qui sait dire *pourquoi*
  (`account_disabled`, `account_alumni`). Filtrer au rapprochement renverrait « aucun compte
  correspondant » à un ancien membre — un message faux.
- **Rejeu d'un `POST` non idempotent** : vérifié, aucun `POST` n'est rejoué
  (`test_nfr07_appel_non_idempotent_jamais_rejoue`). Rien à corriger.
- **Cache de dossiers Drive sans invalidation**, verrou d'instance. → **Assumé et documenté** dans
  `_dossier` : aucune donnée n'est perdue (les documents sont référencés par identifiant de
  fichier), un dossier en double demande une reprise manuelle, et un verrou réparti n'est pas
  justifié par le volume d'imports du Lot 1.
- **Double implémentation du lien Drive** et **double motif de numéro d'étude**. → **Traité** :
  `services/documents.py::lien_drive` délègue à `integrations/drive.py::lien_fichier` (une seule
  règle d'échappement), et le motif du numéro vit dans `core/constants.py`, importé par
  `services/numero_etude.py` **et** par le client Drive — une intégration n'importe pas un service.
- **`backend/Dockerfile`** justifiait `--forwarded-allow-ips=*` par un réseau interne. → **Traité**
  (session précédente) : le raisonnement réel a remplacé la justification fausse.
- **`frontend/src/api/client.ts`** : `fetch` sans timeout. → **Traité** : borne de 30 s combinée au
  signal d'annulation de react-query, pour qu'un proxy muet ne laisse pas un écran en chargement
  indéfini.
- **`StubNotice` de resynchronisation permanent**. → **Traité** : l'encart a disparu avec B8, et
  l'écran affiche soit l'erreur du serveur, soit un message de succès qui précise **ce qui n'a pas
  été touché**.
- **MET-10, MET-12, MET-06** non couverts ou incorrects. → **Traités** : un test fabrique un JSON
  périmé, un autre emprunte la branche `ignorees` de l'export, et MET-06 est **corrigé** — une
  valeur de type invalide sur un champ calculé est désormais *ignorée* comme l'exigence le demande,
  au lieu d'être rejetée en `422`.
- **Les migrations ne sont jamais exercées** : la suite crée le schéma par `create_all` sur SQLite.
  → **Partiellement traité (2026-09-13)** : `0001` → `0003` ont été jouées sur PostgreSQL 17
  (conteneur jetable) en `upgrade`, `downgrade` puis `upgrade`, les contraintes vérifiées par
  insertion et `alembic check` passé sans dérive hors écarts documentés de `0001`. Ce contrôle est
  **manuel** : l'automatiser en CI (service PostgreSQL) reste à faire.
- **`backend/tests/test_signature_factice.py`** : l'exclusion `"signature" not in module.parts[-2:]`
  aurait laissé passer un futur `signature/liveconsent.py`. → **Traité** : liste nominative des deux
  fichiers autorisés à nommer un prestataire (la documentation de l'abstraction), et rien d'autre.

## 7. Inventaire des stubs

**État au 2026-09-13 : aucun endpoint ne répond plus `501`.** Les dix premiers stubs ont été
livrés le 2026-09-12 : `types-document` (six routes, B7), `etudes/{id}/contexte` (B6),
`etudes/{id}/resynchroniser` et `carte/resynchroniser` (B8), `documents` (B9). Le onzième,
`POST /api/v1/etudes`, l'est depuis que §15.6 est tranchée (cahier §5.1.1) : création CE / CC / BC
depuis la carte et l'admin, convention cadre d'un BC retrouvée ou créée, incohérences étude ↔
transaction suivies dans un écran dédié.

**L'inventaire n'est plus tenu à la main** : `tests/test_stubs.py` le dérive du code par analyse
AST et échoue si un stub apparaît sans être déclaré, sans marqueur, ou sans citer sa question §15
(cf. M16).

Marqueurs hors backend, points ouverts qui ne sont pas des stubs d'API :
`frontend/src/pages/ParametresPage.tsx` (§15.8), `frontend/src/pages/EtudesPage.tsx` (§15.6),
`hubspot-card/src/app/cards/components/EtatLiageRequis.tsx` et `hooks/useCarte.ts` (§15.4),
`hubspot-card/src/app/cards/sections/SectionIntervenants.tsx` (§15.2),
`hubspot-card/src/app/cards/config.ts` (vérifications d'intégration).

## 8. Ordre d'exécution recommandé

**État au 2026-09-12 : les cinq lots sont exécutés**, à deux exceptions près, toutes deux hors
code : M13 (compte rendu de restauration réel) et la déclaration de l'application `eticdocs` dans
ETIC Members (§6). L'ordre ci-dessous reste consigné parce qu'il explique les dépendances entre
chantiers.

Les lots A et B sont séquentiels entre eux ; à l'intérieur d'un lot, l'ordre indiqué évite les
reprises.

| Lot | Chantiers | Pourquoi cet ordre |
|---|---|---|
| **A — Rendre la carte fonctionnelle** | B5 → B2 → B3 → B1 → B4 | B5 débloque toute requête ; B2 fournit les droits que B3 va exiger et que B1 doit exposer ; B4 clôt le flux d'entrée. Débloque les étapes 1 et 2 de la recette. |
| **B — Livrer les exigences non écrites** | B7 (lecture d'abord) → B6 → B8 → B9 → B10 | B7 débloque M2 et le filtre par type ; B6 et B8 sont les premiers consommateurs réels de `HubSpotClient` ; B10 se ferme mécaniquement. |
| **C — Corriger l'admin** | M1, M2, M3, M4, M14, M15 | Défauts isolés, sans dépendance entre eux hors M2 (attend B7). |
| **D — Fiabiliser la chaîne de livraison** | M9, M10, M11, M13 | À faire tôt : sans CI verte et bloquante, aucun des lots ci-dessus n'est protégé contre les régressions. |
| **E — Résilience et couverture** | M7, M8, M5, M6, M16, M17, M18, M19 | M7 avant tout branchement d'appel externe réel (B6/B8/B9), sous peine de `500` en production. |

Le lot D peut démarrer en parallèle du lot A : il ne touche aucun des mêmes fichiers.

---

## 8 bis. Ce qui reste après ces travaux

Trois choses, dont **aucune ne se ferme par une modification du dépôt** :

1. **La recette §13.2 sur le portail réel.** Les six étapes sont couvertes par des tests, ce qui
   n'est pas la même chose que d'avoir été jouées sur le portail HubSpot d'ETIC, un Drive partagé
   réel et une base PostgreSQL. La carte, en particulier, ne sera une fonctionnalité livrée que
   lorsque la ligne « chaîne de données » du `hubspot-card/README.md` passera au vert.
2. **Le compte rendu de restauration (DEP-03, M13).**
3. **La déclaration de l'application et de ses permissions dans ETIC Members.** Sans elle,
   `/authz/permissions` renvoie une liste vide et personne n'accède à rien.

À quoi s'ajoutent deux contrôles qui relèvent de la recette et non d'une suite de tests :
l'exercice des **migrations** sur PostgreSQL (les `CHECK`, l'unicité, les index DATA-02) et la
vérification que le `REVOKE` de NFR-04 a bien été posé — la migration n'échoue pas si le rôle
`eticdocs_app` est absent, elle avertit.

---

## 9. Ce qui est solide — à ne pas casser

L'audit a confirmé, code en main, que les éléments suivants tiennent leur exigence. Toute correction
qui les dégraderait est une régression, même si elle ferme un chantier ci-dessus.

- **Signature HubSpot** : HMAC-SHA256 sur `méthode + URI + corps + horodatage`, comparaison à temps
  constant, fenêtre symétrique de 300 s, vérifiée **avant** tout traitement métier, sans aucune
  variable d'environnement de contournement, et non court-circuitée par `AUTH_MODE=mock`.
- **RBAC de l'admin** : toutes les écritures portent `require_permission("eticdocs.manage")`, sans
  contrôle « à la main » dans un handler ; 16 routes testées. L'UI masque les actions d'écriture
  page par page, sans s'en remettre au seul `PermissionGate`.
- **JSON d'étude** : schéma Pydantic versionné, version persistée en payload et en colonne,
  procédure de migration documentée, recalcul des champs calculés dans un `model_validator` que rien
  ne contourne, `extra="forbid"` sur les personnes, identifiant de contact obligatoire.
- **Numéro d'étude** : dérivation par **fonction unique**, prouvée par un test AST ; cas limites
  couverts (espaces de tête, nom trop court, non numérique, chiffres arabes, nom de 5000 caractères) ;
  aucune autre voie d'attribution dans le code.
- **Mapping des rôles HubSpot** en un seul module, avec garde-fou d'import et test AST prouvant
  qu'aucun nom interne n'est utilisé ailleurs.
- **Données** : JSONB avec `CHECK`, contraintes d'unicité, index de DATA-02 présents dans les
  migrations, machine à états des statuts exhaustivement testée sur le produit cartésien.
- **Journal d'audit** : immutabilité garantie deux fois (aucune route non-`GET` + `REVOKE`
  PostgreSQL), rédaction récursive des secrets, `flush` sans `commit`, vocabulaire d'action contraint.
- **Observabilité** : logs JSON, identifiant de corrélation propagé jusqu'aux appels sortants
  (`X-Request-ID`), erreurs d'intégration identifiables par service.
- **Couche d'intégration** : aucun client HTTP créé hors de `integrations/base.py`, timeout non
  désactivable, retries bornés avec backoff, jitter et respect de `Retry-After`, jamais sur 4xx.
- **Abstraction de signature** : interface neutre, implémentation factice testée, **aucune ligne de
  code LiveConsent** dans le Lot 1.
- **Contrat d'API** : les types du front sont dérivés de l'OpenAPI et la CI échoue si le fichier
  commité dérive — vérifié en régénérant réellement.
- **Charte** : thème clair unique, accent défini en un seul point, aucune valeur codée en dur.
- **Aucun code d'exigence ne fuit dans l'UI**, admin comme carte (seule réserve : les enveloppes
  d'erreur, cf. §6).
- **Conformité à ETIC Members** : endpoints SSO, modèle d'introspection, filtres d'annuaire et clés
  d'officiers vérifiés contre le code du dépôt frère — aucune divergence de contrat.

---

## 10. Contre-audit du 2026-09-17

**Révision auditée** : `8a723c7` **plus l'arbre de travail non commité** (titre d'étude, migration
`0005`, blocs `dates` et `transaction` détenus par HubSpot, `EtudesPage`). **Méthode** : six revues
par domaine du §13.1, chaque critère d'acceptation reconfronté au code (preuve d'implémentation **et**
test du vrai chemin d'appel), croisement avec ETIC Members. Revérifiés à la main : C2, C4, M20, M26
(reproduits ou lus dans le code) ; C1 (code lu, règle de décodage confirmée dans la doc HubSpot
« Validating requests ») ; C3 (code lu, `scope` présent sur `Depends` en FastAPI 0.141 ; reproduction
faite par la revue). Les autres écarts sont rapportés par les revues, preuves à l'appui. Les constats des §4 à §9 sont conservés ; ceux qui les
contredisent sont signalés ci-dessous.

### 10.1 État des contrôles

| Contrôle | Résultat |
|---|---|
| `pytest` backend | **681 passés** |
| `ruff check` / `ruff format --check` | propres (123 fichiers) |
| `vitest` frontend | **88 passés** (14 fichiers) |
| typecheck et lint (front, carte) | propres |
| `alembic heads` | une seule tête : `0005` |
| `npm run gen:api` + `git diff` | **dérive** : `Transaction` et le champ `transaction` du JSON d'étude manquent dans `openapi.gen.ts` → CI rouge si l'arbre est commité tel quel |
| Stubs `501` | aucun ; tous les `TODO(Lot 1` citent une question §15 **ouverte**, sauf `hubspot-card/src/app/cards/config.ts:15,53` (citent une exigence) |

### 10.2 Verdict

**Le Lot 1 n'est pas acceptable en l'état.** Les suites sont vertes, mais quatre écarts sont
bloquants : C1 et C2 empêchent la recette §13.2 ; C3 et C4 violent des garanties du cahier. Aucun
test ne les voit, parce que les tests encodent la même hypothèse que le code (C1, C2) ou ne passent
pas par le point de défaillance (C3, C4). Le titre affiché aujourd'hui par la carte en production
n'est consigné nulle part : C1 reste à confirmer comme **cause** de la ligne ⛔, pas comme défaut.

### 10.3 Écarts bloquants

**C1 — AUTH-03 : la signature v3 ne décode pas l'URI** (`backend/app/auth/hubspot_signature.py:127-129`).
HubSpot signe l'URI après décodage de `%3A %2F %3F %40 %21 %24 %27 %28 %29 %2A %2C %3B` ; le backend
signe `request.url.query` brut. `hubspot.fetch` ajoute `userEmail=…%40etic-insa.com` à chaque appel :
**chaque requête de la carte répondrait `401`**, liage compris. Cause la plus probable de la ligne
« Chaîne de données ⛔ » de `hubspot-card/README.md`. Les tests signent et vérifient avec le même
encodage (`aides.signer_v3`), d'où leur aveuglement. *Sortie* : décodage conforme à la doc HubSpot,
test avec une query contenant `%40`, puis recette sur le portail.

**C2 — AUTH-07 / GEN-01 : forme de `position` divergente d'ETIC Members.** ETIC Members renvoie un
objet `{code, name, category, is_board}` (`etic_members/backend/app/services/directory.py:260-269`,
`docs/etic-members/DIRECTORY_API.md:85-87`) ; ETIC Docs attend une chaîne
(`backend/app/schemas/contexte.py:59`, `services/contexte_etude.py:63`). La `ValidationError` n'est
pas une `IntegrationError` : **`GET /etudes/{id}/contexte` répond `500`** dès qu'un poste du bureau
est pourvu. Le test simule une réponse non conforme au contrat. **Contredit le dernier point du §9.**

**C3 — NFR-06 / NFR-04 : commit après l'envoi de la réponse** (`backend/app/core/db.py:89`, FastAPI
0.141). La sortie d'une dépendance `yield` s'exécute après la réponse : un commit qui échoue laisse
un `200`/`201` au client, **sans données ni entrée d'audit**. À l'import, le fichier reste orphelin
sur Drive (le log « fichier orphelin » ne couvre que le `flush`). Reproduit sur
`PATCH /types-document`. *Sortie* : `Depends(get_db, scope="function")` ou commit explicite, et test
d'un commit en échec.

**C4 — Modifications non commitées : dates HubSpot incohérentes → création et resynchronisation en
`422`.** `_blocs_depuis_transaction` valide chaque date séparément, mais `Dates._coherence`
(`schemas/etude_json/v1.py:168-173`) rejette une fin antérieure à la signature. Reproduit : une
transaction mal saisie dans HubSpot empêche de créer l'étude et de la resynchroniser, sur un bloc que
l'utilisateur ne peut pas corriger dans ETIC Docs. Contredit la docstring (« ne doit pas bloquer la
synchronisation »).

### 10.4 Écarts majeurs

- **M20 — ADM-02 : l'import peut viser la mauvaise étude** (`frontend/src/pages/DocumentsPage.tsx:426-434`).
  Numéro vide ou incomplet → filtre non envoyé → `GET /etudes?limit=1` renvoie la première étude, et
  « Importer » est actif. `keepPreviousData` garde aussi l'étude précédente pendant une saisie.
- **M21 — AUTH-05 : détournement du liage.** Le jeton de liage est un porteur valable 15 min, non
  lié au navigateur ni à usage unique (`auth/liage_carte.py:327`). Un utilisateur HubSpot envoie son
  `url_liage` à un `manage` déjà connecté : un clic suffit pour que son compte HubSpot agisse avec les
  droits de la victime, et `PATCH /me` inscrit son `hubspot_id` sur la fiche de la victime.
- **M22 — §15.5 tranchée par le code, pas par le cahier** (arbre non commité). `dates` et `transaction`
  sont réécrits à chaque resynchronisation ; une propriété HubSpot vide **efface** une date saisie
  auparavant dans l'admin, sans reprise ni signalement. À l'édition, une date saisie est écartée en
  `200` au lieu d'être rejetée (MET-07). Textes de `EtudeDetailPage.tsx` (l. 103, 360, 518, 576-584)
  et `INTEGRATIONS.md:83` non alignés. Deux propriétés candidates coexistent dans HubSpot
  (`date_signature`, `date_de_signature_de_la_ce`) : laquelle fait foi reste à confirmer.
- **M23 — NFR-05 / NFR-08 : logs d'accès uvicorn non masqués.** `code`, `state` du callback SSO et
  `userEmail` de chaque appel carte sont écrits en clair (`CMD` sans `--no-access-log`,
  `JsonFormatter` ne masque que les `extra`). Contredit `DATABASE.md` §10.
- **M24 — NFR-05 : procédure d'effacement inopérante.** Le retrait d'un contact par `PUT /json` est
  annulé par la prochaine resynchronisation (déclenchée par tout import) ; il faut d'abord dissocier
  le contact dans HubSpot. `nom_fichier` recopié dans l'audit n'est pas recensé.
- **M25 — DATA-02 : la seconde moitié du CA n'est pas remplie.** Les index dates et intervenants
  existent, mais aucun filtre de l'explorateur ne s'appuie dessus.
- **M26 — HUB-05 : `lien_admin` ignoré par la carte.** `EnTeteCarte` construit le lien depuis
  `BASE_ADMIN` codé en dur (`config.ts:27,63`) ; `test_hub05` teste un champ jamais lu. Même dérive
  silencieuse que B1 : `test_contrat_carte.py` est une liste manuelle qui ne lit pas `types.ts`.
- **M27 — Sécurité : `AUTH_MODE=mock` accepté avec `APP_ENV=staging`.** Une recette exposée donnerait
  `manage` à quiconque envoie les en-têtes mock.

### 10.5 Points mineurs

- Versionnement du JSON : `transaction` et `EtudeRef.titre` ajoutés à la v1 publiée, contre la
  procédure `etude_json/__init__.py:18-20` (lisibles, mais un retour arrière du code rendrait les JSON
  resynchronisés illisibles). Amender la procédure ou passer en v2.
- `DATABASE.md` : historique arrêté à « 0004 (tête) ». `INTEGRATIONS.md` §3.1 et `api/v1/documents.py:101`
  décrivent encore `ETUDE <numéro>` (remplacé par `0421 - CE` au §5.1.1) ; le scénario §13.2 étape 3
  du cahier aussi.
- M8 partiellement ouvert : une `private_key` corrompue lève un `ValueError` nu → `500` au lieu de
  `502 service=drive`.
- `DriveClient` recréé à chaque import : cache et verrou inopérants, doublon de dossier possible sur
  deux imports simultanés. `ETIC Docs/Templates` jamais créé ; `template_drive_file_id` non vérifié
  (ADM-03).
- Carte : `account_link_stale` sans écran dédié (affiché comme une panne) ; message « réservée aux
  gestionnaires » trompeur pour un `write` bloqué par une incohérence ; troncature silencieuse à 200
  documents.
- Liage abandonné conservé en session (`session.py:258-277`) ; rapprochement non persisté si la
  requête finit en `403`.
- Admin : filtre de type limité aux types actifs (M2 partiellement ouvert) ; aucune clé de paramètre
  créable depuis l'écran (M15 résolu par seed) ; valeur de statut mal orthographiée acceptée puis
  ignorée ; contraste du texte blanc sur l'accent ≈ 2,6:1.
- Seuil de fraîcheur figé à 24 h, le paramètre `seuil.fraicheur_heures` n'est lu nulle part ;
  `sync_at` avancé par une simple édition (piège pour MET-10 au Lot 2).
- Couverture : aucun test d'import avec HubSpot en `503` ; retries Drive non testés ; migrations
  jamais exercées sur PostgreSQL.
- README et en-tête de `ci.yml` : « quatre jobs » pour cinq ; `/health` expose `env` et `version`.

### 10.6 Confirmé sur le code actuel

AUTH-01, 02, 04, 06, 08 ; MET-01 à 06, 08 à 15 ; INT-01, 02, 04 à 07 ; DATA-01, 03 ; ADM-01, 03 à 05
(réserves ci-dessus) ; NFR-01, 02, 04, 07 ; CHA-01, 02 ; DEP-01, 02 côté dépôt. Toutes les actions
sensibles ont un site d'appel en production et un test par la route. Les invariants du §9 tiennent,
sauf la conformité à ETIC Members (C2). Les endpoints SSO, `/authz/permissions`, `PATCH /me` et les
clés d'officiers restent alignés sur le dépôt frère.

### 10.7 Hors dépôt

1. **Recette §13.2 sur le portail réel**, après C1.
2. **DEP-03** : compte rendu de restauration toujours absent.
3. **ETIC Members** : aucune déclaration de l'application `eticdocs` dans le code (tout passe par
   l'UI depuis `e685059`). À vérifier dans l'admin : application et `redirect_uri`, permissions
   `eticdocs.read/write/manage` attribuées, scopes `eticmembers.authz.read`, `directory.read`,
   `directory.contact` (sans lui, tout utilisateur HubSpot inconnu reçoit `502`), `directory.link`.
4. Dokploy : routage `/api` sans retrait du préfixe, écrasement des `X-Forwarded-*` ; rôle minimal du
   compte de service Drive ; `\dp evenements_audit` sur ETIC Data ; cinq jobs déclarés obligatoires.

### 10.8 Suites données (2026-09-18)

Les constats des §10.3 à §10.5 sont conservés ci-dessus ; leur état est ici. Contrôles après
travaux : **811 tests backend**, **128 tests front**, `ruff` et formatage propres, typecheck, lint et
build du front et de la carte propres, `openapi.gen.ts` régénéré.

**Arbitrages de Lino** : HubSpot fait foi sur `dates` et `transaction`, sans reprise des dates
saisies auparavant ; la date de signature est `date_signature` ; ajout optionnel = même version du
JSON (procédure amendée) ; liage confirmé sur une page dédiée, jeton à usage unique en base ;
filtres DATA-02 sur la liste des études ; modifications minimales du cahier autorisées.

| Écart | État | Où |
|---|---|---|
| C1 signature v3 | **corrigé** — décodage des 12 séquences avant HMAC ; tests signés indépendamment du backend. **À confirmer sur le portail après redéploiement.** | `auth/hubspot_signature.py`, `tests/aides.py` |
| C2 `position` | **corrigé** — objet `PosteAnnuaire` calqué sur ETIC Members ; réponse hors contrat → annuaire indisponible, pas 500 | `schemas/contexte.py`, `integrations/annuaire.py` |
| C3 commit après réponse | **corrigé** — alias unique `SessionDb` en `scope="function"` | `core/db.py`, `tests/test_transaction_requete.py` |
| C4 dates incohérentes | **corrigé** (commit `be27e17`) | `services/etudes_json.py` |
| M20 import mauvaise étude | **corrigé** — requête seulement sur identifiant valide, correspondance exacte | `hooks/useEtudes.ts`, `DocumentsPage.tsx` |
| M21 détournement du liage | **corrigé** — page de confirmation (CSRF, CSP), jeton à usage unique en base (`jetons_liage`, migration 0006), 5 min, e-mail HubSpot gardé côté serveur | `auth/**`, `api/v1/auth.py` |
| M22 §15.5 | **tranché** (cahier §5.4.4, §15.5) ; textes de l'admin et d'`INTEGRATIONS.md` alignés | |
| M23 logs d'accès | **corrigé** — valeurs de query string masquées ; `httpx` en WARNING | `core/logging.py` |
| M24 effacement RGPD | **corrigé** — HubSpot d'abord ; données conservées recensées | `DATABASE.md` §10 |
| M25 DATA-02 | **corrigé** — filtres signature, fin, intervenant sur la liste des études, expressions identiques aux index (test) ; CA du cahier ajusté | `services/etudes.py`, `EtudesPage.tsx` |
| M26 `lien_admin` | **corrigé** ; test de contrat de la carte dérivé de `types.ts` et `client.ts` | `hubspot-card/`, `tests/test_contrat_carte.py` |
| M27 mode mock | **corrigé** — refusé hors `dev` | `core/config.py`, `auth/deps.py` |
| Mineurs §10.5 | **traités** — sauf l'onglet actif (`Onglets.tsx`, soulignement 2,6:1, doublé du gras) laissé tel quel | |

Ajouts hors constats : route `POST /api/v1/parametres` (création stricte, 409) ; job CI
**migrations PostgreSQL 18** (contraintes, index, `REVOKE` réellement éprouvés) et build du front ;
messages d'erreur génériques rédigés pour l'utilisateur et balayés par un test ; client Drive unique
par processus, y compris au renommage d'un dossier.

**Reste hors dépôt** (§10.7 inchangé, plus) :

1. Redéployer, puis jouer la recette §13.2 sur le portail — la ligne « Chaîne de données » de
   `hubspot-card/README.md` reste ⛔ jusque-là.
2. Déclarer comme contrôles obligatoires sur `main` les **six** jobs listés dans l'en-tête de
   `ci.yml` (le job Frontend a changé de nom).
3. Dokploy : vérifier que le journal d'accès de Traefik est désactivé (il écrirait les query
   strings en clair).
4. Confirmer l'adresse de support `responsable.dsi@etic-insa.com`, désormais affichée par la carte.
5. DEP-03 : compte rendu de restauration.
6. Déclaration de l'application `eticdocs`, de ses permissions et de ses scopes dans ETIC Members.
