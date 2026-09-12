# Audit du Lot 1 — écarts constatés et travaux à mener

**Date de l'audit** : 2026-09-06 · **Révision auditée** : `8361a34` (branche `main`, arbre propre)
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

| Contrôle | Résultat |
|---|---|
| `pytest` backend | **298 passés** |
| `ruff check` / `ruff format --check` | propres (92 fichiers) |
| `vitest` frontend | **41 passés** (5 fichiers) |
| `tsc -b` frontend / `tsc --noEmit` carte | propres |
| `oxlint` | propre |
| `npm run gen:api` + `git diff` | contrat d'API **à jour**, aucune dérive |
| `npm audit --audit-level=high` | 0 vulnérabilité |
| `pip-audit --strict` | **échec (exit 1)** — voir M10 |

**Avertissement de lecture.** Ces suites vertes ne valident que les composants pris isolément.
Elles ne couvrent ni la jonction carte ↔ API (§B1), ni le client Drive (§M5), ni la résolution des
droits de la carte (§B2). Trois des six actions sensibles de NFR-04 ont des constantes d'audit
testées **sans site d'appel en production**, ce qui donne l'illusion d'une couverture complète.

## 3. Verdict

**Le Lot 1 n'est pas acceptable en l'état.** Le scénario de recette bout-en-bout du cahier §13.2
ne passe qu'à l'étape 4 sur 6 :

| Étape §13.2 | État | Cause |
|---|---|---|
| 1 · Rapprochement ou liage du compte HubSpot | **levée au 2026-09-12** | B4, B5 traités — reste à rejouer sur le portail |
| 2 · « Rafraîchir la synchro » et fraîcheur à jour | **bloquée** | B1 et B2 traités ; reste **B8** (la resynchronisation elle-même répond `501`) |
| 3 · Import d'un PDF, visible explorateur + carte + Drive | **bloquée** | B1 traité ; reste **B9** (l'import) |
| 4 · Un `read` consulte sans pouvoir écrire | **passe** (admin) | — |
| 5 · Journal contenant liage, resynchro et import | **bloquée** | B10 |
| 6 · État dégradé explicite si HubSpot indisponible | **partielle** | M6 |

Le socle est néanmoins solide : voir §7, à préserver pendant les corrections.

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

### M2 — Filtre « type » inutilisable et erreur silencieuse (ADM-01)

`frontend/src/pages/DocumentsPage.tsx:129-144` — le `select` n'est peuplé que par
`useTypesDocument()`, qui échoue en `501` (B7). Un lien profond `?type=CE` reste actif côté requête
alors que le `select` s'affiche vide : l'utilisateur croit le filtre réinitialisé. `types.error`
n'est ni affiché ni signalé (ligne 75), contrairement au commentaire lignes 73-74 qui annonce un
repli en saisie libre **inexistant dans le code**.
**Correction** : lever B7 ; d'ici là, afficher l'état dégradé et soit implémenter le repli annoncé,
soit retirer le commentaire.

### M3 — Retour vers la page demandée perdu après le SSO (AUTH-01, HUB-05)

`backend/app/api/v1/auth.py:68` stocke `sso_suivant` **déjà absolutisé** (`base + suivant`), puis la
ligne 96 le repasse dans `_destination_apres_connexion`, qui exige un `/` initial (lignes 47-48) :
la fonction retourne `ADMIN_BASE_URL` nu. Un utilisateur arrivant sur `/etudes/42` depuis la carte
est reconnecté sur la racine, ce qui neutralise le mécanisme soigné côté front
(`ProtectedRoute.tsx:136-140`). Aucun test ne couvre un callback réussi avec `suivant`.
**Correction** : rediriger vers la destination telle quelle, repli sur la base si absente ; test de
bout en bout.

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

### M6 — NFR-06 : indisponibilité non simulée pour deux services sur trois

Seul ETIC Members est réellement couvert
(`backend/tests/test_auth_carte_liaison.py:303-340`). Pour HubSpot, le seul test de panne porte sur
un service fictif `"essai"` (`backend/tests/test_integrations.py:29,191`) ; pour le Drive, rien.
**Correction** : un test d'indisponibilité par service, au niveau du client et — une fois B6/B8/B9
livrés — au niveau de l'endpoint (`502 external_service_unavailable`, aucune écriture, aucun audit).

### M7 — `IntegrationError` sans handler global

`backend/app/core/errors.py:290-357` n'installe des handlers que pour `AppError`,
`RequestValidationError`, `StarletteHTTPException` et `Exception`. La traduction en `502` dépend de
chaque appelant, et un seul la fait (`backend/app/auth/liaison.py:186`). Sans filet, les appels
branchés par B6/B8/B9 sortiront en `500`.
**Correction** : handler `IntegrationError` déléguant à `traduire_en_app_error`
(`backend/app/integrations/base.py:88`), plus un test.

