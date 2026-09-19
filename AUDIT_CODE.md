# Audit du code — code mort, dédoublé, inefficace

Audit du 18/09/2026, en lecture seule, sur `main` à 8d040c8. Six analyses parallèles :
backend auth/core, backend services/modèles, backend API/schémas/intégrations, frontend admin,
carte HubSpot et transverse, tests/CI/outillage. Chaque constat a été vérifié (grep, SQL compilé,
compteur de requêtes, test jetable, mesure) ; les doublons entre analyses ont été fusionnés.
Les stubs `501` / `TODO(Lot …)` sont hors champ par convention.

**Verdict.** Pas de dette structurelle grave : pas de N+1, pas de pagination en mémoire, pas de
cascade de requêtes côté front, suite de tests rapide (801 tests en 12 s). Les constats se
répartissent en un **bug d'UX réel** (focus des modales), quelques **coûts évitables par requête**
(I/O bloquant dans l'auth, écriture à chaque ouverture de carte, tri qui contourne l'index,
appels HubSpot superflus), des **copies qui ont déjà commencé à diverger** (listes du front,
libellés entre piles, `_json_out`) et un lot de **code mort** facile à retirer.

Légende confiance : ●●● élevée · ●●○ moyenne · ●○○ faible.

---

## 1. À corriger en priorité — effet visible ou coût réel

