# Carte HubSpot ETIC Docs

Projet développeur HubSpot (app privée + UI Extension React) affichant la carte **ETIC Docs** sur
la fiche **Transaction**.

Références : `CAHIER_DES_CHARGES.md` §6.1 et §7 (périmètre), §4.3 (identité), §12 (charte) ;
`ARCHITECTURE.md` §5.2, §7 et §9.

---

## Installation et déploiement

### 1. Installer le CLI HubSpot

```bash
npm install -g @hubspot/cli@latest      # version utilisée au dernier contrôle : 8.14.0
hs --version
```

### 2. Authentifier le compte

```bash
hs account auth
```

Ouvre le navigateur, demande de choisir le portail ETIC et enregistre la configuration.

> **Emplacement du fichier — vérifié sur le poste de développement (CLI 8.13.0).** Le CLI écrit
> `~/.hscli/config.yml`, un fichier **global à l'utilisateur**, et *non* un `hubspot.config.yml`
> dans le dossier du projet comme le faisaient les versions ≤ 6. Il contient une **clé d'accès
> personnelle**. La ligne `hubspot.config.yml` du `.gitignore` de ce dossier est donc devenue
> sans objet — elle est conservée par sécurité, au cas où une commande produirait encore un
> fichier local. **Aucun secret HubSpot ne transite par le dépôt.**

> **Sous WSL.** Installer et authentifier le CLI **côté WSL**, pas côté Windows : le dépôt est sur
> le système de fichiers Linux et `src/app/cards/node_modules` contient des binaires Linux.
> Attention, `/mnt/c/Program Files/nodejs/` peut figurer dans le `PATH` WSL : vérifier
> `which npm` (attendu : un chemin nvm/Linux) **avant** l'installation globale.

### 3. Installer les dépendances de l'extension

```bash
cd hubspot-card
hs project install-deps
```

C'est la commande officielle : elle installe les dépendances de **chaque** composant du projet
qui porte un `package.json` (ici `src/app/cards/`), sans avoir à connaître l'arborescence. Un
`npm ci` reste possible, mais **uniquement depuis `src/app/cards/`** — il n'y a pas de
`package.json` à la racine de `hubspot-card/`.

### 4. Développement local

```bash
scripts/carte-locale.sh start          # depuis la racine : backend local, local.json, hs project dev
scripts/carte-locale.sh stop           # à la fin : arrête les trois, retire local.json
```

Une seule carte locale sur le poste (ports fixes, une session `hs project dev`) : lancée depuis
un autre checkout, `start` attend son arrêt (`CARTE_ATTENTE` secondes, 240 par défaut).

`start` lance `hs project dev --project-account <compte> --testing-account <compte>` détaché
(`--account` n'existe pas pour cette commande), journal dans `$TMPDIR/etic-docs-carte/hs.log`.
Sans `stop`, tout s'arrête seul quand la session Claude (ou le terminal) qui a lancé `start` se
termine. Voir
la carte rendue dans une fiche : skill `/voir-carte` (contrôle de fin de fonctionnalité).

Sert la carte depuis le poste local dans un portail — le **compte de test développeur**
(`hs account list` le marque `[test account]`), jamais 8632125. HubSpot exige un upload sur ce
compte avant : `/deployer-carte dev`. Au premier upload, l'app y est créée : l'installer et poser
la carte comme en production (§ 6 et 7).

**Backend local.** Sans redirection, la carte appelle le backend de `config.ts`, la production,
qui refuse les requêtes signées par l'app du compte de test. `scripts/carte-locale.sh start`
écrit `src/app/local.json` (ignoré par git), que le serveur de `hs project dev` lit
([Fetching data][fetch-local]) pour rediriger `hubspot.fetch()`, par origine :

```
carte → local.json → relais :8022 → API :8021 (SQLite, AUTH_MODE=mock, API HubSpot du compte de test)
```

Le relais tient le rôle de HubSpot : le serveur de dev n'ajoute ni `portalId` ni `userId` et ne
signe pas la requête, le relais ajoute l'identité d'un utilisateur local et signe avec le secret
de l'app du compte de test. La signature est donc vérifiée comme en production (le portail, lui,
est celui que déclare le relais) ; ETIC Members n'est jamais appelé (liaison posée à l'initialisation, droits du membre
de démo par `X-Mock-*`). Détail : `backend/scripts/carte_locale.py`.

Secrets : `.env.carte-test.local` à la racine du checkout principal (ignoré par git, `chmod 600`),
pris dans le compte de test → Development → Projects → `etic-docs` → app ETIC Docs → Auth :

```
HUBSPOT_PORTAL_ID=<identifiant du compte de test>
HUBSPOT_APP_SECRET=<Client secret>
HUBSPOT_PRIVATE_APP_TOKEN=<Access token>
```

La base locale (`$TMPDIR/etic-docs-carte/carte.db`) est gardée d'un `start` à l'autre ;
`start --reinit` la recrée vide. Les études s'y créent depuis la carte (« Créer l'étude ») sur
des transactions du compte de test aux noms conformes ; Google Drive n'y est pas branché : la
génération de documents y échoue.

[fetch-local]: https://developers.hubspot.com/docs/apps/developer-platform/add-features/ui-extensions/fetching-data

### 5. Contrôles avant upload

Procédure complète, avec ses garde-fous (checkout principal sur `main`, `hubspot-card/` sans
modification non commitée, contrat backend déjà poussé) : skill `/deployer-carte`.

```bash
scripts/verifier.sh backend carte   # depuis la racine : tsc, eslint, prettier --check et vitest de
                                    # la carte, et test_contrat_carte (client confronté à l'API)

cd hubspot-card
hs project lint --install-missing-deps=false   # linter officiel HubSpot, n'installe rien
hs project validate --account 8632125          # validation de schéma — compte authentifié requis
```

Ni `lint` ni `validate` ne modifient de fichier ni ne créent de build.

### 6. Uploader et déployer

```bash
cd hubspot-card
hs project upload --account 8632125 -m "$(git rev-parse --short HEAD)"
```