### M8 — Drive : exceptions Google non traduites

`backend/app/integrations/drive.py:360-379` n'intercepte que `HttpError`, `TimeoutError` et
`OSError`. `httplib2.ServerNotFoundError` (échec DNS) et
`google.auth.exceptions.TransportError` / `RefreshError` (clé de service invalide, horloge décalée)
ne dérivent d'aucune des trois et remonteraient en `500`. Par ailleurs les `json.loads` des lignes
350 et 358 ne sont pas protégés : un `GOOGLE_SERVICE_ACCOUNT_JSON` malformé lève `JSONDecodeError`
au lieu de l'`IntegrationError("configuration_invalide")` prévue juste à côté.
**Correction** : élargir les captures ; envelopper les deux `json.loads`.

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

### M11 — `docker-compose.yml` et l'entrypoint du front ne parlent pas la même langue (DEP-01)

`docker-compose.yml:204-208` fournit `VITE_API_BASE_URL` et `ADMIN_BASE_URL` ;
`frontend/docker-entrypoint.sh:24-25` lit `API_BASE_URL` et `APP_ENV`. Donc `ADMIN_BASE_URL` est
**exigée** (`:?`) par un service qui l'ignore, `VITE_API_BASE_URL` est inopérante, et `APP_ENV`
n'atteint jamais la SPA. Le défaut est signalé en commentaire à trois endroits mais non corrigé — une
incohérence documentée reste une incohérence, et DEP-01 exige une procédure *reproductible*.
**Correction** : `API_BASE_URL: ${VITE_API_BASE_URL-}` et `APP_ENV: ${APP_ENV:-prod}` ; retirer
`ADMIN_BASE_URL` du service `frontend` ; refléter le nom retenu dans `.env.example`.

### M12 — Procédure d'effacement RGPD exécutable au tiers (NFR-05)

`DATABASE.md:312` prescrit quatre étapes. L'API n'expose **aucune** route de suppression (inventaire
des 28 routes) : les étapes « supprimer la liaison de compte » et « traiter les fichiers Drive et
leurs références » ne peuvent se faire que par SQL direct et console Drive, ce qui contredit la
dernière phrase de la procédure (« Toute exécution de la procédure est journalisée »).
**Correction** : livrer les endpoints de suppression correspondants, journalisés — ou réécrire la
procédure pour dire ce qui est réellement fait, par qui, avec quel outil, et acter que ces étapes ne
sont pas journalisées.

### M13 — DEP-03 : le compte rendu de restauration est un gabarit vide

`README.md:570-585`. Le dispositif et les procédures sont documentés (`README.md:437-568`), mais le
livrable exigé par le critère d'acceptation — le compte rendu d'un test de restauration réel — n'existe
pas.
**Correction** : exécuter la restauration en recette et consigner le compte rendu. Action humaine,
pas de code.

### M14 — MET-01/MET-02 : un doublon produirait un `500`

`grep IntegrityError` ne renvoie rien dans `backend/app` : une violation de `uq_etudes_numero` ou
`uq_etudes_hubspot_deal_id` remonterait en `internal_error` au lieu du `409` explicite, alors que
`backend/app/core/errors.py:115-119` définit déjà `conflict()`. Non déclenchable aujourd'hui (la
création est stubbée), mais le sera dès la livraison de §15.6.
**Correction** : intercepter `IntegrityError` au bord de l'écriture, la traduire en conflit citant la
valeur fautive, tester l'insertion en doublon.

### M15 — ADM-04 : aucun paramètre créable depuis l'écran

`frontend/src/pages/ParametresPage.tsx:204-236` ne rend que les clés existantes, et aucune n'est
semée (`backend/seeds/seed.py`, migrations sans insert `parametres`). Sur une base fraîche, la page
affiche « Aucun paramètre enregistré » et le critère (« modifier au moins un paramètre persisté »)
n'est démontrable que par un `PUT` hors interface. Le backend est, lui, réel et testé.
**Correction** : formulaire de création de clé, ou semer au moins un paramètre par défaut.

### M16 — `test_stubs.py` ne garantit pas ce qu'il annonce

`backend/tests/test_stubs.py:169-185` vérifie que cinq fichiers **nommément listés** contiennent la
chaîne `TODO(Lot 1`. Il n'énumère pas les endpoints `501` : un nouveau stub ajouté ailleurs passerait
sans marqueur, alors que la docstring affirme le contraire. La liste `STUBS_ADMIN` est elle aussi
manuelle.
**Correction** : dériver l'inventaire des stubs de l'OpenAPI (routes déclarant `501`) ou du code
(`grep not_implemented`), puis exiger un marqueur pour chacun.