| # | Constat | Où | Correctif | Conf. |
|---|---|---|---|---|
| P1 | **Les modales volent le focus.** L'effet dépend de `onFermer` et rappelle `panneau.focus()` à chaque nouvelle référence : dans la modale de création d'étude, le champ « Identifiant de la transaction » perd le focus dès la première frappe (reproduit par test). `IGNORER` dans `DocumentsPage` contourne le symptôme. | `frontend/src/components/Modal.tsx:18-32` | `useEffectEvent(onFermer)` et effet sur `[ouvert]` seul ; supprimer `IGNORER`. | ●●● |
| P2 | **I/O base synchrone dans des dépendances `async`** : `get_principal`, `_rafraichir`, `_session_fermee`, `get_principal_carte` appellent SQLAlchemy synchrone sur la boucle ; avec un worker uvicorn, chaque aller-retour Postgres de l'auth bloque toutes les requêtes. `lire_session` ouvre en plus une 2ᵉ connexion par requête admin. | `backend/app/auth/deps.py:297-459`, `auth/session.py:427-487`, `auth/liaison.py:71-85,232`, `auth/liage_carte.py` | Dépendances `def` (FastAPI les passe en threadpool, comme ETIC Members) ou `run_in_threadpool` ; lecture via la `SessionDb` injectée. | ●●● constat / ●●○ gain |
| P3 | **`UPDATE liaisons_compte` à chaque requête de carte** pour `derniere_utilisation_at`, que rien ne lit (hors un test). | `backend/app/auth/liaison.py:82-86` (appel `:275`) | N'écrire que si la valeur a > 1 h (reste conforme à `DATABASE.md`), ou retirer la colonne. | ●●● |
| P4 | **`nulls_last` sur des colonnes NOT NULL** : `ORDER BY horodatage DESC NULLS LAST` ne correspond pas à un btree parcouru à l'envers (`NULLS FIRST`) → PostgreSQL trie toute la table à chaque page d'audit / d'études au lieu d'utiliser l'index. Le journal d'audit grossit sans borne. | `backend/app/services/tri.py:44` | N'appliquer `nulls_last` que si `colonne.nullable`. À confirmer par `EXPLAIN` en recette. | ●●○ |
| P5 | **Resynchronisation : lecture groupée des contacts HubSpot inutile.** `contacts_associes` fait associations + `batch/read` (nom, e-mail, téléphone…), mais `resynchroniser` ne lit que l'id et les libellés d'association. Un appel HubSpot sur deux pour rien, et des données personnelles lues sans usage. | `backend/app/integrations/hubspot.py:226-259`, `services/etudes_json.py:380-449` | Sauter `_lire_contacts` quand `proprietes == ()` et le passer depuis `resynchroniser`. | ●●● |
| P6 | **Appels HubSpot sans budget de rejeu** : timeout 10 s × 2 rejeux + backoff peuvent dépasser 30 s alors que la carte abandonne à 15 s ; le backend continue alors et écrit après que l'utilisateur a vu une erreur. `EticMembersClient` a déjà un budget de 8 s. | `backend/app/integrations/hubspot.py` (tous les `appeler_json`) | `budget_secondes` par défaut (≈ 8 s) sur `HubSpotClient`. | ●●○ |
| P7 | **`FormulaireImport` toujours monté** : chaque affichage de l'explorateur de documents lance `GET /types-document?actifs_seulement=true` (+ `GET /etudes?numero=…` si `?etude=`) sans que l'import soit ouvert ; préremplissage figé au montage, saisie non réinitialisée. | `frontend/src/pages/DocumentsPage.tsx:426-430,621-644` | `{importOuvert && <FormulaireImport … />}` ; filtrer les actifs depuis `useTypesDocument()` déjà chargé. | ●●● |
| P8 | **Contexte d'auth recalculé à chaque navigation** : `logout` dépend de l'objet `useMutation` (neuf à chaque rendu) → le `useMemo` ne sert à rien, tous les consommateurs de `useAuth` (Layout, les 5 listes…) se re-rendent à chaque filtre/tri, l'écouteur 401 se réabonne. | `frontend/src/auth/AuthProvider.tsx:22,45-89` | Dépendre de `deconnexion.mutateAsync` ; lire la location via ref/`useEffectEvent`. | ●●● mécanisme / ●●○ impact |
| P9 | **Fabrique de test `make_document` qui crée une étude et un type orphelins à chaque appel** (`setdefault(..., make_etude())` évalue l'argument) — contraire à sa docstring. | `backend/tests/conftest.py:694-696` | `if "etude" not in defauts: …` ; relancer la suite (des tests peuvent en dépendre sans le savoir). | ●●● |

## 2. Dédoublements à factoriser

**Backend**
- **`_json_out` en trois copies identiques** — `api/v1/carte.py:87`, `api/v1/etudes.py:39`, `services/contexte_etude.py:151`. Et le payload est **revalidé en entier** juste après écriture alors que `_persister` rend déjà le modèle validé. → `etudes_json.sortie(ligne, modele=None)` ; les services rendent `(ligne, modele)`. ●●●
- **JSON d'étude relu deux fois par resynchronisation** (`chercher` à `etudes_json.py:496` puis dans `_persister:203`, colonne `payload` comprise). → passer la ligne à `_persister`. ●●●
- **`_document_out` en deux copies** (`carte.py:97`, `documents.py:28`), la version admin validant deux fois chaque ligne (jusqu'à 200 par page). → helper unique dans `services/documents.py`. ●●●
- **Double jointure sur `etudes`** (`.join()` pour le tri + `joinedload()` sur la même relation) — `services/documents.py:204-208`, `services/export_json.py:51-52`. → `contains_eager`. ●●●
- **Dérivation d'identifiant de transaction ×7** et **cycle de vie `HubSpotClient` ×7** (`client = hubspot or HubSpotClient()` + `finally: aclose()` alors que `aclose` est sans effet depuis le pool partagé) — `etudes.py`, `creation_etude.py`, `alignement_hubspot.py`, `etudes_json.py`, `contexte_etude.py`. `creer` dérive le même identifiant 3 à 4 fois. → `identifiant_transaction(objet)`, `constat_doublon` qui accepte l'identifiant, suppression des `finally`. ●●●
- **Pagination + COUNT réécrits dans chaque liste** (`etudes.py:216`, `audit.py:359`, `documents.py:201`, `incoherences.py:123`), deux variantes. → `tri.paginer(...)`. ●●○
- **Erreur 502 construite à la main** à trois endroits alors que `external_service_unavailable()` n'est jamais appelé ; `etic_members.py` écrit le code en chaîne littérale ; `details.reason` vs `details.raison`. → passer par le helper, retirer `CODE_SERVICE_INDISPONIBLE`. ●●●
- **Masquage des secrets en double** (logs `core/logging.py:45-57` / audit `services/audit.py:120-146`), listes déjà divergentes (`cle_api` absent des logs). → une seule liste dans `core/logging.py`. ●●●
- **`AnnuaireClient` à part** : pool HTTP neuf par instance (TLS neuf à chaque rapprochement), réglages lus via `parametre_configuration` avec défauts recopiés et essai en minuscules inaccessible, en-têtes recopiés, cache maison à côté de `_CacheCourt`. → modèle de `HubSpotClient` : `client_http_partage`, `get_settings()`, constantes d'en-tête ; supprimer `parametre_configuration`. ●●●
- **Contexte GEN-01 : 6 appels externes en série** (`contexte_etude.py:184-211`), alors que `resynchroniser` parallélise déjà ce cas. → `asyncio.gather`. Priorité modérée : route appelée seulement par les tests à ce jour. ●●●
- Petits doublons : 4 schémas d'entrée identiques `{hubspot_deal_id}` dont 3 sans `extra="forbid"` (`schemas/carte.py:98-110`, `schemas/etude.py:44`) ; `REPONSES_ERREUR` déclaré deux fois (et 502 absent de l'OpenAPI) ; alias `Gestion` recopié dans 6 routeurs ; deux fabriques 422 identiques (`parametres.py:57`, `types_document.py:67`) ; `sha256(...).hexdigest()` ×3 et normalisation UTC ×3 ; `SESSION_SECRET` lu de deux façons (le liage de carte tombe en 500 sans secret en dev, là où la session a un repli) ; `updated_at` posé tantôt par `datetime.now(UTC)`, tantôt par `onupdate=now()` (qui coûte un `SELECT` de plus après chaque flush) ; branche mock de `get_principal_carte` qui refait `resoudre_liaison`.

**Frontend**
- **Structure des listes copiée cinq fois** (`Colonne`, `TOUTES_CLES`, `colonnesActives`, sélecteur, `thead`, cellules) dans Documents, Études, Incohérences, Audit, Types ; recherche + réinitialisation ×3. Déjà divergé : `useRecadrerPage` absent d'Audit et d'Incohérences, pourtant paginées. → `useColonnes`, `EnTetesColonnes`, `ChampRecherche`. ●●●
- **Quatre façons de réinitialiser une modale** (`cleOuverture`, `dejaOuverte`, remise à zéro manuelle, rien) alors que `ModaleStatut` fait déjà `{ouvert && <Modale key=… />}`. → généraliser (≈ 30 lignes en moins). ●●●
- **`lister*` et hooks de liste recopiés** : chaque fonction réénumère les clés du filtre alors que `queryString(filtres)` suffit ; alias `FiltresX` = `ParamsX` ; quatre hooks identiques. → `useListePaginee`. ●●●
- `details.errors[]` extrait à deux endroits (`EtudeDetailPage.tsx:629`, `ParametresPage.tsx:284`) ; `EditeurJson` resynchronisé par un effet qui écrase une saisie non enregistrée (`EtudeDetailPage.tsx:484`) ; `/auth/me` demandé deux fois au retour SSO (`AuthCallbackPage.tsx:174`) ; petites dérivations recopiées (numéro de CC, `etude_numero ?? #id`, e-mail ≠ libellé, double bouton « Réessayer » dans `ProtectedRoute`).

**Entre les trois piles**
- **Libellés triplés et divergents** : statuts de document, provenance (« admin ETIC Docs » / « Saisie admin »), natures d'incohérence (« Identifiant d'étude déjà attribué » / « Identifiant en double »…), titres d'erreur (« non conforme » / « à corriger »). → faire servir le libellé par l'API, ou étendre `test_contrat_carte.py` aux tables de libellés de la carte ; harmoniser les textes dans tous les cas. ●●●
- **La carte réécrit la règle de nommage** dans ses messages `invalid_deal_name` / `study_number_mismatch` alors que le serveur compose déjà un message plus précis. → `erreur.message || repli`, comme les autres cas du même `switch` (`hubspot-card/.../erreurs.tsx:94-127`). ●●●