L'auto-deploy est actif : un build réussi part **directement en production**, sans
`hs project deploy` (qui ne sert qu'à redéployer un ancien build). Le message `-m` rattache le
build au commit ; l'upload envoie le dossier tel qu'il est sur le disque, d'où l'exigence d'un
arbre commité. Un build réussi ne prouve pas le rendu : le SDK
accepte des propriétés que HubSpot ignore à l'affichage — vérifier sur une fiche Transaction.

### 7. Poser la carte sur la fiche Transaction

Un upload **ne fait pas apparaître une carte** : chacune doit être ajoutée à la vue. L'app en a
deux, que la bibliothèque nomme **Étude ETIC Docs** (la **carte d'étude**,
`etic-docs-etude-hsmeta.json`, colonne du milieu) et **Documents ETIC Docs** (l'**aperçu des
documents**, `etic-docs-card-hsmeta.json`, barre latérale droite). HubSpot veut un titre unique
par carte de l'app, comparé aussi au build déjà déployé : l'ancienne carte unique, qui s'appelait
« ETIC Docs », interdit ce titre à une nouvelle carte.

Les uploads se font depuis un worktree aussi : `hubspot-card/.hsignore` ancre les règles
d'exclusion de la CLI sur le projet (sans lui, tout chemin sous `.claude/worktrees/` est exclu).

**Carte d'étude, colonne du milieu** — à faire dans **chaque vue** de transaction utilisée
(HubSpot n'affiche pas une carte nouvelle dans une colonne du milieu déjà personnalisée) :

1. Ouvrir une fiche Transaction → **Personnaliser la fiche**, puis choisir la vue.
2. Dans la colonne du milieu, choisir l'onglet qui portera la carte : un onglet existant
   (« Aperçu », par exemple) ou un **onglet personnalisé** (« Étude ») — une vue a **cinq
   onglets au plus**.
3. **+** → bibliothèque de cartes, filtrer par **App**, sélectionner **Étude ETIC Docs** (la
   carte d'étude, emplacement onglet).
4. La placer, de préférence seule sur sa ligne : elle profite de toute la largeur.
5. Enregistrer. La carte apparaît sur **toutes** les transactions de cette vue.

**Barre latérale droite** — même parcours, la carte **Documents ETIC Docs** (emplacement barre
latérale) placée dans la **colonne de droite**.

---

## État du déploiement

Depuis le 2026-10-21, la carte est **deux cartes** (carte d'étude au milieu, aperçu des documents à
droite) ; ce qui suit relate l'historique du déploiement de l'ancienne carte unique.

| | |
|---|---|
| **Portail** | **portail ETIC de production** (et non un compte de développeur de test) |
| **Upload du projet** (`hs project upload`) | ✅ réussi |
| **Carte visible sur la fiche Transaction** | ✅ **colonne de droite** — emplacement `crm.record.sidebar` |
| **Chaîne de données carte → backend** | ⛔ **la carte s'affiche mais reste en erreur** — voir « Diagnostic » ci-dessous |

**Ce que cela prouve — et c'est le point important.** Les app cards privées construites via les
projets développeur **fonctionnent sur l'abonnement réel d'ETIC**, à l'emplacement barre latérale.
C'est un résultat empirique obtenu sur le portail de production, pas sur un compte de test.

**Ce que cela ne prouve pas.** Qu'une carte s'affiche ne veut pas dire qu'elle **affiche les
données**. Quatre écarts séparaient la carte de son API ; tous sont corrigés côté dépôt, et
**aucun ne se voit tant que le backend n'est pas redéployé** :

1. **identité** (2026-09-06) — le backend cherchait `hubspot_user_id`, HubSpot ajoute `userId`,
   `portalId`, `userEmail` et `appId` à la query string de chaque `hubspot.fetch()`. Signature
   valide, identité introuvable, `401` (`INTEGRATIONS.md` §1.4) ;
2. **droits** — `/authz/permissions` d'ETIC Members résout désormais les droits du compte lié,
   et la carte les reçoit dans `permissions` (AUTH-06, `INTEGRATIONS.md` §2.3) ;
3. **liage** — la finalisation exigeait un cookie de session sur une requête relayée par HubSpot,
   qui n'en porte jamais : elle passe par un jeton à usage unique (AUTH-05, ci-dessous) ;
4. **contrat** — `api/types.ts` décrivait des champs que l'API n'a jamais servis (fraîcheur,
   intervenants, familles de documents). Le miroir est aligné et tenu par un test de contrat.

Un cinquième écart, côté backend, est la **cause probable du blocage actuel** : la vérification
de la signature v3 ne décodait pas l'URI comme HubSpot le fait avant de signer (voir « Signature
v3 : l'URI signée est décodée » ci-dessous). Son correctif est en cours dans le dépôt ; il faut le
**redéployer avant de revérifier la chaîne de données**.

**Création d'étude et incohérences (cahier §5.1.1)** : l'état vide (HUB-06) porte le bouton
**« Créer l'étude »** pour un gestionnaire — la carte n'envoie que l'identifiant de la transaction,
le serveur lit le nom et le type de contrat dans HubSpot et crée au besoin la convention cadre d'un
bon de commande. Une incohérence entre l'étude et sa transaction (identifiant en double, transaction
renommée, type de contrat contradictoire) s'affiche en bandeau d'erreur : la carte reste lisible,
ses actions d'écriture disparaissent, et le bandeau s'efface au rechargement qui suit la correction
dans HubSpot. Rien n'est jamais corrigé sans action de l'utilisateur : quand HubSpot est déjà juste,
le serveur propose sous le bandeau une correction (`correction` du contexte) — renuméroter l'étude,
changer son type, ou la rattacher à cette transaction —, bouton libellé par le serveur, visible avec
`eticdocs.write`. L'étude reprend alors ce que porte HubSpot ; elle ne le contredit jamais.

**Depuis** : « Rafraîchir la synchro » (HUB-04) n'est plus un stub — elle resynchronise réellement
le bloc Personnes depuis HubSpot et met la fraîcheur à jour (MET-09). Un renommage de la transaction
lui répond `study_number_mismatch`, que la carte rend déjà dans son écran dédié (MET-15).

**La carte n'est pas une fonctionnalité livrée tant que la ligne « chaîne de données » n'est pas
✅ sur le portail.**

---

## Diagnostic — la carte s'affiche mais reste en erreur

**État constaté au portail.** C'est le point de blocage courant. La carte respecte NFR-06 : elle
n'affiche jamais d'erreur brute, donc **le titre affiché est l'information de diagnostic**.
Le tableau ci-dessous le traduit en cause et en correction.

| Titre affiché par la carte | Code backend | Cause | Correction |
|---|---|---|---|
| **Session non reconnue** | `unauthenticated`, `details.raison = signature_absente` / `signature_invalide` / `horodatage_*` | **Signature v3 rejetée.** Backend qui ne décode pas l'URI avant de la signer (ci-dessous — cause probable de l'état actuel), `HUBSPOT_APP_SECRET` absent ou faux côté backend (c'est le **secret client** de l'app privée, pas le jeton d'accès), ou reverse proxy qui n'écrase pas `X-Forwarded-Proto` / `X-Forwarded-Host` — l'URI reconstruite diffère alors de l'URI signée. | Redéployer le backend corrigé ; action humaine n°2 ; pour le proxy, `INTEGRATIONS.md` §1.3. |
| **Session non reconnue** | `unauthenticated`, `details.raison = identite_hubspot_absente` | **Signature valide, identité introuvable.** Le backend lit `userId` / `portalId` / `userEmail` dans la query string ; un backend antérieur au 2026-09-06 cherchait `hubspot_user_id`. | Redéployer un backend à jour. Ne **jamais** ajouter de repli sur un en-tête ou sur le corps (`INTEGRATIONS.md` §1.4). |
| **Session non reconnue** | `unauthenticated`, `details.raison = identite_hubspot_ambigue` | **Signature valide, identité en double.** `userId`, `portalId` ou `userEmail` figure plusieurs fois dans la query string : la carte en a posé un elle-même dans l'URL passée à `hubspot.fetch()`. | Retirer ce paramètre de l'appel de la carte : c'est HubSpot qui les ajoute (`INTEGRATIONS.md` §1.4). |
| **ETIC Docs indisponible** | `reponse_illisible` | Échec **avant** toute réponse : URL hors `permittedUrls.fetch`, backend injoignable, timeout (15 s), ou réponse non-JSON (page d'erreur du reverse proxy). Le message affiché est neutre ; la cause technique est dans les traces (ci-dessous). | Vérifier que `https://docs.etic-insa.com/api/v1/carte` répond, et que `config.ts` et `permittedUrls.fetch` coïncident. Action humaine n°4. |
| **ETIC Docs indisponible** | `internal_error` | Erreur interne du backend. | Logs du conteneur `api` ; réessayer. |
| **Compte ETIC Docs non lié** | `account_link_required` | **Ce n'est pas une panne** : AUTH-05, l'utilisateur HubSpot n'est associé à aucun compte ETIC Members. C'est l'état normal au premier affichage. | Dérouler le liage de compte depuis la carte (voir « Liage de compte » ci-dessous). |
| **Liaison de compte à revoir** | `account_link_stale` (409) | La liaison désigne un membre qu'ETIC Members ne connaît plus (supprimé). Ni une panne — la carte ne propose pas de réessayer — ni un liage à faire : un nouveau liage est refusé tant que l'ancienne liaison existe. La carte invite à écrire au contact de support de l'app. | Un administrateur ETIC Docs retire la liaison orpheline ; l'utilisateur refait ensuite le liage depuis la carte. |
| **Compte ETIC Members désactivé** / **Compte ancien membre** | `account_disabled`, `account_alumni` | Le compte lié est `disabled` ou `alumni` dans l'annuaire : ETIC Docs n'applique aucun droit à un compte inactif (AUTH-06). | Statut du membre, côté ETIC Members. |
| **Accès refusé** | `forbidden` | Le compte ETIC Members lié n'a pas `eticdocs.read` (lecture) ou `eticdocs.write` (création, resynchronisation). | Droits côté ETIC Members (AUTH-06). |
| **Nom de transaction non conforme** | `invalid_deal_name` | MET-14 — le `dealname` ne commence pas par 4 chiffres. La carte affiche le message du serveur, qui cite le nom et la règle. | Renommer la transaction (« 0421 - … »). |
| **Transaction renommée** | `study_number_mismatch` ; bandeau d'incohérence `numero_divergent` | MET-15 — la transaction a été renommée et ne désigne plus l'identifiant de l'étude. | Si HubSpot est juste : bouton de correction sous le bandeau (renuméroter l'étude, `eticdocs.write`). Sinon : corriger le nom de la transaction dans HubSpot, puis recharger. Jamais corrigé sans action de l'utilisateur. |
| **Opération refusée** | `conflict`, `validation_error` | Refus métier attendu (donnée manquante, analyse pas prête, étude incohérente, confirmation due) : la carte affiche le message rédigé par le serveur, sans renvoi au support — elle vient de relire ce qui en est cause. Un refus pour incohérence (`conflict` de raison `etude_incoherente`, `study_number_mismatch`, `contract_type_mismatch`) fait relire le contexte : le bandeau apparaît et les écritures se retirent. | Lire `error.message` et `error.details` dans les logs du conteneur `api`. |
| **Opération refusée** | `invalid_request`, `json_schema_invalid`, `invalid_status_transition`, `payload_too_large` | Refus du serveur sans écran dédié : la carte affiche le message rédigé par le serveur et invite à écrire au support s'il persiste. La carte n'envoyant que l'identifiant de la transaction, ces refus signalent un état inattendu des données. | Lire `error.message` et `error.details` dans les logs du conteneur `api`. |

**États sans erreur, mais sans action.** Sur une transaction sans étude, l'état « Aucune étude
ETIC Docs » dit pourquoi le bouton « Créer l'étude » manque :

| Texte affiché | Cause | Conduite |
|---|---|---|
| « La création d'une étude est réservée aux gestionnaires ETIC Docs. » | Le compte lié n'a pas `eticdocs.write`. | Droits côté ETIC Members. |
| « La création est suspendue tant que l'incohérence signalée ci-dessus n'est pas levée… » | Le compte a `eticdocs.write`, mais une incohérence est ouverte (identifiant déjà attribué, type contradictoire) : aucune écriture tant qu'elle court. | Appliquer la correction proposée si elle est affichée, sinon corriger la transaction dans HubSpot et recharger. |

**Liste de documents incomplète.** La carte reçoit au plus 200 documents, les plus récents
(`documents.tronque` et `documents.total` dans la réponse). Au-delà, un avis dit combien sont
affichés sur combien, avec un lien vers l'étude dans l'admin pour un compte `eticdocs.manage`.

### Signature v3 : l'URI signée est décodée

HubSpot calcule la signature v3 sur l'URI **après avoir décodé** certains caractères
percent-encodés : `%3A` `%2F` `%3F` `%40` `%21` `%24` `%27` `%28` `%29` `%2A` `%2C` `%3B`
(documentation HubSpot « Validating requests »). Le backend doit appliquer le même décodage
avant de recalculer la signature. Or `hubspot.fetch()` ajoute `userEmail=…%40etic-insa.com` à
**chaque** appel : un backend qui signe la query string brute rejette donc toutes les requêtes de
la carte, liage compris, en `401 signature_invalide`. C'est la **cause probable** de la ligne
« Chaîne de données » ⛔ ci-dessus.

Le correctif est en cours côté backend (`app/auth/hubspot_signature.py`). **Le redéployer avant
de revérifier la chaîne de données** : tant qu'il n'est pas en production, une « Session non
reconnue » ne dit rien des autres causes du tableau.

### Liage de compte (AUTH-05) — ce qui se passe réellement

Une requête de carte et une session de navigateur ne se rencontrent jamais : `hubspot.fetch()`
est relayé par les serveurs de HubSpot, **sans cookie**. Le liage passe donc par un jeton :

1. la requête **signée** d'ouverture de la carte est refusée (`account_link_required`) : le
   backend enregistre l'identité HubSpot que la signature vient d'établir — identifiant et
   e-mail HubSpot — et joint à son refus un lien (`details.url_liage`) dont le jeton ne porte
   qu'un nonce : rien de personnel dans l'URL. L'écran de liage (`EtatLiageRequis.tsx`)
   l'affiche sans autre appel ;
2. l'utilisateur ouvre ce lien **dans un onglet** (`Link` externe) — le SSO n'est pas
   embarquable en iframe. L'ouverture consomme le jeton : il ne sert qu'une fois, garanti par
   la base ;
3. au retour du SSO, l'onglet affiche une **page de confirmation** : l'utilisateur HubSpot à
   lier (son e-mail, l'identifiant en complément) et le compte ETIC Members connecté. **Rien
   n'est lié** avant le bouton « Lier » ; « Annuler » abandonne. Ne confirmer que si l'on vient
   de lancer le liage soi-même : un lien transmis par quelqu'un d'autre lierait **son** compte
   HubSpot au vôtre ;
4. après « Lier », l'onglet affiche « Compte lié » ; de retour sur la fiche, « J'ai lié mon
   compte » recharge la carte. C'est le backend qui dit si le liage a pris — la carte ne le
   suppose jamais.

Le lien vaut 5 minutes et ne sert qu'une fois ; la page de confirmation reste valable
10 minutes. Un lien périmé ou déjà ouvert se remplace en rouvrant la fiche.

### Où lire la cause technique

Le corps de la réponse 401 porte `error.details.raison` : c'est **lui** qui départage les deux
causes d'une « Session non reconnue » ci-dessus. Il se lit dans l'onglet réseau du navigateur, sur
la réponse du proxy `hubspot.fetch()`, ou côté serveur en rejouant l'appel :

```bash
# Signature volontairement fausse : prouve seulement que l'API répond et lit son secret.
curl -s -o /dev/stdout -w '\n%{http_code}\n' \
  'https://docs.etic-insa.com/api/v1/carte/contexte?hubspot_deal_id=TEST' \
  -H 'X-HubSpot-Signature-v3: peu-importe' \
  -H "X-HubSpot-Request-Timestamp: $(date +%s)000"
# Attendu : 401 avec raison=signature_invalide (et non signature_absente, ni une page HTML du proxy).
```

La carte journalise en outre chaque échec via le `logger` du SDK (`api/client.ts`). Ces traces sont
consultables **dans la fiche de l'app privée du portail** :

```
app.hubspot.com/private-apps/{portalId}/{appId}
```

C'est le seul endroit qui distingue une **URL absente de `permittedUrls.fetch`** d'une **panne du
backend** : côté utilisateur, les deux produisent le même « ETIC Docs indisponible ».

> Rappel de lecture des traces : un `warn` sur un 4xx est **attendu** (refus métier, compte non
> lié). Seul un `error` — 5xx ou requête injoignable — signale une panne.

## Diagnostic — la carte est lente

Le temps d'affichage additionne trois coûts : le chargement de l'extension par HubSpot, le relais
de chaque `hubspot.fetch()` par les serveurs de HubSpot, et le traitement par l'API. Les deux
derniers sont mesurés.

- **Côté carte** : tout appel de plus de 1,5 s produit un `warn` « lent » dans les traces de l'app
  privée (même emplacement que ci-dessus). Il donne la durée vue par la carte, le chronométrage du
  serveur et l'identifiant de requête.
- **Côté serveur** : chaque réponse de la carte porte l'en-tête `Server-Timing`, et les logs du
  conteneur `api` une ligne `carte.chronometrage`, étape par étape :

| Étape | Ce qu'elle couvre |
|---|---|
| `signature` | Vérification de la signature HubSpot v3 |
| `liaison` | Résolution du compte lié, en base (rapprochement automatique la première fois) |
| `droits` | `/authz/permissions` d'ETIC Members, en cache 30 s par membre |
| `coherence` | Relecture de la transaction dans HubSpot (bornée à 4 s), puis mise à jour des incohérences |
| `lecture` | Étude, JSON d'étude et documents, en base |
| `correction` | `/contexte` : correction proposée, en base — seulement s'il y a des incohérences ouvertes et un compte `eticdocs.write`, après `coherence` |
| `noms` | `/contexte` : noms des intervenants, lus dans HubSpot — **en même temps** que `coherence` |
| `total` | Du début de la vérification de signature à la fin du traitement |

Chaque ligne `carte.chronometrage` porte sa `route`. `resume` (carte de la barre latérale) n'a
que `signature`, `liaison`, `droits` et `lecture` (étude et documents) : ni `coherence`, ni
`noms` — elle ne lit rien dans HubSpot. `phasage` (lu au premier affichage de l'onglet Phasage,
puis toutes les 6 s pendant une analyse) n'a, de même, que `lecture` après la garde.

Dans `/contexte`, la relecture de la transaction (`coherence`) et celle des noms (`noms`) partent
ensemble, après la lecture en base qui donne les intervenants : leurs durées se recouvrent, et la
somme des étapes dépasse alors `total`. Une ouverture de fiche fait **deux** `hubspot.fetch()`,
en parallèle : `/contexte` (carte du milieu) et `/resume` (carte de droite).

Lecture : si la durée vue par la carte dépasse largement le `total` du serveur, le temps se perd
dans le relais HubSpot, hors de portée de l'API. Sinon, l'étape la plus longue désigne la cause.

---

## Structure du projet

```
hubspot-card/
  hsproject.json                        # nom, srcDir, platformVersion
  src/app/
    app-hsmeta.json                     # app privée : scopes (lecture seule) + permittedUrls
    cards/
      etic-docs-card-hsmeta.json        # carte de droite (aperçu des documents) : emplacement, objet, entrypoint
      CarteResume.tsx                   # son point d'entrée : aiguillage, aperçu des documents (resume/)
      etic-docs-etude-hsmeta.json       # carte d'étude, colonne du milieu (crm.record.tab), uid etic_docs_carte_etude
      CarteEtude.tsx                    # son point d'entrée : hooks, aiguillage, fournisseur de l'étude, milieu/
      extension.ts                      # types d'extension des deux emplacements (barre latérale droite, onglet du milieu)
      config.ts                         # URLs et constantes — SEUL endroit à modifier par env.
      drapeaux.ts                       # drapeauxEcriture(contexte) : droit write et actions fermées (§5.1.1, MET-10), pur
      format.ts                         # mise en forme (dates, montants, pourcentages, couleur des statuts) — aucun libellé
      phasage.ts                        # couleur de l'étiquette d'état d'une analyse
      avenants.ts                       # avenants rangés sous leur document d'origine, avec leur rang servi
      corrections.ts                    # saisie de l'éditeur des phases, livrables et éléments client (GEN-17), sans React
      api/
        types.ts                        # contrat attendu de /api/v1/carte/* (miroir de l'OpenAPI)
        client.ts                       # SEUL appelant de hubspot.fetch()
      hooks/
        useLectureCarte.ts              # lecture d'une carte à l'ouverture et liage (AUTH-05), partagée par les deux cartes
        useContexteCarte.ts             # lecture du contexte (seul état métier), relecture, dérivés — sans écriture
        useEcrituresCarte.ts            # création d'étude, resynchronisation, correction, export PDF ; EtatCarte
        usePhasage.ts                   # état de l'analyse (HUB-07) : lecture, suivi, actions
        useGeneration.ts                # une fenêtre de création (HUB-08, HUB-09, avenant) : simulation, type de client, acompte, correction, génération
        useRetribution.ts               # taux de rétribution réglés en place (HUB-12, GEN-08) : lecture, saisie, enregistrement
        useSaisies.ts                   # saisies non enregistrées d'une fenêtre, qui retiennent « Générer » et « Appliquer »
      contexte/
        ContexteEtude.tsx               # FournisseurEtude + useEtude() : l'étude, l'export PDF et son échec, le lien de l'admin
      components/
        AiguillageCarte.tsx             # chargement, liage, erreur, sans étude, nominal en rendu-enfant (NFR-06)
        ListeDocuments.tsx              # table de l'aperçu des documents, sans action
        CellulesDocument.tsx            # statut et lien Drive d'un document, partagés par les deux cartes
        EtatVide.tsx                    # état vide des deux cartes : une phrase, une illustration de 72 px
        EtatLiageRequis.tsx             # liage SSO dans un onglet (AUTH-05)
        BandeauIncoherences.tsx         # incohérences, correction proposée et son échec (§5.1.1)
        AvisDocumentsTronques.tsx       # liste de documents bornée
        erreurs.tsx                     # tous les messages d'erreur, en un seul endroit
        phasage/
          FichierPhasage.tsx            # lien vers le PDF déposé (aperçu des documents et onglet)
          ManquesPhasage.tsx            # manques traduits en langage métier (PHA-02)
          EcartsPhasage.tsx             # écarts avec HubSpot : consigne, totaux côte à côte (PHA-04)
          IssuesAttente.tsx             # les issues de l'attente, celle de l'écart en avant (PHA-05)
          RepartitionJeh.tsx            # saisie de la répartition des JEH entre intervenants (attente)
          BoutonReprise.tsx             # « reprendre de zéro », en deux temps (PHA-05)
          ApercuPhasage.tsx             # aperçu avant confirmation (PHA-06)
          CorrectionApercu.tsx          # aperçu corrigé avant confirmation (PHA-06, GEN-17), répartition comprise
        corrections/
          EditeurCorrections.tsx        # éditeur des phases, livrables et éléments client, partagé génération / aperçu (GEN-17)
        generation/
          FenetreGeneration.tsx         # la fenêtre de génération (milieu/generation/FenetreUnique.tsx la monte) : tout le parcours
          Demandes.tsx                  # ce que le serveur demande (§5.7) : un sous-composant par sorte
          Correction.tsx                # demandes `phases` et `livrables` : un éditeur, enregistré avant la génération (GEN-17)
          DonneesManquantes.tsx         # ce qui manque et où le corriger (GEN-04)
        LienPdf.tsx                     # HUB-10 — lien du PDF d'un document exporté (GEN-05)
      milieu/                           # mise en page de la carte d'étude (composition seule)
        EtudeMilieu.tsx                 # en-tête, bandeau, onglets pilotés ; lecture des taux et frais à l'affichage
        EnTeteEtude.tsx                 # numéro, fraîcheur, HUB-04, HUB-05, motif des actions masquées
        SansEtude.tsx                   # HUB-06 + « Créer l'étude »
        Communs.tsx                     # « Ouvrir l'admin » (HUB-05), échec d'un export dans son onglet
        documents/TableauDocuments.tsx  # Type · Document · Statut (et suivi de signature) · PDF · « … » ; lignes compactes d'un intervenant
        documents/FenetreSignature.tsx  # SIG-04, SIG-08 — confirmation d'un envoi (aperçu des signataires), d'une annulation, d'une relance
        generation/FenetreUnique.tsx    # une seule génération, ouverte avec la cible de son déclencheur
        onglets/
          OngletDocuments.tsx           # HUB-01, HUB-08, MET-20 — documents d'étude, livrables et leurs PV
          OngletIntervenants.tsx        # HUB-03, HUB-09, HUB-12 — tableau, taux réglés en place
          OngletPhasage.tsx             # HUB-07 — StepIndicator et tout le parcours dans l'onglet
          OngletTresorerie.tsx          # HUB-02, HUB-11 — frais saisis en place, documents FA/FI/FS
      resume/                           # carte de droite : aperçu des documents, sans action
        ApercuDocuments.tsx             # documents de l'étude (lecture seule) et lien du PDF déposé
        useResumeCarte.ts               # lecture de GET /carte/resume et liage de compte (AUTH-05)
      test-utils/
        fabriques.ts                    # réponses et erreurs de l'API, document, valeur de l'étude pour les tests
        rendu.tsx                       # rendreCarte(Composant, emplacement) et aides de recherche
      *.test.ts(x)                      # tests vitest, à côté du code testé (voir « Tests de la carte »)
      package.json, tsconfig.json, eslint.config.js, vitest.config.ts, .prettierrc.json
```

Cette arborescence suit le gabarit officiel `private-app-get-started-template` de
[HubSpot/hubspot-project-components](https://github.com/HubSpot/hubspot-project-components) pour
la version de plateforme **2026.03** : `hsproject.json` à la racine, dossier `src/app`
obligatoire, `app-hsmeta.json` au niveau de l'app, cartes dans `src/app/cards/` avec un
`package.json` par dossier de cartes et un fichier `*-hsmeta.json` par carte.

C'est aussi, à l'identique, la structure des **18 projets** du dépôt d'exemples officiel
[HubSpot/ui-extensions-examples](https://github.com/HubSpot/ui-extensions-examples) — voir la
section « Références officielles HubSpot » plus bas, qui met chaque exigence du cahier en face de
l'exemple correspondant.

### Pourquoi `platformVersion: "2026.03"`

Version datée courante, publiée le 30 mars 2026, avec un cycle de support de 18 mois et deux
versions majeures par an (mars et septembre). La version **2025.1 est en fin de support depuis le
1er août 2026** (les builds échouent). `2026.09-beta` existe dans le dépôt de composants HubSpot
mais reste en bêta : elle n'est pas retenue pour un socle de production.

Corroboration : au 18 août 2026, **les 18 projets d'exemples maintenus par HubSpot déclarent tous
`2026.03`**. Les deux seuls projets en `2025.2` sont rangés dans un dossier d'archive du même nom.
C'est la meilleure indication disponible de la version que HubSpot considère comme courante.

---

## Références officielles HubSpot

**Avant d'inventer un motif, regardez le dépôt d'exemples officiel :**

> **[github.com/HubSpot/ui-extensions-examples](https://github.com/HubSpot/ui-extensions-examples)**
> — 18 projets complets maintenus par HubSpot, sous licence MIT, en `platformVersion 2026.03`.

```bash
git clone https://github.com/HubSpot/ui-extensions-examples.git
cd ui-extensions-examples/<exemple>
hs project install-deps
hs project dev            # ou : hs project upload
```

Ces exemples exigent un compte de développement HubSpot et **ne doivent pas être uploadés sur le
portail de production ETIC** : ce sont des applications privées distinctes, avec leurs propres
scopes. Utilisez un compte de test de développeur.

### Correspondance exigence ↔ exemple

Chaque ligne indique l'exemple à ouvrir quand on touche à cette partie de la carte.

| Ce que fait la carte | Exemple à consulter | Ce qu'il apporte |
|---|---|---|
| **AUTH-05** — liage SSO dans un onglet (`components/EtatLiageRequis.tsx`) | `display-iframe-modal` — **contre-exemple** | L'usage de référence d'`openIframeModal`, et le rappel que **beaucoup de sites refusent d'être affichés en iframe** : c'est le cas du SSO ETIC Members (`frame-ancestors 'none'`, Google, session en `localStorage`). La carte ouvre donc le lien de liage dans un onglet (`Link` externe). |
| **AUTH-09** — page de dépôt du phasage dans une fenêtre (`CarteEtude.tsx`) | `display-iframe-modal` | Le cas où `openIframeModal` convient : une page sans session, que l'admin autorise sous `app.hubspot.com` (`frontend/nginx.conf`). Le rappel de fermeture fait relire l'état de l'analyse. |
| **HUB-01 / HUB-02** — tables de documents (`milieu/documents/TableauDocuments.tsx`, `components/ListeDocuments.tsx`) | `data-table`, `design-patterns/Table.jsx` | Composition `Table` / `TableHead` / `TableRow`, pagination et tri quand la liste grandira. |
| **CHA-02** — n'utiliser que des composants du SDK | `design-patterns`, `flex-and-box` | Les motifs d'interface « à la HubSpot » (modales, panneaux, formulaires, mise en page `Flex`/`Box`) prêts à copier. C'est la meilleure réponse à « comment fait-on ça sans CSS ? ». |
| **NFR-06** — diagnostic des pannes | `custom-logger-example` | Le `logger` du SDK (`debug`/`info`/`warn`/`error`) : console du navigateur en `hs project dev`, journaux persistés dans la fiche de l'app privée une fois déployé. C'est ce que la carte utilise dans `api/client.ts`. Il ne **satisfait pas** NFR-08 — il n'accepte qu'une chaîne, sans JSON structuré ni identifiant de corrélation ; il complète les logs du backend, il ne les remplace pas. |
| **AUTH-03** — appels réseau (`api/client.ts`) | `legacy-card-converter/utils/fetchFromTargetUrl.ts` | Le même contrat : `hubspot.fetch(url, { method, timeout })`, `response.ok` testé, corps JSON. Notre client ajoute l'enveloppe d'erreur métier du backend, que l'exemple n'a pas. |
| **Organisation du code** | `legacy-card-converter` | Le seul exemple d'ampleur comparable à la carte ETIC : `hooks/`, `components/`, `types/`, `utils/` et une suite de tests `vitest`. C'est le gabarit des tests de la carte (voir « Tests de la carte »). |
| **Lot 2** — actions par section (§7.3) | `design-patterns/FormModal`, `FormMultistep`, `overlay-example` | Formulaires en modale et parcours multi-étapes : le moule du suivi du phasage (HUB-07), de la création d'un document d'étude ou intervenant avec aperçu des manques (HUB-08, HUB-09), des frais et des taux saisis en place (HUB-11, HUB-12) et de l'export PDF (HUB-10). L'envoi en signature relève du Lot 3 (§7.4). |

### Documentation de référence

| Sujet | URL |
|---|---|
| Référence des app cards (`*-hsmeta.json`, emplacements, `objectTypes`) | <https://developers.hubspot.com/docs/apps/developer-platform/add-features/ui-extensions/extension-points/app-cards/reference> |
| Configuration de l'app (`app-hsmeta.json`, scopes, `permittedUrls`, `support`) | <https://developers.hubspot.com/docs/apps/developer-platform/build-apps/app-configuration> |
| `hubspot.fetch()` et `permittedUrls` | <https://developers.hubspot.com/docs/apps/developer-platform/add-features/ui-extensions/fetching-data> |
| Composants d'interface du SDK | <https://developers.hubspot.com/docs/apps/developer-platform/add-features/ui-extensions/ui-components/overview> |
| Vérification de la signature des requêtes (backend) | <https://developers.hubspot.com/docs/guides/apps/authentication/validating-requests> |

### Écarts assumés par rapport aux exemples

Les exemples sont des démonstrations ; ce projet est un socle de production. Les différences
ci-dessous sont **délibérées** — ne les « corrigez » pas sans lire la raison.

| Point | Exemples HubSpot | Ici | Pourquoi |
|---|---|---|---|
| Version du SDK | `"@hubspot/ui-extensions": "latest"` | `"0.15.1"` (épinglé) | `latest` fait dépendre un build reproductible de la date du `npm install`. `0.15.1` **est** la version `latest` au 18 août 2026 : on suit la même version, on ne la subit pas. |
| `package-lock.json` | ignoré par `.gitignore` | **commité** | Même raison : deux installations doivent produire le même arbre de dépendances. |
| `tsconfig.json` | absent de la plupart des exemples | présent, `strict` | Une carte non typée qui lit un JSON d'API se casse silencieusement en production. |
| Extensions dans les imports | `from './components/X'` | `from './components/X.tsx'` | Cohérent avec `moduleResolution: Node16` et avec les déclarations livrées par le SDK lui-même, qui importent en `.ts`. |
| Emplacement des tests | dossiers `__test__/` | `X.test.tsx` à côté de `X.tsx` | Convention de l'admin (`frontend/src/`) : un seul usage dans le dépôt. |
| Bloc `support` de l'app | 4 champs, tous renseignés | **`supportEmail` seul** | Les trois autres (`documentationUrl`, `supportUrl`, `supportPhone`) sont facultatifs et ETIC n'a rien à y mettre aujourd'hui. Un champ vide ou pointant vers une page inexistante vaut moins que pas de champ. |

---

## Périmètre fonctionnel livré

**Carte d'étude (colonne du milieu, `CarteEtude.tsx`)** — cahier §7.1 amendé le 2026-10-21
(§15.31) : quatre **onglets** remplacent les sections empilées de la barre latérale, et tout ce que
celle-ci ouvrait en panneau ou en fenêtre se fait en place, sauf la génération.

| Zone | Contenu | Où |
|---|---|---|
| En-tête | « Étude NNNN », « Synchronisée le … », « Rafraîchir la synchro » (HUB-04, offert à tout compte `write`, incohérence ou non : c'est elle qui lève une incohérence corrigée dans HubSpot), « Ouvrir l'admin » (`manage`, HUB-05) ; une ligne dit pourquoi des actions manquent — consultation seule, ou modifications suspendues par une incohérence, sauf la synchro, et le phasage et la fenêtre de génération qu'un phasage incohérent laisse ouverts, la génération y restant refusée (§7.1, MET-10). Puis le bandeau des incohérences et sa correction, les échecs de l'en-tête, l'avertissement GEN-12 | `milieu/EnTeteEtude.tsx`, `milieu/EtudeMilieu.tsx` |
| **Documents** | « Nouveau document » (types de cible étude), le tableau Type · Document · Statut · PDF · « … » (« Réexporter en PDF », « Faire un … » pour chaque avenant possible, « Envoyer en signature », « Relancer les signataires », « Annuler l'envoi » selon `signature.actions` ; « Exporter » dans la colonne PDF tant qu'il n'y en a pas), avenants sous leur origine (« ↳ »), avis de liste incomplète ; puis les livrables, chacun avec « Nouveau PVFR » et ses documents ; un livrable « À rattacher » porte « Ouvrir l'admin » pour un `manage` | `milieu/onglets/OngletDocuments.tsx`, `milieu/documents/TableauDocuments.tsx` |
| **Intervenants** | tableau Intervenant (fiche contact) · JEH · Taux (%) · Documents · « Nouveau RM » ; les taux se règlent en place (HUB-12, GEN-08 amendés : plus de fenêtre « Rétribution »), lus à l'affichage de l'onglet, un seul « Enregistrer les taux », un avertissement qui nomme les taux inhabituels | `milieu/onglets/OngletIntervenants.tsx`, `hooks/useRetribution.ts` |
| **Phasage** | `StepIndicator` Dépôt → Analyse → À vérifier → Appliqué, dépôt, manques, écarts, issues, aperçu, « Appliquer le phasage », correction de l'aperçu, reprise de zéro — dans l'onglet, sans panneau. Absent pour une convention cadre | `milieu/onglets/OngletPhasage.tsx`, `components/phasage/*` |
| **Trésorerie** | frais de l'étude saisis en place (HUB-11 amendé : % ou €, équivalent pendant la saisie, « Enregistrer les frais »), lus à l'affichage de l'onglet ; puis les documents FA/FI/FS, sans action | `milieu/onglets/OngletTresorerie.tsx`, `hooks/useFrais.ts` |
| Génération | **une seule** génération pour toute la carte, ouverte avec la cible de son déclencheur (étude, intervenant, livrable, document d'origine) ; le type est imposé quand il est seul (RM, PVFR) ; un taux manquant porte « Régler les taux », qui referme la fenêtre et ouvre l'onglet Intervenants — quand leur colonne y est offerte ; la provenance des données manquantes n'est pas affichée | `milieu/generation/FenetreUnique.tsx`, `components/generation/FenetreGeneration.tsx` |

Une action interdite (droit `read`, écritures suspendues) est **masquée**, jamais désactivée ;
l'en-tête dit pourquoi. L'échec d'une action s'affiche dans son onglet : l'export PDF dans l'onglet
d'où il part, le phasage, les taux et les frais dans le leur ; celui d'une action de signature,
dans sa fenêtre de confirmation, qui reste ouverte. Verbes : « Nouveau … » ouvre,
« Générer » produit ; « Réessayer » après une erreur, « Revérifier » pour un contrôle,
« Rafraîchir la synchro » pour HubSpot. Un compte `read` ne voit pas la colonne des taux : leur
lecture est une écriture côté serveur (`/retribution/lecture` exige `eticdocs.write`).

**Carte de droite (`CarteResume.tsx`, barre latérale)** : un aperçu des documents de l'étude, en
lecture seule, sans aucune action (`resume/ApercuDocuments.tsx`, `GET /carte/resume`).

**Détail des exigences portées par la carte d'étude** (les chemins sont ceux de la carte d'étude) :

| Exigence | Où |
|---|---|
| **HUB-01** Documents d'étude — type, statut, lien Drive | `milieu/onglets/OngletDocuments.tsx` |
| **HUB-02** Gestion trésorerie — FA/FI/FS, statut, liens, **aucune génération** (§6.5) | `milieu/onglets/OngletTresorerie.tsx` |
| **HUB-03** Gestion intervenants — intervenants de l'étude, lien fiche contact, **leurs JEH** et **leurs documents** (RM, RMAV — MET-16), servis déjà assemblés par le serveur, **nommés** : prénom et nom lus dans HubSpot par le serveur à chaque contexte servi, jamais stockés (MET-18) ; HubSpot muet, l'identifiant de contact les remplace. Les mêmes noms désignent les taux de l'onglet « Intervenants » et les contacts de l'aperçu du phasage. Sans phasage analysé, aucun JEH n'est affiché — ce n'est pas un manque. Un JSON d'étude non conforme ne fait pas échouer la carte : le serveur n'en sert que les intervenants dont l'identifiant de contact est lisible (éventuellement aucun), la non-conformité se corrige dans l'admin | `milieu/onglets/OngletIntervenants.tsx` |
| **HUB-07** Phasage technique (études CE et BC) — dépôt sur la page dédiée (AUTH-09), suivi de l'analyse par interrogation (PHA-03), manques (PHA-02) et écarts (PHA-04) rendus lisibles, les issues de l'attente — dont la répartition des JEH entre plusieurs intervenants et le contexte de 4000 caractères (PHA-05), aperçu et confirmation (PHA-06) — l'aperçu se corrige avant confirmation par « Corriger les phases et les livrables » (GEN-17 : l'éditeur partagé avec la fenêtre de génération, répartition des JEH comprise, qui remplace l'ancien « Modifier la répartition » ; une correction que la transaction contredit est refusée, l'analyse restant prête ; tant que l'éditeur est ouvert, « Appliquer le phasage » est désactivé, avec « Enregistrez d’abord vos modifications. ») —, le tout dans l'onglet « Phasage » de la carte d'étude. Le PDF n'est pas dans la liste des documents d'étude (cahier §15.11). Une convention cadre n'affiche rien : elle n'a pas de phases. Un `eticdocs.read` voit tout l'état, et aucune action | `components/phasage/*`, `hooks/usePhasage.ts`, `phasage.ts`, `milieu/onglets/OngletPhasage.tsx` |
| **HUB-08** Créer un document d'étude — choix du type parmi les types actifs dotés d'un template dont la **cible** est l'étude (`cible`, servie avec le type : la carte ne lit plus la famille ; un type de cible `intervenant` se crée sur la ligne de son intervenant, un type de cible `livrable` avec les livrables), **simulation systématique avant toute génération** : ce que la fenêtre demande, **décidé par le serveur** (`demandes`, §5.7, rendues par `Demandes.tsx` — une sorte, un sous-composant : intervenant ou livrable à désigner, dont la réponse resimule ; acompte d'une PC, CE ou BC — `Toggle` et `StepperInput` de 1 % à moins de 100 %, au centième, « Enregistrer » qui remplace l'aperçu par celui que rend le serveur ; phases et livrables d'une PC, d'une CE, d'un BC — livrables seuls d'un PVF —, corrigés dans un seul éditeur replié derrière « Corriger » : `Input`, `TextArea`, `Select` facturée / offerte / en option, `StepperInput` des JEH et de leur répartition, `NumberInput` des semaines, « Monter », « Descendre », « Retirer », « Ajouter un livrable » — l'identifiant d'un livrable n'est jamais affiché —, « Enregistrer la correction » après l'avertissement « Enregistrer modifie le JSON d'étude. », qui remplace l'aperçu et affiche les incohérences créées ; la correction est toujours enregistrée, et un phasage incohérent rend ensuite l'aperçu non générable — motif en donnée manquante, « Générer » désactivé — jusqu'à ce qu'une correction ou HubSpot rétablisse la concordance (GEN-17, MET-10) ; confirmation), données manquantes avec l'endroit où corriger chacune (GEN-04), issue d'une régénération avec l'avenant suggéré **avant** le passage outre (GEN-06 : case « Régénérer quand même » à cocher, sous le titre « Un document de ce type a déjà été envoyé ou signé », comme dans l'admin), puis génération (GEN-03). Tant qu'une correction est ouverte ou qu'un acompte modifié n'est pas enregistré, « Générer le document » est désactivé et la fenêtre affiche « Enregistrez d’abord vos modifications. » (`hooks/useSaisies.ts`) : la génération partirait sans eux, et la fenêtre refermée au succès emporterait la saisie. « Enregistrer » de l'acompte reste désactivé hors de 1 % inclus à 100 % exclu, au centième. La réponse est le contexte complet : la nouvelle entrée apparaît dans l'onglet au statut brouillon | `components/generation/*`, `hooks/useGeneration.ts`, `milieu/generation/FenetreUnique.tsx`, `milieu/onglets/OngletDocuments.tsx` |
| **HUB-09** Créer un document intervenant — même parcours, sur la **ligne de l'intervenant** concerné (le choix est fait, il n'est pas redemandé) ; l'entrée apparaît sous cet intervenant. Un RM sans taux de rétribution est refusé : la donnée manquante renvoie à l'onglet « Intervenants » (HUB-12) | `milieu/generation/FenetreUnique.tsx`, `milieu/onglets/OngletIntervenants.tsx` |
| **MET-20** Livrables — une ligne par livrable du JSON d'étude (« L2 · Site » : numéro et nom servis par le serveur, l'identifiant ne s'affiche jamais), ses documents de livrable (le PVFR) et, pour un `eticdocs.write`, « Créer un document » parmi les types de cible `livrable` : le livrable est celui de la ligne, envoyé en `livrable_id`, rien n'est demandé. Un livrable que des documents désignent encore mais que le JSON ne porte plus arrive en fin de liste, « Livrable retiré du phasage », ses documents visibles et sans action : il se rattache depuis l'admin | `milieu/onglets/OngletDocuments.tsx`, `milieu/generation/FenetreUnique.tsx`, `hooks/useGeneration.ts` |
| **HUB-12** Rétribution des intervenants (GEN-08) — taux réglés en place dans le tableau de l'onglet « Intervenants », relus à l'affichage, un `StepperInput` par intervenant avec ses JEH et le lien vers sa fiche, un avertissement « Taux inhabituel » qui nomme les intervenants concernés, seuls les taux modifiés enregistrés. Seul endroit où le taux se règle : aucune génération ne le demande. Absent sans intervenant, et pour un `eticdocs.read` | `milieu/onglets/OngletIntervenants.tsx`, `hooks/useRetribution.ts` |
| **Avenants** (§5.3, §15.14) — chaque avenant (CEAV, RMAV…) s'affiche **sous son document d'origine**, dans l’ordre de son rang et avec lui, sous le code affiché que sert le serveur (`type_code_affiche` suivi de `rang_avenant` : `CE AV1`, `CE AV2`… ; une rupture, sans rang, `CE RU`, en dernier ; cahier §15.29 — la carte ne compte ni ne compose rien) ; les types se nomment de même (`code_affiche`) ; un avenant dont l’origine n’est pas servie dans la même liste reste à sa place. Sur un document dont `types_avenant_possibles` n'est pas vide — la carte n'ajoute aucune règle : signé, pas lui-même un avenant, un type d'avenant lié à son type —, le menu « … » de la ligne propose une entrée par type possible, nommée par son libellé (« Faire un avenant à la convention d'étude », « Faire un bon de commande rectificatif »), qui ouvre la fenêtre de génération ordinaire, type choisi et simulé d'office. Les types d'avenant n'apparaissent plus dans « Créer un document » ; mais quand une génération doublerait un document signé, « Générer plutôt un … (CE AV) » (`avenant` de la demande `confirmation`, le type suggéré) bascule la même fenêtre sur un avenant de ce document (`document_id` de la même demande). Un aperçu refusé se relance dans la fenêtre (« Réessayer »). Un RMAV reprend l'intervenant de son RM côté serveur | `milieu/documents/TableauDocuments.tsx`, `components/generation/FenetreGeneration.tsx`, `avenants.ts`, `components/ListeDocuments.tsx`, `milieu/onglets/OngletIntervenants.tsx` |
| **HUB-10** Exporter en PDF — proposé sur les seuls documents **générés** (`origine`, GEN-05) ; une fois produit, le lien du PDF s'affiche à côté du document, avec « Réexporter en PDF » pour reprendre un brouillon corrigé dans Google Docs (l'ancien PDF est remplacé) | `milieu/documents/TableauDocuments.tsx`, `components/LienPdf.tsx`, `hooks/useEcrituresCarte.ts` |
| **SIG-04, SIG-08, SIG-09** Signature électronique — dans le menu « … » d'un document, les seules actions que sert le serveur (`signature.actions`, selon l'état du document, dans son ordre), écriture ouverte : « Envoyer en signature » ouvre une confirmation qui lit l'aperçu (signataires dans l'ordre de signature, nom et e-mail, ou ce qui manque pour chacun) et ne propose « Envoyer » que si l'aperçu est `envoyable` ; « Annuler l'envoi » et « Relancer les signataires » se confirment aussi (la relance notifie des personnes extérieures). Un refus reste dans la fenêtre, qui tient son propre état, avec le message du serveur ; un `409` fait relire le contexte. Un seul appel, `api/client.ts::agirSignature(action, …)`. Sous le statut : où en est chaque signataire (« Président : signé le … · Signataire : en attente »), le motif d'un retour en brouillon, le lien du PDF signé | `milieu/documents/TableauDocuments.tsx`, `milieu/documents/FenetreSignature.tsx`, `hooks/useApercuSignature.ts`, `hooks/useEcrituresCarte.ts` |
| **HUB-04** « Rafraîchir la synchro » + fraîcheur (date **et** provenance) | `milieu/EnTeteEtude.tsx` |
| **HUB-05** « Ouvrir l'admin » → `lien_admin` servi par l'API (construit depuis `ADMIN_BASE_URL`, la carte ne connaît pas le domaine) aux seuls comptes `eticdocs.manage` (AUTH-08) | `milieu/EnTeteEtude.tsx` (`lienAdmin`), `CarteEtude.tsx` |
| **HUB-06** Transaction sans étude → état vide explicite | `components/AiguillageCarte.tsx`, `milieu/SansEtude.tsx` |
| **MET-14** Nom de transaction non conforme (`invalid_deal_name`) | `components/erreurs.tsx` |
| **MET-15** Transaction renommée (`study_number_mismatch`) : correction proposée si HubSpot est juste, jamais appliquée sans action de l'utilisateur | `components/erreurs.tsx`, `components/BandeauIncoherences.tsx`, `CarteEtude.tsx` |
| **AUTH-06** Liaison orpheline (`account_link_stale`) : écran dédié, contact de support | `components/erreurs.tsx`, `config.ts` (`CONTACT_SUPPORT`) |
| Liste de documents bornée : avis explicite, lien vers l'admin (`manage`) | `components/AvisDocumentsTronques.tsx` |
| **AUTH-05** Liage SSO dans un onglet, confirmé sur une page du backend (`account_link_required`) | `components/EtatLiageRequis.tsx` |
| **AUTH-06** Masquage cosmétique des actions d'écriture | `drapeaux.ts` (`drapeauxEcriture`) |
| **NFR-06** État dégradé lisible, jamais d'écran vide | `components/erreurs.tsx` |
| **NFR-06** Pannes tracées pour le diagnostic (`logger` du SDK) | `api/client.ts`, `hooks/useContexteCarte.ts`, `hooks/useEcrituresCarte.ts` |
| **AUTH-03** Tous les appels via `hubspot.fetch()` | `api/client.ts` — **seul** module réseau |
| **CHA-02** Uniquement des composants du SDK | toute la carte : aucun CSS, aucune balise HTML |

**Points d'insertion du Lot 3 (§7.4)** : l'onglet Documents (envoi en signature) et l'onglet
Trésorerie (demande liée à la trésorerie) portent chacun un `TODO(Lot 3 — §7.4)`, repérable par
`grep`. La création d'un document intervenant (HUB-09) vit sur la ligne de l'intervenant concerné.

**Grandes surfaces (CHA-02)** : dans la **carte d'étude**, la colonne du milieu donne la largeur
qui manquait à la barre latérale. Le phasage, les taux et les frais s'y font **en place**, dans
leur onglet — plus de `Panel`, plus de fenêtre « Frais » ni « Rétribution ». Restent deux
surfaces :

| Surface | Où | Pourquoi celle-là |
|---|---|---|
| `Modal` `lg` | génération (`milieu/generation/FenetreUnique.tsx`), HUB-08, HUB-09, avenants, PVFR | Une action menée jusqu'au bout, qui se termine ou s'annule. Un seul `useGeneration` pour toute la carte. Le SDK n'ouvre une fenêtre que par l'`overlay` d'un déclencheur : chacun porte la sienne (`etic-docs-generation-<cible>`), mais seule la copie ouverte a un corps (`fermee`) ; la cible est fixée à l'ouverture (`onOuverture`), puis la simulation part avec les options à jour |
| `openIframeModal` 720 × 640 | dépôt du phasage (`CarteEtude.tsx`), AUTH-09 | Le PDF dépasse le plafond de 1 Mo de `hubspot.fetch()` : il se dépose sur la page `/phasage/depot` de l'admin, affichée dans la fenêtre — la seule surface qui passe par une iframe, le reste de l'admin et le SSO servent `frame-ancestors 'none'`. La fermeture de la fenêtre fait relire l'état. HubSpot accole sa query string (`?userId=…&portalId=…`) au fragment du lien, `#jeton=…?userId=…`, sous une forme qui a varié : la page n'en retient que le jeton **en tête** du fragment, reconnu à sa forme (`DepotPhasagePage.tsx`) ; un refus `jeton_depot_illisible` est journalisé côté serveur par la forme reçue, jamais la valeur. La page propose aussi un contexte facultatif (4000 caractères au plus), envoyé avec le fichier et transmis à la première analyse (PHA-01, 2026-10-28) : la carte n'en sait rien, elle le relit parmi les contextes de l'analyse |

**Fermer une fenêtre depuis un de ses boutons** (« Annuler », « Enregistrer ») : `closeOverlay`,
lu dans la fenêtre par le hook du SDK `useExtensionActions<EmplacementCarte>()`, comme dans les
exemples officiels (`design-patterns/FormModal.tsx`, `legacy-card-converter`). Le second
argument des `onClick` (`reactions.closeModal`), encore typé par le SDK, n'a plus d'effet sur la
plateforme 2026.03 : les boutons restaient sans réponse.

Deux pièges du prop `overlay` du SDK, vérifiés dans `@hubspot/ui-extensions` : le contenu d'une
fenêtre est **rendu et transmis à l'hôte même fermé** — il n'est pas différé à l'ouverture, donc
un déclencheur qui n'ouvrirait rien d'utile ne se rend pas du tout ; et il n'est **pas démonté à
la fermeture** — l'état d'un parcours vit donc dans son hook, et ce qui reste local se réinitialise
à chaque ouverture (`onOuverture` de la fenêtre de création).

### Suivi de l'analyse du phasage (HUB-07) — cadence et arrêt

**Rien ne pousse vers la carte.** Après un dépôt, l'analyse est `en_cours` côté serveur et aucun
canal ne préviendra l'extension : c'est elle qui **interroge** `GET /carte/phasage`, toutes les
**6 secondes**, et **uniquement** tant que l'état est `en_cours`. Tout autre état est soit
terminal, soit en attente d'une action humaine : l'interrogation s'arrête.

Deux garde-fous, dans `hooks/usePhasage.ts` :

- la carte **ne bloque jamais** sur cet appel (NFR-10). L'ouverture de la carte tient toujours en
  un seul aller-retour (`/contexte`) ; l'état du phasage n'est lu qu'au **premier affichage de
  l'onglet Phasage**, avec son propre indicateur, puis reste suivi même si l'on change d'onglet.
  L'onglet n'existe que si le contexte dit `phasage_attendu` (CE, BC ; ni convention cadre, ni
  transaction sans étude) ;
- le suivi **s'arrête de lui-même au bout de 30 interrogations** (3 minutes), largement au-delà
  des 120 s que NFR-10 accorde à une analyse courante. La carte propose alors « Actualiser ». Sans
  ce plafond, une fiche laissée ouverte une nuit consommerait pour rien le plafond de débit de
  `/api/v1/carte/` — **60 requêtes par minute et par IP**, c'est-à-dire pour tout le trafic de la
  carte, puisque HubSpot relaie depuis ses propres serveurs
  (`backend/app/core/limitation_debit.py`).

### Charte graphique (CHA-01 / CHA-02)

Le SDK UI Extensions impose ses propres couleurs, espacements et typographie : une extension ne
peut ni charger de CSS ni styler ses composants. L'accent orange `#FF7A59` de **CHA-01** ne
s'applique donc **pas** ici et n'apparaît nulle part dans ce dossier — c'est exactement ce que
prévoit **CHA-02** (« la charte s'applique dans les limites permises par le SDK »). La sobriété
demandée se traduit par le choix des composants : `Tile`, `Table`, `StatusTag`, `EmptyState`,
`ErrorState`, `Alert`. Le SDK n'offre pas de curseur : la fenêtre de rétribution règle donc chaque
taux par un `StepperInput` borné de 0 à 100, sans décimale et **à pas de 1 %** (HUB-12, CHA-02,
GEN-08). Ses seuils d'avertissement et le message qui les accompagne sont **servis par le backend**
(`seuil_usuel_min_pourcent`, `seuil_usuel_max_pourcent`, `message_inhabituel`) : aucun n'est écrit
dans la carte, et un taux hors seuils avertit **sans bloquer**.

---

## Scopes de l'app privée (INT-02, NFR-03 — moindre privilège)

Déclarés dans `src/app/app-hsmeta.json`, **tous en lecture seule** :

| Scope | Pourquoi il est nécessaire aux Lots 1 et 2 |
|---|---|
| `oauth` | Scope de base, ajouté par défaut à toute application HubSpot. |
| `crm.objects.deals.read` | Lecture de la **transaction** : `dealname` (dont dérive le numéro d'étude, MET-13) et propriétés reprises dans le JSON d'étude (INT-01). |
| `crm.objects.contacts.read` | Lecture des **contacts** associés : intervenants et clients du bloc Personnes (HUB-03, MET-11) et destinataires par rôle (§5.2). |
| `crm.objects.companies.read` | Lecture de l'**entreprise** associée, requise par le contexte d'étude agrégé (GEN-01). |
| `crm.objects.owners.read` | **Contacts ETIC** (GEN-19) : conversion du propriétaire HubSpot désigné sur la transaction (chef de projet, responsable suivi d'étude) en utilisateur, retrouvé ensuite dans l'annuaire ETIC Members (`INTEGRATIONS.md` §1.2). |

**Aucun scope d'écriture** n'est demandé : ETIC Docs ne modifie rien dans HubSpot aux Lots 1 et 2.
**Aucun scope non utilisé** n'est déclaré — c'est le critère d'acceptation d'INT-02. Après le
déploiement qui ajoute `crm.objects.owners.read` (GEN-19), vérifier dans le portail (Applications connectées) si l'installation
attend l'approbation d'un super-administrateur pour ce nouveau scope (`INTEGRATIONS.md` §7,
point 16). Les scopes
devis et lignes de produit (`quotes`, `line_items`) ne seront demandés qu'au Lot 3, s'il les
utilise (§7.4).

Deux points à valider à la première installation :

- **Associations et libellés d'association (§5.2)** : la documentation des scopes HubSpot
  consultée **ne liste aucun scope `crm.associations.read` dédié** ; l'accès aux associations
  passe par les scopes de lecture des objets concernés. Les trois scopes d'objets ci-dessus devraient
  donc suffire à lire les associations transaction ↔ contacts et leurs libellés.
  **À confirmer** au premier appel réel du backend : si l'API renvoie `MISSING_SCOPES`, ajouter
  le scope indiqué par l'erreur **et mettre à jour `INTEGRATIONS.md` dans le même commit**.
- **`crm.schemas.deals.read`** n'est **pas** demandé : il ne sert qu'à lire la *définition* des
  propriétés, dont les Lots 1 et 2 n'ont pas besoin. À n'ajouter que si un besoin réel apparaît.

### `permittedUrls` — indispensable au fonctionnement

`hubspot.fetch()` refuse (403) toute URL absente de `permittedUrls.fetch`. Les entrées sont
traitées comme des **préfixes** ; les jokers ne sont pas supportés et `localhost` est interdit.

```json
"permittedUrls": {
  "fetch":  ["https://docs.etic-insa.com/api/v1/carte/"],
  "iframe": ["https://docs.etic-insa.com/phasage/depot"],
  "img":    []
}
```

`iframe` ne nomme que la page de dépôt du phasage (AUTH-09), ouverte par `openIframeModal`.
L'admin ne l'autorise elle-même que sous `https://app.hubspot.com` (`frontend/nginx.conf`) : si
le portail change d'hôte HubSpot, les deux bougent ensemble. Le liage d'AUTH-05 passe par un
onglet du navigateur (`Link` externe), que `permittedUrls` ne contrôle pas — le SSO ETIC Members
refuse d'être embarqué, et `openIframeModal` n'aurait affiché qu'une page vide.

> Ces URL doivent rester **strictement cohérentes** avec `src/app/cards/config.ts`. Toute
> modification de l'une impose la modification de l'autre **dans le même commit**.

---

## Actions humaines requises côté portail HubSpot

À réaliser par un administrateur du portail — **aucune ne peut être faite depuis le dépôt**.

La colonne **État** reflète l'avancement réel. Une case ⬜ signifie que l'action reste à faire :
**l'affichage de la carte ne prouve pas que ces points soient réglés** — la carte est justement
affichée *et en erreur*. Les deux secrets (lignes 2 et 3) sont renseignés depuis le 2026-09-06 ; le
prochain geste est le **redéploiement du backend** portant la correction d'identité (§ Diagnostic).

| # | Action | État | Pourquoi |
|---|---|---|---|
| 1 | Authentifier le CLI sur le portail ETIC (`hs account auth`). | ✅ | Upload du projet. |
| 2 | Relever le **secret client de l'app privée** dans la fiche de l'application et le placer dans `HUBSPOT_APP_SECRET` côté backend. | ✅ | **AUTH-03 / NFR-01** — c'est ce secret qui valide la signature v3 des requêtes de la carte. Sans lui, le backend rejette tout. |
| 3 | Relever le **jeton d'accès de l'app privée** → `HUBSPOT_PRIVATE_APP_TOKEN`. | ✅ | INT-01 — lecture CRM par le backend. À ne pas confondre avec le secret client de la ligne 2 : intervertis, la signature est rejetée. |
| 4 | Confirmer l'URL publique réelle de l'API et l'aligner sur `config.ts` **et** `permittedUrls.fetch`. | ⬜ | Sinon `hubspot.fetch()` renvoie 403. |
| 5 | Vérifier les **libellés d'association** du portail (§5.2) : `signataire` (= Client), `intervenant`, `signataire_decideur` (= Signataire), `payeur`. | ⬜ | ⚠ Noms internes trompeurs ; une confusion enverrait les documents contractuels au mauvais contact. |
| 6 | Vérifier la **convention de nommage** des transactions existantes (4 chiffres en tête). | ⬜ | Risque 14.7, MET-14 — une transaction non conforme est refusée. |
| 7 | Poser la carte dans les vues de transaction (étape 7 ci-dessus). | ✅ | La carte n'apparaît pas d'elle-même. Posée en **colonne de droite**. |
| 8 | Vérifier le format du lien de fiche contact généré (`/contacts/{portalId}/record/0-1/{id}`). | ⬜ | HUB-03 — c'est le format actuel documenté par HubSpot (l'ancien était `/contacts/{portalId}/contact/{id}`) ; reste à le constater sur le portail ETIC. |
| 9 | Vérifier que **`responsable.dsi@etic-insa.com`** est bien l'adresse à afficher aux utilisateurs de l'app, et qu'elle est relevée. | ⬜ | C'est le seul contact que voit un administrateur du portail en cas de problème avec la carte. Déclaré dans `app-hsmeta.json` (`config.support.supportEmail`) **et** affiché par la carte (`config.ts`, `CONTACT_SUPPORT` : liaison à revoir, refus persistant) — les deux se modifient ensemble. |

**Contact de support déclaré** — `src/app/app-hsmeta.json` :

```json
"support": {
  "supportEmail": "responsable.dsi@etic-insa.com"
}
```

Les trois autres champs prévus par HubSpot sont **facultatifs** et volontairement absents :
`documentationUrl` et `supportUrl` doivent être des URL HTTPS existantes (ETIC n'a pas de page
publique de support), et `supportPhone` doit commencer par `+`. Ils s'ajoutent au même endroit le
jour où ces ressources existent.

Les secrets (#2, #3) sont fournis **par variables d'environnement** au backend et ne doivent
jamais être écrits dans ce dossier : une UI Extension est du code public côté navigateur.
La carte ne détient **aucune clé d'API** — c'est tout l'intérêt de `hubspot.fetch()`.

---

## Vérifications exécutées sur ce projet

| Contrôle | Résultat |
|---|---|
| `npx tsc --noEmit` | ✅ aucune erreur |
| `npx eslint .` | ✅ aucune erreur |
| `npx prettier --check .` | ✅ conforme |
| `npm test` (vitest) | ✅ suite verte — voir « Tests de la carte » |
| `hs project lint` (CLI 8.13.0, config officielle 2026.03) | ✅ `No linting issues found` |
| Parsing du projet par `@hubspot/project-parsing-lib` | ✅ app `etic_docs_app` (`APPLICATION`) + carte `etic_docs_carte_transaction` (`CARD`) reconnues, aucun `*-hsmeta.json` ignoré |
| `hs project upload` sur le portail ETIC | ✅ **réussi** — app privée et carte créées |
| Affichage de la carte sur la fiche Transaction | ✅ **carte visible dans la colonne de droite** (`crm.record.sidebar`) |
| Alignement avec `HubSpot/ui-extensions-examples` (18 projets, revue du 18 août 2026) | ✅ même structure de projet, même `platformVersion`, même `eslint.config.js`, mêmes conventions `*-hsmeta.json` |
| Casse de `objectTypes` et validité du champ `description` de la carte | ✅ confirmées par la référence officielle des app cards (voir ci-dessous) |

### Ce qui restait à confirmer sur portail — désormais levé

La **validation de schéma** des fichiers `*-hsmeta.json` télécharge ses schémas depuis l'API
HubSpot et exige un `accountId` : elle était structurellement impossible hors ligne. Les deux
points qui restaient en suspens sont levés par l'upload :

- **Noms de scopes** — acceptés tels quels (`oauth`, `crm.objects.deals.read`,
  `crm.objects.contacts.read`, `crm.objects.companies.read`). Un scope inexistant ou mal
  orthographié aurait fait échouer l'upload.
- **Rendu réel de la carte** — la carte s'affiche sur la fiche Transaction, **dans la colonne de
  droite**. L'emplacement `crm.record.sidebar` déclaré dans `etic-docs-card-hsmeta.json` est donc
  bien supporté.

**Une question de moins.** La casse de `objectTypes` (`"DEALS"`) était listée ici comme incertaine ;
elle ne l'est plus. La [référence des app cards][ref-cards] est explicite : *« pour les objets
standard de HubSpot, les valeurs d'`objectType` ne sont pas sensibles à la casse, et le singulier
comme le pluriel sont acceptés »*. `"DEALS"` — la valeur du tableau officiel — et `"deals"` — celle
qu'emploient tous les exemples du dépôt — sont donc équivalents. La valeur du projet est conservée
telle quelle : elle est correcte, et la changer n'apporterait rien.

Le champ `description` de la carte, absent de tous les exemples, est lui aussi confirmé valide par
la même référence.

[ref-cards]: https://developers.hubspot.com/docs/apps/developer-platform/add-features/ui-extensions/extension-points/app-cards/reference

### Note sur l'outillage HubSpot

`hs project lint` (CLI 8.13.0) exige `jiti ≥ 2.6.1` et `typescript-eslint ≥ 8.46.4`. Sa
vérification de version lit la **plage déclarée** dans `package.json` et la rejette si sa borne
basse est inférieure au minimum : `"^8"` est refusé, `"^8.46.4"` accepté. **Le gabarit officiel
de HubSpot déclare `"^8"` et ne passe donc pas son propre linter** ; ce projet déclare `^8.46.4`
et ajoute `jiti`.

---

## Contrat avec le backend

Tous les appels passent par `hubspot.fetch()` vers `/api/v1/carte/*` (`ARCHITECTURE.md` §7) :

| Appel | Route | Ce que la carte en lit |
|---|---|---|
| Ouverture de la carte | `GET /api/v1/carte/contexte?hubspot_deal_id=` | le **contexte** : `etude.numero`, `fraicheur` (date de la dernière synchronisation, `null` si jamais synchronisée, HUB-04), `intervenants` (HUB-03 : identifiant de contact, `nom` lu dans HubSpot à chaque contexte servi — `null` si HubSpot est muet —, `nb_jeh` — `null` sans phasage — et `documents`), `permissions` (AUTH-06), `incoherences` (titre et message rédigés, §5.1.1), `correction.libelle` (comptes `write`), `lien_admin` (comptes `manage`, HUB-05), `phasage_attendu` (l'onglet Phasage n'existe que s'il est vrai), `documents` (ci-dessous) — **un seul aller-retour** : chaque `hubspot.fetch()` est relayé par HubSpot et coûte une fraction de seconde à lui seul |
| Documents référencés | champ `documents` du contexte, toujours présent | `commerciaux` + `contractuels` + `autres` (HUB-01), `tresorerie` (HUB-02) — **classement fait par le serveur** ; par document, `document_parent_id` range les avenants sous leur origine et `rang_avenant` les ordonne et les numérote, `types_avenant_possibles` (`id`, `code`, `libelle`) décide seul du menu « + → Faire un avenant » (`types_avenant_acceptes`, propre à l’import, n’est pas lu) ; les documents intervenants n'y sont pas, ils arrivent sous leur intervenant (`intervenants[].documents`, HUB-03) mais comptent dans `total` ; `statut_libelle` affiché, `statut` pour la couleur ; `tronque` et `total` quand la liste est bornée |
| Ouverture de l'aperçu des documents (barre latérale, §7.1) | `GET /api/v1/carte/resume?hubspot_deal_id=` | `etude.numero` (`null` sans étude) et `documents` : ceux de l'étude, des intervenants et des livrables, **à plat, plus récents d'abord**, trésorerie exclue dans la requête (la borne ne compte qu'eux) ; par document (`DocumentResume`) ce que l'aperçu affiche des champs ci-dessous : `designation` (le document tel que son nom de fichier le désigne, numéro compris : `CE`, `RM2`, `PVFR L2`, `CE AV1`, `RM2 RU` — texte du lien Drive, à la place du nom de fichier et du code, qui ne sont pas servis ; numéro de livrable : sa place actuelle dans le JSON d'étude), `statut` et son libellé, `lien_drive`, `lien_pdf`, `document_parent_id` et `rang_avenant` (avenants sous leur origine) — ni `origine` ni types d'avenant. **Lu en base seule** : aucun appel à HubSpot, aucune incohérence, aucun droit servi — la carte n'offre aucune action. Le seul appel de cette carte, à son ouverture |
| Resynchronisation (HUB-04) | `POST /api/v1/carte/resynchroniser` | le contexte complet, appliqué tel quel |
| Création d'étude (§5.1.1) | `POST /api/v1/carte/etudes` | le contexte complet, appliqué tel quel ; un refus fait relire le contexte (il peut avoir consigné une incohérence) |
| Correction d'incohérence (§5.1.1) | `POST /api/v1/carte/corriger` | le contexte complet, appliqué tel quel — le serveur recalcule la correction (alignement ou rattachement) et l'applique |
| État du phasage (HUB-07) | `GET /api/v1/carte/phasage?hubspot_deal_id=` | `analyse` (`null` = l'étude n'a jamais reçu de phasage, **pas** une erreur), `depot_possible` — pas `phasage_attendu`, que la carte tient du contexte ; dans l'analyse : `etat` et `etat_libelle` rédigé, `fichier` et `lien_drive` (ouverture du PDF déposé — le phasage n'est pas un document d'étude et n'apparaît pas dans `documents`), `manques`, `ecarts` (avec `valeurs.etic_docs` / `valeurs.hubspot`), `erreur` (message rédigé), `contextes` — ni modèle ni nombre d'appels à l'IA, réservés à l'admin et aux logs (PHA-07) —, `repartition` (intervenants « Intervenant.e » et phases à répartir, quand la transaction en a plusieurs — PHA-05, sinon `null`), `apercu` **seulement** dans l'état `prete` — et restreint aux blocs que la confirmation écrit (`synthese`, `phases` avec leurs semaines, `livrables`, `elements_client`, `totaux`) ; les intervenants y sont des identifiants, nommés par le contexte : le reste du JSON d'étude ne change pas, et la carte ne le reçoit pas. **Appel distinct du contexte**, lancé au premier affichage de l'onglet Phasage seulement : l'aperçu projette le JSON d'étude complet côté serveur, travail que toutes les transactions paieraient s'il était embarqué dans l'ouverture de la carte |
| Lien de dépôt (AUTH-09) | `POST /api/v1/carte/phasage/lien-depot` | `url` — lien **à usage unique**, ouvert dans une fenêtre HubSpot (`openIframeModal`) : le PDF d'un phasage dépasse couramment le plafond de 1 Mo de `hubspot.fetch()` (§4.5) |
| Correction de l'aperçu (PHA-06, GEN-17) | `POST /api/v1/carte/phasage/corriger` | l'**analyse après l'action** (aperçu recalculé). Corps : `phases` (`origine` — numéro de la phase en place corrigée, `null` pour une phase ajoutée : la liste remplace alors celle du résultat, renumérotée dans son ordre, 2026-10-27 —, `titre`, `description`, `offerte`, `optionnelle`, `nb_jeh`, `semaine_debut`, `semaine_fin`, `intervenants`) et/ou `livrables` (`id`, `nom`, `format`, `fonctionnalites`, `utilisation`, `ressources`, `phase`) et/ou `elements_client` (`nom`, `format`, `fonctionnalites`, `utilisation`, `ressources`, `phases` : numéros des phases où l'élément est nécessaire, GEN-16). L'aperçu sert chaque élément client avec ses `phases`. Refus `409 analyse_non_prete`, `422` sur `phases` (phase qui ne tombe pas juste, origine inconnue — `nombre_de_phases` —, aucune phase, phase située ni en semaines ni en dates, `origine` écrite sur certaines phases seulement, phases ajoutées ou retirées sans `livrables` ni `elements_client`), `409 correction_incoherente` (la transaction contredit la correction : rien n'est enregistré) |
| Issues de l'attente (PHA-05) | `POST /api/v1/carte/phasage/{reverifier,repartir,completer,abandonner}` | l'**analyse après l'action**, appliquée telle quelle ; `repartir` envoie `phases` (par phase, `[{hubspot_contact_id, nb_jeh}]` ; refus `422` sur `phases`, phase nommée, si une somme ne tombe pas juste) ; `completer` envoie `contexte` (4000 caractères au plus, refus `422` au-delà) — proposé aussi sous l'aperçu d'une analyse prête, « Préciser à Claude » (2026-10-27) |
| Confirmation (PHA-06) | `POST /api/v1/carte/phasage/appliquer` | l'analyse appliquée ; la carte relit ensuite le contexte, les JEH par intervenant de HUB-03 venant de changer |
| Aperçu d'une génération (HUB-08, HUB-09) | `POST /api/v1/carte/generation/simulation` | `demandes` — ce que la fenêtre demande, **décidé par le serveur** (§5.7), liste ordonnée d'une union discriminée par `sorte` : `intervenant` (`hubspot_contact_id` retenu ou `null`, `modifiable` faux quand le document d'origine le fixe, `options` : identifiants de contact nommés par la carte), `livrable` (`livrable_id` ou `null`, `options` `{id, numero, nom}`), `type_client` (une condition du template interroge une balise de source `etude.type_client`, GEN-14 : `type_client` `particulier` ou `entreprise`, pré-rempli du dernier choix sinon d'après l'entreprise associée, `enregistre`), `acompte` (PC, CE, BC : `actif`, `pourcentage`, `enregistre`, `montants` `{total_ht, acompte_ht, solde_ht, acompte_ttc, solde_ttc}` ou `null` — un acompte non enregistré est une donnée manquante d'origine `acompte`), `phases` (PC, CE, BC dotées de phases : `phases` pré-remplies `{numero, titre, description, offerte, optionnelle, nb_jeh, semaine_debut, semaine_fin, intervenants}`, `intervenants` entre qui répartir), `livrables` (PC, CE, BC, PVF : `livrables` `{id, nom, format, fonctionnalites, utilisation, ressources, phase}`, `phases` de rattachement `{numero, titre}`), `elements_client` (PC, CE, BC : `elements_client` `{nom, format, fonctionnalites, utilisation, ressources, phases}`, `phases` de rattachement `{numero, titre}`), `confirmation` (`document_id` conservé, `avenant` suggéré `{id, code, libelle}` ou `null`) ; une désignation non répondue arrête l'aperçu (`generation_possible` faux, ni manques ni régénération). `generation_possible`, `donnees_manquantes` (chacune avec `libelle`, `origine_libelle`, `message` **déjà rédigés** et le chemin `source` de la balise — un taux de rétribution non fixé y figure, origine `retribution`, et renvoie à HUB-12), `regeneration` (`issue`, `message`, `document`), `nom_fichier`, `type_libelle`, `famille_libelle` ; `sources_indisponibles` va au `logger`, ce sont des codes machine. Corps : `type_document_id`, `hubspot_contact_id` et `livrable_id` (réponses aux désignations), `document_parent_id` (document d'origine d'un avenant, `null` sinon ; refus `422`, `409 document_parent_non_signe` ou `404` affichés avec le message du serveur). **Écriture** : elle resynchronise (MET-10), donc un `read` reçoit 403 |
| Acompte d'une PC, CE ou BC (GEN-18) | `POST /api/v1/carte/generation/acompte` | l'**aperçu recalculé** de la même cible, qui remplace l'affiché sans seconde simulation. Corps : celui de l'aperçu, plus `actif` et `pourcentage` (de 1 à 99 inclus, au centième, actif ou non ; la carte règle par pas de 1). Écrit le bloc `acompte` du JSON, le même pour la PC, la CE et le BC (un choix fait à l'une pré-remplit l'autre), journalisé, après resynchronisation (MET-10). Refus `422 pourcentage_hors_plage`, `422 pourcentage_au_centieme`, `422 acompte_non_attendu` (ni PC, ni CE, ni BC), avant la resynchronisation, affichés avec le message du serveur |
| Type de client (GEN-14) | `POST /api/v1/carte/generation/type-client` | l'**aperçu recalculé** de la même cible, qui remplace l'affiché. Corps : celui de l'aperçu, plus `type_client` (`particulier` ou `entreprise`), envoyé dès que la liste « Client » change. Écrit le champ `type_client` du JSON, journalisé, après resynchronisation (MET-10) ; un phasage incohérent seul ne le refuse pas (`type_client_generation`). Refus `422 type_client_non_attendu` (le template du type n'interroge pas le type de client : l'aperçu ne le demande pas), avant la resynchronisation, affiché avec le message du serveur |
| Correction des phases, des livrables et des éléments client (GEN-17) | `POST /api/v1/carte/generation/correction` | `apercu` (l'**aperçu recalculé**, qui remplace l'affiché) et `incoherences_creees` (`nature_libelle`, `comparaison`, `message`) — annoncées (MET-17) ; un phasage incohérent — un livrable ou un élément client sans phase compris (GEN-16, 2026-10-20) — n'empêche pas la correction, qui peut le lever, mais l'aperçu rendu est alors non générable. Corps : `type_document_id` et `document_parent_id` de la cible de l'aperçu (`apercu.cible` : le BC d'un BC rectificatif, `null` hors avenant), `phases`, `livrables` et/ou `elements_client` (formes de `/phasage/corriger` ; un livrable ajouté sans `id`), `confirmation: true`. Écrit le JSON, journalisé, après resynchronisation (MET-10). Refus `422` (`liste_non_corrigee`, refus du document d'origine comme à l'aperçu, `nombre_de_phases`, identifiant de livrable inconnu) affichés avec le message du serveur ; `409 correction_incoherente` (`ecarts: ["repartition_a_saisir"]`, rien d'écrit) si, à plusieurs intervenants, la répartition en omet un de la transaction relue — la carte relance l'aperçu, refus affiché, et l'éditeur garde la saisie en ajoutant l'intervenant (des JEH donnés à un contact qui n'est plus intervenant sont, eux, enregistrés puis signalés) ; type, document d'origine et désignation fournie (intervenant, livrable) sont contrôlés avant toute écriture |
| Génération (HUB-08, HUB-09) | `POST /api/v1/carte/generation` | le contexte complet, appliqué tel quel — l'entrée apparaît dans sa section ou sous son intervenant ; ses `avertissements` (une diapositive à reprendre à la main, GEN-12), affichés en tête de carte jusqu'au contexte suivant, toujours vides ailleurs. Même corps que l'aperçu, `document_parent_id` compris, les désignations étant celles des demandes de l'aperçu affiché. `confirmation` n'est envoyé que sur accord explicite, quand l'aperçu porte la demande `confirmation`, après la suggestion d'avenant (GEN-06). Une fenêtre qui écrit le JSON (acompte, correction des phases et des livrables, GEN-17/18) n'a pas de champ ici : elle s'enregistre par sa route, avant la génération, et rend l'aperçu recalculé (cahier §5.7) |
| Rétribution des intervenants (HUB-12, GEN-08) | `POST /api/v1/carte/retribution/lecture` · `POST /api/v1/carte/retribution` | la fenêtre : un taux par intervenant de l'étude, `nb_jeh`, `inhabituel`, seuils et message servis. Seuls les taux **modifiés** sont envoyés — un intervenant omis garde le sien. **Écritures** : elles resynchronisent (MET-10), donc un `read` reçoit 403 |
| Export PDF (HUB-10) | `POST /api/v1/carte/documents/pdf` | le contexte complet : `lien_pdf` du document est renseigné |
| Aperçu d'un envoi en signature (SIG-02, SIG-04) | `POST /api/v1/carte/documents/signature/apercu` | `document_id`, `envoyable`, `signataires` (`ordre`, `role`, `role_libelle`, `nom`, `email`, `refus`) — nom et e-mail lus à l'instant, affichés dans la confirmation seulement (MET-18). Corps `{hubspot_deal_id, document_id}` ; `write` requis |
| Envoi, annulation, relance (SIG-04, SIG-08) | `POST /api/v1/carte/documents/signature` · `…/signature/annulation` · `…/signature/relance` | le contexte complet : `signature` du document (`statut`, `statut_libelle`, `signataires` avec `statut_libelle` et `horodatage`, `motif_fin`, `lien_pdf_signe`, `actions`). Refus `409` (`details.raison` : `signature_desactivee`, `document_non_signable`, `signature_en_cours`, `signataire_manquant`, `emplacement_signature_absent`, `pdf_illisible`, `credits_insuffisants`, `aucun_envoi_en_cours`, `signature_terminee`) affichés avec le message du serveur |
| Frais de l'étude (HUB-11) | `POST /api/v1/carte/frais/lecture` · `POST /api/v1/carte/frais` | `prix_sans_frais` et, par frais, `montant` et `pourcentage_defaut` ; la part du prix total signé se recalcule dans la carte. L'écriture envoie les **deux** frais, chacun `{mode, valeur}` (`mode` : `pourcentage` ou `montant`) : le serveur les fige en euros. `422` si les % atteignent 100 % ensemble ou portent sur un prix inconnu. **Écritures** : elles resynchronisent (MET-10), donc un `read` reçoit 403 |
| Liage (AUTH-05) | refus `account_link_required` de n'importe quelle route | `details.url_liage` |

`api/types.ts` est un **miroir écrit à la main** du contrat OpenAPI : la carte est compilée
séparément et ne peut pas dériver ses types comme le fait l'admin web. Un miroir dérive — c'est
arrivé deux fois, sans qu'aucune suite ne le signale (champs jamais servis, puis `lien_admin`
servi mais ignoré). Le garde-fou vit côté backend, `tests/test_contrat_carte.py`, et **lit les
sources de la carte** : `api/client.ts` (routes, méthodes, paramètres de requête, corps — et
chaque route de carte servie doit être appelée), `api/types.ts` (chaque champ confronté au schéma
OpenAPI de la réponse, dans les deux sens : présence, nullabilité, type de base, valeurs d'enum ;
un champ servi mais non déclaré échoue aussi), `components/erreurs.tsx` (chaque code du backend a
un écran ou un repli déclaré), `config.ts` et `app-hsmeta.json` (base des appels dans
`permittedUrls.fetch`). Il échoue aussi sur un champ déclaré dans `types.ts` et lu nulle part.
Les schémas servis à la carte lui sont propres (`backend/app/schemas/carte.py`) et ne portent que
ce qu'elle lit ; les libellés (statuts, provenance, natures d'incohérence) arrivent rédigés par le
serveur (`backend/app/core/libelles.py`), la carte n'en tient aucune table. Toute modification
de ces fichiers se vérifie par `python -m pytest -q tests/test_contrat_carte.py` depuis
`backend/`, dans le même commit.