### M17 — NFR-02 : le refus de démarrage n'est couvert par aucun test

`backend/app/core/config.py:229-321` collecte tous les problèmes et refuse de démarrer avec un
message explicite, mais seul `AUTH_MODE` est testé (`backend/tests/test_sante.py:53-73`).
**Correction** : test paramétré (secret vidé, laissé à `CHANGEME_*`, `APP_ENV=staging`) asserant la
levée et la présence du nom de la variable dans le message.

### M18 — NFR-08 : le format de log et le masquage des secrets ne sont pas testés

`backend/app/core/logging.py:107-143` n'est couvert par aucun test.
**Correction** : formater un `LogRecord` porteur d'un `extra` sensible, `json.loads` la sortie,
asserter `correlation_id`, `level`, `source` et le masquage. Corriger au passage l'asymétrie du
masquage : `logging.py:107-111` ne masque que les clés de premier niveau, là où
`services/audit.py:124-164` est récursif.

### M19 — Couverture front insuffisante sur les critères audités

Aucun test ne couvre le masquage des actions d'écriture pour un `read` page par page, la pagination
(M1 aurait été détecté), l'édition d'un paramètre, ni l'éditeur JSON en lecture seule et le rendu
d'un rejet `json_schema_invalid`.

---

## 6. Points mineurs et dette documentaire

- **Prérequis d'exploitation** : l'application `eticdocs` et les permissions `eticdocs.read` /
  `eticdocs.manage` ne sont déclarées **nulle part** dans ETIC Members. Sans elles, l'introspection
  renverra toujours `permissions: []` et l'admin sera en `403` systématique.
- **`.env.example:170`** livre un `CORS_ORIGINS` contenant `http://localhost:5173`, rejeté par
  `backend/app/core/config.py:303-309` quand `APP_ENV=prod`, alors que `README.md:98` n'invite à
  changer que les valeurs `CHANGEME_`. Étape manquante dans le quickstart.
- **17 renvois vers un chemin inexistant** `docs/ETIC Members/…` alors que le répertoire réel est
  `docs/etic-members/` (`CAHIER_DES_CHARGES.md:40,105,107,124,126,257,482` — dont la coquille
  `ARCIHTECTURE_REFERENCE.md` ligne 40 —, `ARCHITECTURE.md:21,281`,
  `INTEGRATIONS.md:12,13,193,194`, `.env.example:152,177,178`).
- **`README.md:32`** annonce « Dix questions restent à trancher » et en énumère neuf (§15.1 est
  tranchée).
- **`ARCHITECTURE.md:529,533`** : le job 4 de la CI exécute aussi `vitest`, et le service `backup`
  porte lui aussi le profil `dev`.
- **Scope Drive** : `backend/app/integrations/drive.py:50` fige `auth/drive` alors que
  `INTEGRATIONS.md:337` présente le choix comme « À CONFIRMER ». Le critère d'INT-05 porte sur la
  configuration *documentée* : aligner la doc sur la décision, ou revenir dessus.
- **Scope annuaire** : `INTEGRATIONS.md:265` présente `eticmembers.directory.contact` comme requis
  « uniquement si le rapprochement par email l'exige », or le code livré l'exige toujours
  (`backend/app/auth/liaison.py:142-160`). La revue de moindre privilège porte donc sur une liste
  fausse.
- **Revue RGPD incomplète** : `DATABASE.md:301-310` omet `evenements_audit.details`, qui porte un
  `hubspot_user_id` pour chaque entrée `compte.liage` (`backend/app/auth/liaison.py:108-112`).
- **Codes d'exigence dans les enveloppes d'erreur** : `exigence: "ADM-02"`, `section_ouverte: "§15.3"`
  transitent dans `details` (`backend/app/services/{documents,types_document,etudes_json}.py`) et
  `backend/tests/test_stubs.py:92-94` verrouille cette forme. Rien n'est affiché aujourd'hui, mais la
  branche `default` de `hubspot-card/src/app/cards/components/erreurs.tsx:149-157` rend
  `erreur.message` brut : à surveiller si `details` devenait rendu génériquement.
- **Route `/auth/callback` du front morte** (`frontend/src/router.tsx:35`) : un échec de `state` rend
  une enveloppe JSON brute dans le navigateur au lieu de l'écran prévu.
- **Navigation vide pour un `manage` sans `read`** (`frontend/src/app/Layout.tsx:221-224`) : le
  backend n'implique pas `read` depuis `manage` (`backend/app/auth/deps.py:313-324`), hypothèse non
  testée alors qu'AUTH-02 définit `manage` comme « lecture + toutes actions ».
- **Pas d'anti-rejeu par nonce** sur la signature HubSpot
  (`backend/app/auth/hubspot_signature.py:79-86`) : fenêtre de 5 minutes seulement. Acceptable sur des
  lectures idempotentes, à réévaluer quand `/carte/resynchroniser` deviendra réel.