**Tests et CI**
- POST signé vers la carte recopié 13 fois dans 9 fichiers → fixture `requete_carte` ; `route_token`/`route_introspect`/`_liaison`/`_carte`/constantes de route redéfinies dans plusieurs fichiers ; `test_carte.py:450` couvert strictement par `test_resynchronisation.py:361` ; six tests de `test_auth_carte_droits.py:156-265` à paramétrer ; `router.test.tsx` recopie l'arbre de routes (une route ajoutée au vrai routeur échappe au test) et deux aides de `rendu.tsx`.

## 3. Code mort à retirer

**Backend** (●●● sauf mention)
- `EticMembersClient.officiers()` (`auth/etic_members.py:699`) — aucun appelant ; mettre `ARCHITECTURE.md` §5.1 à jour.
- Paramètres jamais passés : `verifier_requete_carte(secret=, tolerance_secondes=)` et sa valeur de retour ignorée (`hubspot_signature.py:179`), les 4 paramètres du constructeur `EticMembersClient`, `creer_engine(**options)`, `taille_max*` de `LimiteTailleCorpsMiddleware`, `request is None` de `mesurer`, `description` de `DriveClient.televerser`, branche `niveau is None` de `configure_logging` (et 2ᵉ appel dans `lifespan`).
- `IdentiteHubSpot.portal_id` et `PARAM_PORTAL_ID` ; défense `isinstance(dict, list, bool)` dans `_texte` ; sentinelle `_JamaisLevee` (`drive.py:617` — `except ():` est valide) ; 7 entrées redondantes de `PLACEHOLDERS_SECRETS` ; champs de contrat jamais lus (`first_name`, `last_name`, `token_type`).
- Table statut → code (`core/errors.py:199`) : 409/429/501/502 inatteignables (et `CODE_RATE_LIMITED`), **405 absent** → un 405 sort en `internal_error`. Ajouter 405, retirer le reste.
- `parametres.obtenir` — aucun appelant, même dans les tests. `DriveClient.lister` — tests seulement.
- Annuaire : `PageMembres._brut`, `Officiers.mandate_year`, `ttl_cache` ; filtres de `membres()` jamais passés (●●○ : la docstring assume un reflet complet du contrat) ; enrichissement `_preciser` des messages d'erreur, lu par personne (ou le journaliser).
- Relations ORM jamais parcourues : `Etude.json_etude`, `.documents`, `.convention_cadre` (alors que `alignement_hubspot.py:88` fait `db.get(...)`), `TypeDocument.documents`, `Balise.type_document` (●●○).
- **Index `ix_etudes_json_schema_version`** : aucun filtre, sélectivité nulle, coûte à chaque écriture de la table la plus réécrite → migration 0007.
- `session_disponible()` et 6 contrôles d'un cas impossible, retraits de clés en double dans `ouvrir_session`, `purger_session` rappelé après `fermer_session` (●●○).