HubSpot relaie ces requêtes depuis ses serveurs, y appose la **signature v3**
(`X-HubSpot-Signature-v3`, `X-HubSpot-Request-Timestamp`) et l'identité de l'utilisateur
(`userId`, `userEmail`, `portalId`, `appId` en paramètres de requête). Le backend **vérifie la
signature avant tout traitement métier** (AUTH-03, NFR-01) et n'accorde jamais de confiance à ce
que la carte déclare d'elle-même.

Limites imposées par HubSpot à `hubspot.fetch()`, à connaître côté backend : 20 requêtes
simultanées par app et par compte (au-delà : 429), délai par défaut 15 s (maximum 120 s),
1 Mo par requête **et** par réponse, une nouvelle tentative automatique sur 5xx. C'est la limite
de 1 Mo qui fait déposer le PDF du phasage (Lot 2) sur une page de `docs.etic-insa.com` ouverte
par un lien signé à usage unique, et non par `hubspot.fetch()` (AUTH-09, §4.5).

Le délai est réglé par appel dans `api/client.ts` : **15 s** partout, **90 s** sur les trois
routes de génération. NFR-10 accorde 60 s à une génération — resynchronisation, copie du template
Google, remplacement des balises, export PDF — et un `hubspot.fetch()` interrompu au bout de 15 s
n'annule rien côté serveur : le document existerait sans que l'utilisateur le sache. 90 s laissent
la marge de NFR-10 sous le plafond de 120 s du SDK.