- **Rapprochement sur `status="all"`** (`backend/app/integrations/annuaire.py:261,279`) : un membre
  `disabled` ou `alumni` peut être lié. À revoir avec B2.
- **Rejeu d'un `POST` non idempotent** (`backend/app/integrations/base.py:284-336`) : sur
  `POST /sso/token`, un timeout après consommation du code fait échouer le rejeu en `invalid_grant`.
- **Cache de dossiers Drive sans invalidation** (`backend/app/integrations/drive.py:140,263-293`) : un
  dossier mis à la corbeille reste en cache, et le verrou `asyncio.Lock` ne protège qu'une instance —
  deux workers peuvent créer deux `ETUDE 0421`.
- **Double implémentation du lien Drive** (`backend/app/services/documents.py:36` avec `quote`,
  `backend/app/integrations/drive.py:104` sans) et **double motif de numéro d'étude**
  (`drive.py:152-154` au lieu de `numero_etude.est_numero_valide`).
- **`backend/Dockerfile:60-61`** justifie `--forwarded-allow-ips=*` par un réseau interne, alors que
  le service `api` est sur `dokploy-network`, partagé avec les autres projets du VPS — et la
  signature HubSpot reconstruit l'URI depuis `X-Forwarded-*`
  (`backend/app/auth/hubspot_signature.py:113-115`).
- **`frontend/src/api/client.ts:197-203`** : `fetch` sans timeout côté admin, là où la carte en pose
  un (`hubspot-card/src/app/cards/api/client.ts:113`).
- **`StubNotice` de resynchronisation permanent** (`frontend/src/pages/EtudeDetailPage.tsx:165-175`) :
  s'affiche même après un succès.
- **MET-10 non testé** : aucun test ne fabrique un JSON périmé ; seules des assertions
  `perimee is False` existent. **MET-12** : la branche `ignorees` de l'export n'est jamais exercée.
  **MET-06** : une valeur de *type* invalide sur un champ calculé est rejetée (422) au lieu d'être
  ignorée comme le veut l'exigence.
- **Les migrations ne sont jamais exercées** : `backend/tests/conftest.py:81-82` crée le schéma par
  `create_all`, donc les `CHECK`, contraintes d'unicité, index DATA-02 et le seed MET-04/MET-05 ne
  sont validés par aucun test.
- **`backend/tests/test_signature_factice.py:193`** : l'exclusion `"signature" not in
  module.parts[-2:]` laisserait passer un futur `signature/liveconsent.py`.

---

## 7. Inventaire des stubs

Onze endpoints répondent `501`. Tous portent un marqueur grep-able et répondent après les gardes
401/403/404, sans donnée inventée. **Sept ne s'adossent à aucune question ouverte du cahier.**

| Endpoint(s) | Source | Question §15 | Verdict |
|---|---|---|---|
| `POST /api/v1/etudes` | `services/etudes.py:136` | §15.6 | légitime |
| `POST /api/v1/etudes/{id}/resynchroniser` | `services/etudes_json.py:204` | §15.5 | **sur-blocage — B8** |
| `POST /api/v1/carte/resynchroniser` | idem | §15.5 | **sur-blocage — B8** |
| `POST /api/v1/documents` | `services/documents.py:186` | §15.3 | **sur-blocage — B9** |
| `GET /api/v1/etudes/{id}/contexte` | `services/contexte_etude.py:61` | **aucune** | **non justifié — B6** |
| `GET /api/v1/types-document` | `services/types_document.py:51` | **aucune** | **non justifié — B7** |
| `GET /api/v1/types-document/{id}` | `:56` | **aucune** | **non justifié — B7** |
| `POST /api/v1/types-document` | `:67` | **aucune** | **non justifié — B7** |
| `PATCH /api/v1/types-document/{id}` | `:79` | **aucune** | **non justifié — B7** |
| `GET /api/v1/types-document/{id}/balises` | `:84` | **aucune** | **non justifié — B7** |
| `PUT /api/v1/types-document/{id}/balises` | `:100` | **aucune** | **non justifié — B7** |

Marqueurs hors backend, non couverts par `test_stubs.py` (cf. M16) :
`frontend/src/pages/ParametresPage.tsx:68` (§15.8), `frontend/src/pages/EtudesPage.tsx:130` (§15.6),
`frontend/src/pages/EtudeDetailPage.tsx:166` (§15.5),
`hubspot-card/src/app/cards/components/EtatLiageRequis.tsx:14` et `hooks/useCarte.ts:170` (§15.4),
`hubspot-card/src/app/cards/config.ts:15,34,57` (vérifications d'intégration, pas des stubs).

---

## 8. Ordre d'exécution recommandé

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