**API carte**
- **`GET /carte/documents` et le repli `?? chargerDocuments()`** : compatibilité croisée morte, `/carte/contexte` renvoie toujours `documents`. → retirer route, client, nullabilité (tests à basculer sur `/contexte`).
- **Réponses de carte surdimensionnées** : `/contexte` renvoie tout le JSON d'étude, la carte n'en lit que les ids d'intervenants ; `EtudeOut` (1 champ lu sur 7), `IncoherenceOut` (3 sur 10, dont `etude_numero` qui coûte une requête), `FraicheurOut` (seuil lu en base, jamais affiché), `DocumentOut` (6 champs jamais lus × 200). Effet de bord : un JSON non conforme fait basculer **toute** la carte en « Opération refusée ». → schémas minces dédiés à la carte. `message`, `hubspot_deal_id`, `etude_id` servis mais jamais lus ; `documents` calculés dans la branche sans étude pour rien.

**Frontend et carte**
- `APP_ENV` jamais lu (le « badge d'environnement » annoncé n'existe pas) ; `--root-types` dans `gen-api.mjs` (62 alias jamais utilisés) ; `api.delete`, `estAuthentifie`, `modifier` de `useParametresListe`, `basculer` de `useLigneDepliee`, variantes `danger` de `Button`/`Badge`, `onReinitialiser` de `PageBoundary`, `lienDrive` ; 9 types exportés sans importeur ; `PorteurDePermissions` = `Pick<Me, …>`.
- Carte : props `actions` / `peutEcrire` transmises sans être lues (réserve Lot 2 commentée — à arbitrer), `peutOuvrirAdmin` qui refiltre un lien déjà filtré, états `documents*` stockés alors que dérivés de `contexte`, `StatutDocument | string` qui réduit le type à `string` et neutralise le test de contrat, dépendance `jiti` inutile.