`src/app/cards/api/types.ts` est le **miroir côté carte** du contrat ; la source de vérité reste
l'OpenAPI généré par FastAPI. Tous les champs y sont lus **défensivement** : un champ absent
dégrade l'affichage, il ne casse jamais le rendu (NFR-06).

## Tests de la carte

`vitest`, sur le modèle de `legacy-card-converter` (exemple officiel, plateforme 2026.03) :

```bash
cd hubspot-card/src/app/cards
npx vitest run CarteEtude.test.tsx     # un fichier, en itération
npm test                               # toute la suite (scripts/verifier.sh carte la joue)
```

**Rendu sans navigateur.** `createRenderer('crm.record.sidebar')` de
`@hubspot/ui-extensions/testing`, livré avec le SDK, rend les composants dans son propre arbre :
ni jsdom ni react-dom, d'où l'environnement `node`. On y cherche un composant du SDK (`find(Button,
…)`, `findByTestId`), on lit `.text` et `.props`, on déclenche un événement par
`.trigger('onClick')`. `mocks.context` (transaction `123`) et `mocks.actions` (espions
`openIframeModal`, `closeOverlay`…) se passent à `CarteEtude` ou `CarteResume`, exportées pour cela ;
`useExtensionActions` et `useExtensionContext` sont simulés d'office. Hors de HubSpot,
`hubspot.extend` ne fait rien : importer le point d'entrée est sans effet.
`test-utils/rendu.tsx` fait ce montage pour l'un ou l'autre emplacement :
`rendreCarte(Composant, 'crm.record.sidebar' | 'crm.record.tab')`, une transaction par rendu,
avec `appelsPour`, `transactionDe` et `avecTexte`.

**Le réseau n'est pas simulé par le SDK** : `hubspot.fetch` y appelle un `self.hsFetch` qui
n'existe pas. Deux niveaux, donc :

- `api/client.test.ts` teste le client contre `vi.spyOn(hubspot, 'fetch')` : URL, timeout,
  enveloppe d'erreur, réponse illisible, service injoignable, journalisation ;
- les tests de composants simulent les fonctions de `api/client.ts` par `vi.mock` (en gardant les
  vraies par `importOriginal`) ; les hooks, eux, tournent pour de vrai.

**Deux attentes.** `rendu.waitFor` n'est revérifié qu'à un changement de l'arbre rendu : il sert à
attendre un rendu. Un appel simulé s'attend par `vi.waitFor`, revérifié à intervalle.

**Couvert** : l'aiguillage d'états de `CarteEtude.tsx` (chargement, liage requis, erreur
bloquante, étude absente, quatre onglets, incohérence ouverte, resynchronisation en échec), les
taux et les frais réglés en place, la fenêtre de génération unique et l'échec d'un export dans son
onglet, `CarteResume.tsx` (l'aperçu des documents), celui d'`AiguillageCarte` dans les deux
emplacements, les drapeaux d'écriture (`drapeaux.ts`, une ligne par combinaison
d'`actions_fermees`), le fournisseur `ContexteEtude`, les messages de `components/erreurs.tsx`,
l'écran de liage, le corps d'une phase corrigée (`corrections.ts`). **Pas encore** : le suivi du
phasage (`usePhasage`, sa cadence se teste avec `vi.useFakeTimers`), et la tenue de la carte face à une réponse incomplète — un champ absent doit
dégrader l'affichage sans casser le rendu, ce qu'aucun type ne garantit à l'exécution.

Ce que ces tests ne voient pas : le rendu réel dans HubSpot (`permittedUrls`, signature,
fenêtres iframe, mise en page), vérifié à la main par `hs project dev` ou sur le portail. La
jonction avec l'API, elle, est gardée par `backend/tests/test_contrat_carte.py`.

---

## Décisions du cahier et suite (§15, Lot 2)

Plus aucune question du cahier ne reste ouverte pour la carte :

- **§15.4** — refus ou échec du liage : carte bloquée, message explicite, relance du liage, aucune
  donnée (§4.3). C'est le comportement actuel (`EtatLiageRequis.tsx`).
- **§15.2** — « Gestion trésorerie » reste un affichage ; ses actions relèvent du Lot 3 (§7.4).
  « Gestion intervenants » porte les JEH, les documents de chaque intervenant (HUB-03) et leur
  génération (HUB-09).

Le Lot 2 est **livré** dans les emplacements d'actions (§7.3), réservés à `eticdocs.write` et
retirés tant qu'une incohérence est signalée (§7.1) : le phasage technique du dépôt à l'application
(HUB-07), la création d'un document d'étude (HUB-08) ou intervenant (HUB-09), l'export PDF
(HUB-10). Exception de MET-10, décidée par le serveur et non par la carte : chaque incohérence
porte `actions_fermees`, les actions qu'elle refuse (`synchronisation_action.actions_fermees`,
une seule table `ACTIONS_TOLERANTES`). Une incohérence qui en ferme au moins une ferme les
écritures (`ecritureOuverte`, `drapeaux.ts`) ; `ACTION_APERCU` ferme les fenêtres de génération
(`generationOuverte`), `ACTION_PHASAGE` le phasage (`phasageOuvert`). Un phasage incohérent seul
ferme la rétribution, les frais et l'export, et laisse ouverts le phasage, qu'on reprend pour le
corriger, et les fenêtres de génération : leur correction, leur acompte et leur type de client
s'enregistrent, leur
aperçu sert l'incohérence dans `incoherences_ouvertes` (rédigée comme le bandeau,
`IncoherencesOuvertes.tsx`) et « Générer » reste désactivé jusqu'à concordance, comme dans
l'admin. Un livrable à rattacher ne ferme rien. La fenêtre renvoie telle quelle la `cible` que sert
l'aperçu ; un refus de génération ou de correction ne resimule que s'il dit que l'étude a bougé
(`client.refusARevoir` : `brouillon_modifie`, `brouillon_concurrent`, `avenant_concurrent`,
`numero_intervenant_concurrent`, `etude_incoherente`, `correction_incoherente` — une correction
dont la répartition omet un intervenant ajouté dans HubSpot : l'aperçu relancé recharge l'éditeur
avec lui —, confirmation requise), et les données manquantes d'un `409 donnees_manquantes` se lisent dans le
refus (`donneesManquantesDuRefus`). Les actions non idempotentes (génération, phasage, rétribution) sont protégées contre le
rejeu (NFR-09) : une requête signée rejouée est refusée en 401. Deux clics, eux, feraient deux
requêtes signées distinctes, toutes deux acceptées. Le bouton désactivé pendant l'action
(`actionEnCours`) ne suffit pas pour la génération, qui crée un document : `disabled` parvient à
l'hôte HubSpot de façon asynchrone. `useGeneration.generer` pose donc un verrou synchrone
(`generationEnVol`), et un second clic arrivé avant la réponse n'envoie rien. Le changement de statut d'un document reste hors de la carte (DATA-03) ;
l'envoi en signature relève du Lot 3 (§7.4).