**Outillage**
- Marqueur pytest `integration` jamais utilisé (et description fausse) ; runner anyio isolé dans `test_drive.py` ; `S101` ignoré pour une famille non sélectionnée ; `vi.restoreAllMocks()` en double de `restoreMocks: true` ; `.gitignore` de `frontend/` et `hubspot-card/` presque entièrement couverts par la racine ; healthchecks déclarés deux fois (image et compose) avec des réglages différents.

## 4. CI, Docker, vitesse des tests

- **CI lancée deux fois** sur toute branche avec PR (`push: ["**"]` + `pull_request`, groupes de concurrence distincts) → `push: [main]` + `pull_request`. ●●●
- Job « Vulnérabilités » : deux `npm ci` complets pour un `npm audit` qui ne lit que le lockfile (vérifié). ●●●
- Job « Contrat d'API » : `tsc -b` refait ce que fait le build du job 4 ; jobs 2 et 5 installent `.[dev]` sans en avoir besoin ; `pip install --upgrade pip` ×4. ●●○
- `backend/Dockerfile:34-39` : `COPY app` avant `pip install .` → toute modification du code réinstalle les dépendances ; le paquet est en plus copié deux fois (site-packages + `/srv`). → installer les seules dépendances d'abord, puis `COPY . .`. ●●○ (image non construite)
- Tests : double vidage des tables par test (−0,6 s, 5 %) ; analyse AST de `app/` refaite par 3+ tests (−0,3 à 0,5 s) ; `environment: "jsdom"` imposé aux 7 fichiers de logique pure. Gains modestes : la suite est déjà rapide.

Durées : backend 801 tests en 12,4 s (7,3 s avec `-n auto`), aucun test > 0,2 s ; frontend 131 tests en 5,0 s.

## 5. À trancher avant d'agir

1. **Compatibilité ETIC Members 1.x** (`etic_members.py:137,216,312`, `refresh_token` optionnel, colonne nullable) : le dépôt frère est en 2.0 ; si la production l'est aussi, la branche 1.x et ses conditionnelles peuvent partir. Non vérifiable depuis le dépôt.
2. **Aiguillage « carte » de la garde unique** (`resoudre_principal`, `requete_signee_hubspot`) : aucune route admin n'est appelée par la carte ; c'est un choix de conception affiché (« garde unique des deux surfaces »).
3. **Routes sans consommateur interne** : `GET /etudes/export` (MET-12, consommateur externe), `GET /etudes/{id}/contexte` (GEN-01, Lot 2) — à garder ; `GET /types-document/{id}` — supprimable. Balises embarquées dans `TypeDocumentOut` jamais lues par le front, qui refait `GET …/balises` : garder l'un des deux.
4. **Fusion `/aligner-etude` + `/rattacher-etude`** en une route `/carte/corriger`, et renvoi du contexte complet par les écritures de la carte (un aller-retour de moins) — change le contrat de la carte.
5. **Symboles réservés au Lot 2** (`roles_hubspot.nom_interne_hubspot` et consorts, `transition_autorisee`, `est_numero_valide`) : supprimer ou étiqueter « API Lot 2 ».
6. **Index `(action, horodatage)`** sur le journal d'audit : à décider sur des volumes observés.

## 6. Vérifié sans constat

Pas de N+1 (listes en `joinedload`/`selectinload`, numéros d'étude résolus en une requête) ; pas de `len(query.all())` ni de pagination en mémoire ; index d'expression et GIN utilisés par les filtres ; `/carte/contexte` en un seul aller-retour, sans polling ni cascade ; debounce de 300 ms sur toutes les recherches ; clés de liste stables ; toutes les dépendances Python et npm utilisées (hors `jiti`) ; tous les jetons CSS référencés ; bundle unique de 127 kB gzip (découpage par route sans intérêt) ; image frontend multi-étapes ; caches pip/npm actifs en CI ; aucun appel réseau réel ni `sleep` dans les tests ; middlewares, CORS, chiffrement des jetons, caches bornés et signature HubSpot sans surcoût. Aucun code d'exigence du cahier des charges dans l'UI livrée (front et carte).

---

## 7. Suivi du 19/09/2026 — corrections appliquées

Toutes les corrections sont dans l'arbre de travail, non commitées. Vérifications finales : backend
851 tests verts (12 s, 5,8 s avec `-n auto`), ruff et format propres ; frontend 134 tests, lint,
typecheck et build verts (126 kB gzip) ; carte : typecheck et lint verts ; `openapi.gen.ts`
régénéré et stable.

**Arbitrages de Lino**
- ETIC Docs et ETIC Members sont toujours en dernière version : aucun code de compatibilité. Compat
  ETIC Members 1.x supprimée, `jeton_rafraichissement_chiffre` en NOT NULL (migration 0007).
- Aiguillage « carte » de la garde admin supprimé.
- Contrat de la carte : réponses minces dédiées, `/carte/documents` retiré, les écritures renvoient
  le contexte, `/carte/aligner-etude` + `/carte/rattacher-etude` fusionnées en `/carte/corriger`.
- Libellés servis par l'API (`core/libelles.py`), affichés tels quels par la carte et l'admin ; les
  tables des filtres de l'admin sont vérifiées mot pour mot par `test_libelles.py`.
- `liaisons_compte.derniere_utilisation_at` supprimée (migration 0007).
- Balises retirées de la liste des types (`GET …/balises` conservé).
- Rien de ce qui prépare le Lot 2 n'est supprimé (helpers de rôles, `transition_autorisee`,
  `est_numero_valide`, `parametres.obtenir`, `DriveClient.lister`, relations ORM, routes de contexte
  et de type, props réservées de la carte).
- CI déclenchée sur `push` de toutes les branches, `pull_request` retiré.

**Au-delà du rapport**
- Plus aucun SQL synchrone sur la boucle d'événements : 18 routes passées en `def`, les routes qui
  attendent un service externe regroupent leurs étapes base en threadpool ;
  `test_auth_boucle_evenements.py` le vérifie (contrôlé par mutation).
- Budget de rejeu de 8 s aussi sur l'annuaire ; `aclose`/`async with` des clients HubSpot et annuaire
  supprimés ; constantes de transport partagées déplacées dans `integrations/base.py`.
- Lien de liage servi directement dans le 401 `account_link_required` (route `/carte/liaison/demarrer`
  supprimée) ; `CODE_RATE_LIMITED` retiré (aucun émetteur) ; 405 traduit en `invalid_request`.

**Changements de comportement visibles**
- Libellés harmonisés : provenance « Saisie dans l'admin », « Identifiant d'étude déjà attribué »,
  « Type de contrat incohérent », titre d'erreur « Nom de transaction non conforme », statuts
  « Brouillon / Envoyé / Signé », acteurs d'audit « Membre / Système ».
- `/carte/corriger` répond `409 conflict` quand aucune correction n'est proposable (y compris si
  l'identifiant a été pris entre l'ouverture de la carte et le clic) ; un refus levé pendant
  l'écriture garde son code précis.
- `lien_admin` n'est servi qu'aux comptes `manage`, la correction qu'aux comptes `write`.
- Une écriture qui ne change rien ne fait plus avancer `updated_at` (horodatage tenu par la base).

**Constat de l'audit infirmé** : `jiti` n'est pas mort — `hs project lint` (CLI 8.13.0) exige qu'il
soit déclaré dans `package.json` (note de `hubspot-card/README.md`). Son retrait a été annulé.

**Mesures** : resynchronisation 8 → 7 requêtes SQL et 2 → 1 appel HubSpot ; création d'étude 10 → 8 ;
liste des types 2 → 1 ; tri de l'audit sur PostgreSQL 18 (50 000 lignes) : `Seq Scan` + `Sort` →
`Index Scan Backward`.

**Reste à faire (humain)**
1. Redéployer le backend (migration 0007 comprise), **puis** la carte (`hs project upload`) : le
   nouveau contrat de la carte n'est pas rétrocompatible.
2. Recette sur le portail : liage direct depuis l'écran de liage, création sans rechargement,
   correction via `/carte/corriger`, lien admin visible des seuls comptes `manage`, libellés en clair,
   étude au JSON non conforme toujours affichée.
3. Déclarer à nouveau les contrôles CI requis si GitHub ne les rattache plus sans `pull_request`.
4. Choisir l'index `(action, horodatage)` du journal d'audit sur des volumes observés.
