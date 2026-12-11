# Carte HubSpot ETIC Docs

Projet développeur HubSpot (app privée + UI Extension React) affichant deux cartes **ETIC Docs**
sur la fiche **Transaction** : la carte d'étude (colonne du milieu) et l'aperçu des documents
(barre latérale droite).

Références : `CAHIER_DES_CHARGES.md` §6.1 et §7 (périmètre), §4.3 (identité), §12 (charte) ;
`ARCHITECTURE.md` §5.2, §7 et §9 ; contrats HubSpot côté backend : `INTEGRATIONS.md` §1.

---

## Installation et déploiement

### 1. Installer le CLI HubSpot

```bash
npm install -g @hubspot/cli@latest
hs --version
```

### 2. Authentifier le compte

```bash
hs account auth
```

Ouvre le navigateur, demande de choisir le portail ETIC et enregistre la configuration.

> **Emplacement du fichier.** Le CLI écrit `~/.hscli/config.yml`, un fichier **global à
> l'utilisateur**, et *non* un `hubspot.config.yml` dans le dossier du projet comme le faisaient
> les versions ≤ 6. Il contient une **clé d'accès personnelle**. Le `.gitignore` racine exclut
> encore `hubspot.config.yml`, par sécurité, au cas où une commande produirait un fichier local.
> **Aucun secret HubSpot ne transite par le dépôt.**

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
termine. Voir la carte rendue dans une fiche : skill `/voir-carte` (contrôle de fin de
fonctionnalité).

Sert la carte depuis le poste local dans un portail — le **compte de test développeur**
(`hs account list` le marque `[test account]`), jamais 8632125. HubSpot exige un upload sur ce
compte avant : `/deployer-carte dev`. Au premier upload, l'app y est créée : l'installer et poser
les cartes comme en production (§ 6 et 7).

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
est celui que déclare le relais) ; ETIC Members n'est jamais appelé (liaison posée à
l'initialisation, droits du membre de démo par `X-Mock-*`). Détail :
`backend/scripts/carte_locale.py`.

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

Ni `lint` ni `validate` ne modifient de fichier ni ne créent de build. `validate` télécharge ses
schémas depuis l'API HubSpot : il ne se joue pas hors ligne.

### 6. Uploader et déployer

```bash
cd hubspot-card
hs project upload --account 8632125 -m "$(git rev-parse --short HEAD)"
```

L'auto-deploy est actif : un build réussi part **directement en production**, sans
`hs project deploy` (qui ne sert qu'à redéployer un ancien build). Le message `-m` rattache le
build au commit ; l'upload envoie le dossier tel qu'il est sur le disque, d'où l'exigence d'un
arbre commité. Un build réussi ne prouve pas le rendu : le SDK accepte des propriétés que
HubSpot ignore à l'affichage — vérifier sur une fiche Transaction.

### 7. Poser la carte sur la fiche Transaction

Un upload **ne fait pas apparaître une carte** : chacune doit être ajoutée à la vue. L'app en a
deux, que la bibliothèque nomme **Étude ETIC Docs** (la **carte d'étude**,
`etic-docs-etude-hsmeta.json`, colonne du milieu) et **Documents ETIC Docs** (l'**aperçu des
documents**, `etic-docs-card-hsmeta.json`, barre latérale droite). HubSpot veut un titre unique
par carte de l'app, comparé aussi au build déjà déployé : le titre « ETIC Docs » reste pris et ne
peut être donné à une nouvelle carte.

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

**Savoir ce qui est en production.** Chaque build porte en message le hash court du commit
uploadé (§ 6) : la liste des builds du projet (portail → Development → Projects → `etic-docs`)
le donne, à comparer avec `git log --oneline -1 -- hubspot-card/` sur `main`. Le backend se
déploie à part, par un push sur `main` (`EXPLOITATION.md` §1) : une carte qui appelle une route
ou lit un champ nouveau ne s'uploade qu'une fois ce backend en production (garde-fou de
`/deployer-carte`).

**Ce qui est acquis.** Les app cards privées des projets développeur fonctionnent sur
l'abonnement réel d'ETIC : la carte s'est affichée sur le portail de production, à l'emplacement
barre latérale. Les quatre premiers scopes du tableau « Scopes » y ont été acceptés tels quels
(un scope inexistant fait échouer l'upload) ; `crm.objects.owners.read` a son point ouvert.

**Ce qui reste à prouver.** Qu'une carte s'affiche ne veut pas dire qu'elle **affiche les
données**. La chaîne carte → backend sur le portail de production fait partie des recettes de
bout en bout encore à jouer (cahier §13.2, §13.4) ; tant qu'elle n'y est pas constatée, la carte
n'est pas une fonctionnalité vérifiée. En cas d'erreur, partir du titre affiché (« Diagnostic »
ci-dessous) ; les causes déjà rencontrées sur le portail y figurent (identité lue dans la query
string, URI signée décodée, liage sans cookie, types de la carte en désaccord avec l'API).

---

## Diagnostic — la carte s'affiche mais reste en erreur

La carte respecte NFR-06 : elle n'affiche jamais d'erreur brute, donc **le titre affiché est
l'information de diagnostic**. Le tableau ci-dessous le traduit en cause et en correction.

| Titre affiché par la carte | Code backend | Cause | Correction |
|---|---|---|---|
| **Session non reconnue** | `unauthenticated`, `details.raison = signature_absente` / `signature_invalide` / `horodatage_*` | **Signature v3 rejetée.** Backend qui ne décode pas l'URI avant de la signer (ci-dessous), `HUBSPOT_APP_SECRET` absent ou faux côté backend (c'est le **secret client** de l'app privée, pas le jeton d'accès), ou reverse proxy qui n'écrase pas `X-Forwarded-Proto` / `X-Forwarded-Host` — l'URI reconstruite diffère alors de l'URI signée. | Backend à jour ; action humaine n°2 ; pour le proxy, `INTEGRATIONS.md` §1.3. |
| **Session non reconnue** | `unauthenticated`, `details.raison = identite_hubspot_absente` | **Signature valide, identité introuvable.** Le backend lit `userId` / `portalId` / `userEmail` dans la query string ; un backend ancien cherchait `hubspot_user_id`. | Redéployer un backend à jour. Ne **jamais** ajouter de repli sur un en-tête ou sur le corps (`INTEGRATIONS.md` §1.4). |
| **Session non reconnue** | `unauthenticated`, `details.raison = identite_hubspot_ambigue` | **Signature valide, identité en double.** `userId`, `portalId` ou `userEmail` figure plusieurs fois dans la query string : la carte en a posé un elle-même dans l'URL passée à `hubspot.fetch()`. | Retirer ce paramètre de l'appel de la carte : c'est HubSpot qui les ajoute (`INTEGRATIONS.md` §1.4). |
| **ETIC Docs indisponible** | `reponse_illisible` | Échec **avant** toute réponse : URL hors `permittedUrls.fetch`, backend injoignable, timeout (15 s, 90 s sur les routes de génération), ou réponse non-JSON (page d'erreur du reverse proxy). Le message affiché est neutre ; la cause technique est dans les traces (ci-dessous). | Vérifier que `https://docs.etic-insa.com/api/v1/carte` répond, et que `config.ts` et `permittedUrls.fetch` coïncident. Action humaine n°4. |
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

HubSpot calcule la signature v3 sur l'URI **après avoir décodé** une liste fermée de séquences
percent-encodées (liste et en-têtes : `INTEGRATIONS.md` §1.3) ; le backend applique le même
décodage avant de recalculer la signature (`backend/app/auth/hubspot_signature.py`).
**Symptôme d'un backend qui ne le fait pas** : toutes les requêtes de la carte, liage compris,
rejetées en `401 signature_invalide` (titre « Session non reconnue ») — `hubspot.fetch()` ajoute
`userEmail=…%40etic-insa.com` à **chaque** appel, et la query string brute ne correspond jamais à
l'URI signée. C'est la cause probable du premier blocage constaté au portail.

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
10 minutes. Un lien périmé ou déjà ouvert se remplace en rouvrant la fiche. Un refus ou un échec
du liage laisse la carte bloquée, sans aucune donnée, avec un message explicite et la relance du
liage (cahier §4.3, §15.4).

### Où lire la cause technique

Le corps de la réponse 401 porte `error.details.raison` : c'est **lui** qui départage les causes
d'une « Session non reconnue » ci-dessus. Il se lit dans l'onglet réseau du navigateur, sur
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

- **Côté serveur** : toute réponse de la carte, refus et pannes compris, porte son relevé étape
  par étape — champ `chronometrage` du corps JSON (le relais de HubSpot ne rend pas les en-têtes
  à la carte), en-tête `Server-Timing` pour un appel direct, et une ligne `carte.chronometrage`
  (`route`, `statut`, `etapes_ms`) dans les logs du conteneur `api`.
- **Côté carte** : `api/client.ts` joint ce relevé à la durée qu'elle a vue. Au-delà de 1,5 s, un
  `warn` « lent » part dans les traces de l'app privée (même emplacement que ci-dessus) :
  `[ETIC Docs] GET /contexte lent : 2300 ms vus par la carte (statut 200) ; serveur 640 ms
  (verification_hubspot 3, liaison 2, droits 90, lecture 25, coherence 600, noms 410), relais 1660 ms ;
  requete <X-Request-ID>`. Un appel injoignable donne sa durée (délai dépassé ou refus immédiat).
  Le serveur fixe le seuil de journalisation (`CARTE_SEUIL_LENT_MS`, `.env.example`) : à 0,
  chaque appel est journalisé, en `info` sous 1,5 s.

| Étape | Ce qu'elle couvre |
|---|---|
| `verification_hubspot` | Vérification de la signature HubSpot v3 (une étape nommée « signature » sortirait masquée des logs) |
| `liaison` | Résolution du compte lié, en base (rapprochement automatique la première fois) |
| `droits` | `/authz/permissions` d'ETIC Members, en cache 30 s par membre |
| `coherence` | Relecture de la transaction dans HubSpot (bornée à 4 s), puis mise à jour des incohérences |
| `lecture` | Étude, JSON d'étude et documents, en base (et, pour `/contexte?verifier=false`, les incohérences déjà connues) |
| `correction` | `/contexte` : corrections proposées, en base — seulement s'il y a des incohérences ouvertes et un compte `eticdocs.write`, après `coherence` |
| `noms` | `/contexte` : noms et validité des intervenants (nom et type de contact), lus dans HubSpot — **en même temps** que `coherence` |
| `total` | De l'entrée dans l'API (session, limiteur de débit, base comprises) au départ de la réponse |

`resume` (carte de la barre latérale) n'a que `verification_hubspot`, `liaison`, `droits` et `lecture`
(étude et documents) : ni `coherence`, ni `noms` — elle ne lit rien dans HubSpot. `phasage` (lu
au premier affichage de l'onglet Analyse, puis toutes les 6 s pendant une analyse) n'a, de même,
que `lecture` après la garde.

Dans `/contexte`, la relecture de la transaction (`coherence`) et celle des noms (`noms`) partent
ensemble, après la lecture en base qui donne les intervenants : leurs durées se recouvrent, et la
somme des étapes dépasse alors `total`. Une ouverture de fiche fait **trois** `hubspot.fetch()`
en parallèle : `/contexte` et `/contexte?verifier=false` (carte du milieu, qui s'affiche dès le
second, écritures masquées jusqu'au premier) et `/resume` (carte de droite) ; puis
`/dossier-drive` si l'étude a des documents.

Lecture : si la durée vue par la carte dépasse largement le `total` du serveur, le temps se perd
dans le relais HubSpot, hors de portée de l'API. Sinon, l'étape la plus longue désigne la cause.

**Mesurer de bout en bout sur le compte de test.** `scripts/carte-locale.sh start` (§ 4) lance
l'API avec `CARTE_SEUIL_LENT_MS=0` : ouvrir des fiches du compte de test, puis lire chaque appel
dans la console du navigateur (lignes `[ETIC Docs]`) et le résumé du serveur par route avec
`scripts/carte-locale.sh mesures` (appels, médiane, maximum, médiane de chaque étape). Le
« relais » y est celui du serveur de `hs project dev` et du relais local, pas celui de HubSpot ;
ETIC Members n'y est pas appelé (`droits` nul) et la base est SQLite. Les lectures HubSpot
(`coherence`, `noms`) sont celles du vrai compte de test. Le relais de HubSpot ne se mesure
qu'en production, par les `warn` « lent » ci-dessus.

---

## Structure du projet

```
hubspot-card/
  hsproject.json              # nom, srcDir, platformVersion
  .hsignore                   # exclusions de l'upload, ancrées sur le projet (uploads depuis un worktree)
  src/app/
    app-hsmeta.json           # app privée : logo, scopes, permittedUrls, support
    logo-etic-docs.png        # logo de l'app (HubSpot n'accepte pas le SVG : png, jpg, gif, bmp)
    cards/                    # un seul package.json pour les deux cartes
      etic-docs-etude-hsmeta.json  CarteEtude.tsx    # carte d'étude (crm.record.tab), point d'entrée
      etic-docs-card-hsmeta.json   CarteResume.tsx   # aperçu des documents (crm.record.sidebar)
      extension.ts            # types d'extension des deux emplacements
      config.ts               # URLs et constantes — SEUL endroit à modifier par environnement
      drapeaux.ts             # drapeauxEcriture(contexte) : droits et actions fermées, pur
      format.ts, phasage.ts, avenants.ts, livrables.ts, corrections.ts   # logique pure, sans React
      commun/                 # modules communs à la carte et à l'admin, que l'admin importe par
                              #   leur chemin : TypeScript pur, sans aucun import hors de commun/
                              #   (règle ESLint) ; corrections.ts : modèle de l'éditeur de corrections
      api/openapi.gen.ts      # contrat /api/v1/carte/* généré (npm run gen:api), commité
      api/types.ts            # alias nommés vers les types générés, codes recopiés
      api/client.ts           # SEUL appelant de hubspot.fetch() : routes, timeouts, refus, logger
      hooks/                  # état et appels : lecture et liage, contexte, écritures, phasage,
                              #   génération, saisies, taux, frais, aperçu de signature
      contexte/               # FournisseurEtude + useEtude() (carte d'étude seulement)
      components/             # partagés : aiguillage d'états, erreurs.tsx (tous les messages),
                              #   liage, bandeau, liste de documents, phasage/, generation/, corrections/
      milieu/                 # mise en page de la carte d'étude : en-tête, onglets/, documents/,
                              #   generation/FenetreUnique.tsx (la seule fenêtre de génération)
      resume/                 # aperçu des documents : lecture seule, sans action
      test-utils/             # fabriques de réponses, rendreCarte(Composant, emplacement)
      *.test.ts(x)            # tests vitest, à côté du code testé (« Tests de la carte »)
```

Cette arborescence suit le gabarit officiel `private-app-get-started-template` de
[HubSpot/hubspot-project-components](https://github.com/HubSpot/hubspot-project-components) pour
la plateforme **2026.03** (`hsproject.json` à la racine, dossier `src/app` obligatoire,
`app-hsmeta.json` au niveau de l'app, un `package.json` par dossier de cartes) ; c'est aussi celle
des projets du dépôt d'exemples officiel (« Références officielles HubSpot » plus bas). Les
fichiers de configuration doivent se terminer par **`-hsmeta.json`** : sur 2026.03, un autre nom
n'est pas lu comme configuration de composant.

**Deux pièges de configuration, à ne pas « corriger ».** `objectTypes: ["DEALS"]` : pour les
objets standard, la [référence des app cards][ref-cards] rend la valeur insensible à la casse,
singulier ou pluriel ; `"DEALS"` (valeur du tableau officiel) et `"deals"` (celle des exemples)
sont équivalents. Le champ `description` d'une carte, absent des exemples, est valide selon la
même référence.

[ref-cards]: https://developers.hubspot.com/docs/apps/developer-platform/add-features/ui-extensions/extension-points/app-cards/reference

### Pourquoi `platformVersion: "2026.03"`

HubSpot publie deux versions datées par an (mars et septembre), chacune supportée 18 mois ; une
version hors support fait échouer les builds (c'est le cas de 2025.1). Les versions `-beta` ne
sont pas retenues pour un socle de production. Les projets d'exemples maintenus par HubSpot
déclarent tous `2026.03` : c'est la meilleure indication de la version qu'il considère comme
courante. Avant de monter de version, vérifier ce qu'ils déclarent.

---

## Références officielles HubSpot

**Avant d'inventer un motif, regardez le dépôt d'exemples officiel :**

> **[github.com/HubSpot/ui-extensions-examples](https://github.com/HubSpot/ui-extensions-examples)**
> — projets complets maintenus par HubSpot, sous licence MIT, en `platformVersion 2026.03`.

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
| **Actions des onglets** (cahier §7.3, §7.4) | `design-patterns/FormModal`, `FormMultistep`, `overlay-example` | Formulaires en modale et parcours multi-étapes : le moule de la génération (HUB-08, HUB-09), de la confirmation d'une action de signature (`milieu/documents/FenetreSignature.tsx`), du suivi du phasage (HUB-07) et des saisies en place (HUB-11, HUB-12). |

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
| Version du SDK | `"@hubspot/ui-extensions": "latest"` | version exacte, épinglée | `latest` fait dépendre un build reproductible de la date du `npm install`. On suit la dernière version, on ne la subit pas : la montée se fait par un commit. |
| `package-lock.json` | ignoré par `.gitignore` | **commité** | Même raison : deux installations doivent produire le même arbre de dépendances. |
| `tsconfig.json` | absent de la plupart des exemples | présent, `strict` | Une carte non typée qui lit un JSON d'API se casse silencieusement en production. |
| Extensions dans les imports | `from './components/X'` | `from './components/X.tsx'` | Cohérent avec `moduleResolution: Node16` et avec les déclarations livrées par le SDK lui-même, qui importent en `.ts`. |
| Emplacement des tests | dossiers `__test__/` | `X.test.tsx` à côté de `X.tsx` | Convention de l'admin (`frontend/src/`) : un seul usage dans le dépôt. |
| Bloc `support` de l'app | 4 champs, tous renseignés | **`supportEmail` seul** | Les trois autres (`documentationUrl`, `supportUrl`, `supportPhone`) sont facultatifs et ETIC n'a rien à y mettre aujourd'hui. Un champ vide ou pointant vers une page inexistante vaut moins que pas de champ. |
| Bornes de `typescript-eslint` et `jiti` | `"^8"` dans le gabarit | borne basse explicite, `jiti` ajouté | `hs project lint` exige un minimum (`typescript-eslint ≥ 8.46.4`, `jiti ≥ 2.6.1`) et lit la **borne basse de la plage déclarée** : `"^8"` est refusé — le gabarit officiel ne passe pas son propre linter. |

---

## Périmètre fonctionnel livré

Les exigences sont dans le cahier (§7 et les HUB-xx, GEN-xx, PHA-xx, SIG-xx qu'il cite) ; cette
section dit où elles vivent dans le code et ce que le code ne montre pas d'emblée.

**Carte d'étude (colonne du milieu, `CarteEtude.tsx`)** — cinq **onglets** ; tout se fait en
place, sauf la génération (cahier §7.1, §15.31).

| Zone | Contenu | Où |
|---|---|---|
| En-tête | numéro, fraîcheur, « Rafraîchir la synchro » (HUB-04 : offert à tout compte `write`, incohérence ou non — c'est elle qui lève une incohérence corrigée dans HubSpot ; un renommage lui répond `study_number_mismatch`), « Ouvrir l'admin » (`manage`, HUB-05) ; une ligne dit pourquoi des actions manquent ; puis le bandeau des incohérences et sa correction, les échecs de l'en-tête, l'avertissement GEN-12 | `milieu/EnTeteEtude.tsx`, `milieu/EtudeMilieu.tsx` |
| **Documents** | « Nouveau document » (types de cible étude), le tableau Type · Document · Statut · PDF · « … » (« Réexporter en PDF », « Faire un … » par avenant possible, actions de signature ; « Exporter » dans la colonne PDF tant qu'il n'y en a pas), avenants sous leur origine (« ↳ »), avis de liste incomplète ; puis les livrables, chacun avec « Nouveau PVFR » et ses documents | `milieu/onglets/OngletDocuments.tsx`, `milieu/documents/` |
| **Intervenants** | tableau Intervenant (sa validité en pastille, le libellé en infobulle) · JEH · Taux (%) · Documents · menu « … » (« Nouveau RM ») ; un document par ligne : son code en lien Drive, la pastille de son statut (le détail en infobulle), ses PDF et le menu « … » de toutes ses actions ; taux réglés en place, lus à l'affichage de l'onglet, un seul « Enregistrer les taux » ; si l'app Slack est configurée, « Ouvrir le canal Slack » et le bouton « Canal Slack » (HUB-14), avec le bilan de son dernier clic | `milieu/onglets/OngletIntervenants.tsx`, `hooks/useRetribution.ts`, `hooks/useCanalSlack.ts` |
| **Contenu** | le JSON d'étude en vigueur : tags des totaux (phases, JEH, prix), puis des blocs dépliables fermés — Phases, Livrables, Éléments à fournir par le client, Synthèse — rendus comme l'aperçu d'une analyse (`components/BlocsContenu.tsx`, partagé) ; lu à chaque affichage de l'onglet et relu sous lui après une resynchronisation (`GET /carte/contenu`). Un seul « Corriger » (droits du phasage, étude à phases) ouvre à la place des blocs l'éditeur de la fenêtre de génération suivi des champs de la synthèse, enregistrés en un appel (`POST /carte/contenu/correction`, GEN-17 ; la synthèse n'y part que modifiée) ; le bouton d'une incohérence qui sert `reparation_contenu` (« Corriger la répartition des JEH », « Rattacher aux phases », « Corriger le contenu »), dans le bandeau, mène à cet onglet et ouvre l'éditeur sur les seuls éléments en cause, sans la synthèse. Sur une convention cadre, la seule synthèse (description, objectifs en liste), sans correction | `milieu/onglets/OngletContenu.tsx`, `hooks/useContenu.ts`, `components/BlocsContenu.tsx` |
| **Analyse** (identifiant d'onglet `phasage`) | `StepIndicator` Dépôt → Analyse → À vérifier → Appliqué et tout le parcours, dans l'onglet : dépôt d'un PDF ou analyse d'une PC, d'une CE ou d'un BC de l'étude (confirmée quand une analyse ouverte serait abandonnée), source affichée, « À compléter » (bloquants comptés, facultatifs repliés, chaque ligne ouvre la correction de son seul élément), « Ce qui change », « Mis à jour dans HubSpot », « Appliquer » grisé tant qu'un manque bloque. Sur une convention cadre, parcours réduit (cahier §5.6) : dépôt ou choix de la CC, aperçu de la synthèse et du type de client, « ! » des deux dates, correction par `CorrectionConventionCadre` (description, objectifs, type de client), « compléter », « Appliquer » | `milieu/onglets/OngletPhasage.tsx`, `components/phasage/`, `hooks/usePhasage.ts` |
| **Trésorerie** | règle de chaque frais saisie en place (% ou €, équivalent pendant la saisie), pré-remplie avec la règle effective, lue avec les frais de la transaction HubSpot à l'affichage de l'onglet ; l'onglet dit que ces règles s'appliquent à chaque import du phasage, et montre le montant total sans frais (« tiré du phasage » ou « saisi dans HubSpot »), les frais, le montant total et le montant actuel de la transaction ; « Enregistrer dans HubSpot » enregistre les règles et écrit les montants, puis relit le contexte (bandeau des incohérences) ; puis les documents FA/FI/FS, sans action ni génération | `milieu/onglets/OngletTresorerie.tsx`, `hooks/useFrais.ts` |
| Génération | **une seule** pour toute la carte, ouverte avec la cible de son déclencheur (étude, intervenant, livrable, document d'origine) ; type imposé quand il est seul (RM, PVFR) ; une donnée manquante qui se corrige dans un onglet porte le bouton de sa `destination` (« Régler les taux », « Corriger la synthèse », « Ouvrir l'analyse »), qui referme la fenêtre et ouvre l'onglet, seulement s'il y offre la correction | `milieu/generation/FenetreUnique.tsx`, `components/generation/`, `hooks/useGeneration.ts` |

**Règles d'affichage.** Une action interdite (droit `read`, écritures suspendues) est
**masquée**, jamais désactivée ; l'en-tête dit pourquoi. L'échec d'une action s'affiche dans son
onglet : l'export PDF dans l'onglet d'où il part, le phasage, les taux et les frais dans le leur ; celui d'une action
de signature, dans sa fenêtre de confirmation, qui reste ouverte. Verbes : « Nouveau … » ouvre,
« Générer » produit ; « Réessayer » après une erreur, « Revérifier » pour un contrôle,
« Rafraîchir la synchro » pour HubSpot. Un compte `read` ne voit pas la colonne des taux : leur
lecture est une écriture côté serveur (`/retribution/lecture` exige `eticdocs.write`).

**Carte de droite (`CarteResume.tsx`, barre latérale)** : un aperçu des documents de l'étude et
le lien du PDF de son phasage technique, en lecture seule, sans aucune action
(`resume/ApercuDocuments.tsx`, `GET /carte/resume`).

**Comportements non évidents**, par sujet :

- **Création d'étude et incohérences (cahier §5.1.1)** — l'état vide (HUB-06,
  `milieu/SansEtude.tsx`) porte « Créer l'étude » pour un gestionnaire : la carte n'envoie que l'identifiant de la
  transaction, le serveur lit nom et type de contrat dans HubSpot. Une incohérence (identifiant en
  double, transaction renommée, type contradictoire) s'affiche en bandeau
  (`BandeauIncoherences.tsx`) : la carte reste lisible, ses écritures disparaissent, le bandeau
  s'efface au rechargement qui suit la correction dans HubSpot. Le serveur propose des
  corrections (`corrections` du contexte, une par sens possible : l'étude suit HubSpot, ou
  HubSpot reçoit ce que porte l'étude — montants, type de contrat, dates ; chacune son bouton
  libellé par le serveur, son `detail` — ce qui sera écrit dans HubSpot — en texte au-dessus,
  placés dans l'alerte de la première incohérence d'`incoherences_levees`, sous le bandeau à
  défaut, `eticdocs.write`) ; le clic renvoie l'`action` du bouton à `/corriger`. Rien n'est
  jamais corrigé sans action de l'utilisateur. Une réparation du contenu qui reprend les
  totaux de HubSpot (« Reprendre HubSpot dans les phases ») ouvre l'éditeur des phases avec sa
  `cible` affichée au-dessus. Une incohérence `resynchronisable` (portée par le JSON) porte
  « Rafraîchir la synchro » dans son alerte : corrigée dans HubSpot, elle ne se lève qu'en
  synchronisant. Les contacts qu'un contenu incohérent cite sans qu'ils soient associés à la
  transaction (`contacts_a_associer`) sont nommés dans l'alerte, lus dans la même lecture
  HubSpot que les intervenants (MET-18), jamais stockés. Une incohérence qui se corrige dans
  un autre onglet porte `destination` (servie aussi à l'admin) : le libellé du bouton, rédigé
  par le serveur (« Rattacher le document »), et l'onglet qu'il ouvre ; l'admin ouvre son
  onglet de même nom. Sous le bandeau, « Montants non vérifiés » dit ce que HubSpot ne
  renseigne pas aux contrôles des montants (`verification_montants`, cahier §15.37) : un
  avertissement, pas une incohérence — rien ne disparaît.
- **Intervenants (HUB-03)** — servis déjà assemblés par le serveur avec leurs JEH et leurs
  documents (RM, RMAV) ; nommés par le serveur à chaque contexte, jamais stockés (MET-18), et
  l'identifiant de contact remplace un nom que HubSpot ne sert pas. Sans phasage analysé, aucun
  JEH n'est affiché — ce n'est pas un manque. Un JSON d'étude non conforme ne fait pas échouer la
  carte : le serveur n'en sert que les intervenants lisibles.
- **Génération (HUB-08, HUB-09, MET-20)** — **simulation systématique avant toute génération** ;
  ce que la fenêtre demande est **décidé par le serveur** (`demandes`, cahier §5.7), rendu par
  `Demandes.tsx`, un sous-composant par `sorte`. Une désignation répondue resimule ; un acompte,
  un type de client ou une correction s'enregistre par sa route et remplace l'aperçu par celui que
  rend le serveur. Tant qu'une correction est ouverte ou qu'un acompte modifié n'est pas
  enregistré, « Générer le document » est désactivé avec « Enregistrez d’abord vos
  modifications. » (`hooks/useSaisies.ts`) : la génération partirait sans eux, et la fenêtre
  refermée au succès emporterait la saisie. Le pourcentage visé de l'acompte se règle de 1 % à
  99 % inclus, au centième ; sans montants, la fenêtre affiche la phrase du serveur
  (`sans_montants`). Une correction est toujours enregistrée ; si elle crée une incohérence de phasage,
  l'aperçu devient non générable jusqu'à concordance. L'identifiant d'un livrable n'est jamais
  affiché (« L2 · Site », `livrables.ts`). Un livrable que le JSON ne porte plus arrive en fin de
  liste, « Livrable retiré du phasage », sans action : il se rattache depuis l'admin.
- **Régénération (GEN-06)** — quand une génération doublerait un document envoyé ou signé,
  l'avenant suggéré (« Générer plutôt un … ») est proposé **avant** la case « Régénérer quand
  même », comme dans l'admin ; il bascule la même fenêtre sur un avenant de ce document.
- **Avenants** — chacun s'affiche **sous son document d'origine**, dans l'ordre de son rang, sous
  le code affiché que sert le serveur (`CE AV1`, `CE RU` en dernier) : la carte ne compte ni ne
  compose rien (`avenants.ts`). Le menu « … » propose un « Faire un … » par entrée de
  `types_avenant_possibles` — la carte n'ajoute aucune règle — qui ouvre la génération ordinaire,
  type choisi et simulé d'office. Un avenant dont l'origine n'est pas dans la même liste reste à
  sa place.
- **Taux (HUB-12, GEN-08)** — seul endroit où le taux se règle : aucune génération ne le demande.
  Seuls les taux modifiés sont envoyés. Absent sans intervenant et pour un `read`.
- **Export PDF (HUB-10)** — proposé sur les seuls documents **générés** (`origine`) ; « Réexporter
  en PDF » remplace l'ancien PDF après correction du brouillon dans Google Docs.
- **Signature électronique (SIG-04, SIG-08, SIG-09)** — le menu « … » d'un document ne propose que
  les actions que sert le serveur (`signature.actions`, dans son ordre). « Envoyer en signature »
  ouvre une confirmation qui lit l'aperçu (signataires dans l'ordre, nom et e-mail, ou ce qui
  manque) et ne propose « Envoyer » que si l'aperçu est `envoyable` ; annulation et relance se
  confirment aussi (la relance notifie des personnes extérieures). La fenêtre
  (`milieu/documents/FenetreSignature.tsx`) tient son état d'action et son refus ; un `409` fait
  relire le contexte. Un seul appel, `api/client.ts::agirSignature(action, …)`. Sous le statut :
  où en est chaque signataire, le motif d'un retour en brouillon, le lien du PDF signé. Le
  changement de statut manuel d'un document reste hors de la carte (DATA-03).
- **Phasage (HUB-07)** — le PDF n'est pas dans la liste des documents d'étude (cahier §15.11) ;
  l'aperçu se corrige avant confirmation avec l'éditeur partagé avec la génération
  (`components/corrections/EditeurCorrections.tsx`), et « Appliquer le phasage » reste désactivé
  tant que l'éditeur est ouvert. Un `read` voit tout l'état, sans action.
- **Masquage (AUTH-06)** — cosmétique, calculé par `drapeaux.ts` ; le serveur reste seul juge.
- **Liaison orpheline** — écran dédié qui affiche `CONTACT_SUPPORT` (`config.ts`).

**Point d'insertion encore ouvert (cahier §7.4)** : l'onglet Trésorerie porte un
`TODO(Lot 3 — §7.4)` (demande liée à la trésorerie), repérable par `grep`.

**Grandes surfaces (CHA-02)** : la colonne du milieu donne la largeur qui manquait à la barre
latérale ; le phasage, les taux et les frais s'y font **en place**. Restent trois surfaces :

| Surface | Où | Pourquoi celle-là |
|---|---|---|
| `Modal` `lg` | génération (`milieu/generation/FenetreUnique.tsx`) | Une action menée jusqu'au bout, qui se termine ou s'annule. Un seul `useGeneration` pour toute la carte. Le SDK n'ouvre une fenêtre que par l'`overlay` d'un déclencheur : chacun porte la sienne (`etic-docs-generation-<cible>`), mais seule la copie ouverte a un corps (`fermee`) ; la cible est fixée à l'ouverture (`onOuverture`), puis la simulation part avec les options à jour |
| `Modal` | confirmation d'une action de signature (`milieu/documents/FenetreSignature.tsx`) | Une action qui engage des tiers (envoi, relance) ou l'interrompt : confirmée explicitement, son refus reste affiché dans la fenêtre |
| `openIframeModal` 720 × 640 | dépôt du phasage (`CarteEtude.tsx`), AUTH-09 | Le PDF dépasse le plafond de 1 Mo de `hubspot.fetch()` : il se dépose sur la page `/phasage/depot` de l'admin, affichée dans la fenêtre — la seule surface qui passe par une iframe, le reste de l'admin et le SSO servent `frame-ancestors 'none'`. La fermeture de la fenêtre fait relire l'état. HubSpot accole sa query string (`?userId=…&portalId=…`) au fragment du lien, `#jeton=…?userId=…`, sous une forme qui a varié : la page n'en retient que le jeton **en tête** du fragment, reconnu à sa forme (`DepotPhasagePage.tsx`) ; un refus `jeton_depot_illisible` est journalisé côté serveur par la forme reçue, jamais la valeur. Le contexte facultatif saisi sur cette page (4000 caractères au plus) part avec le fichier : la carte n'en sait rien, elle le relit parmi les contextes de l'analyse |

**Fermer une fenêtre depuis un de ses boutons** (« Annuler », « Enregistrer ») : `closeOverlay`,
lu dans la fenêtre par le hook du SDK `useExtensionActions<EmplacementCarte>()`, comme dans les
exemples officiels (`design-patterns/FormModal.tsx`, `legacy-card-converter`). Le second
argument des `onClick` (`reactions.closeModal`), encore typé par le SDK, n'a plus d'effet sur la
plateforme 2026.03 : les boutons restaient sans réponse.

**Fenêtre dont le succès démonte le déclencheur** (signature, suppression) : `closeOverlay`
demande la fermeture à l'hôte, il ne ferme rien sur-le-champ, et une `Modal` démontée encore
ouverte laisse le voile de l'hôte sur toute la fiche. Le contexte rendu par l'écriture n'est
donc appliqué qu'au `onClose` de la fenêtre (`hooks/useFermetureFenetre.ts`).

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

- la carte **ne bloque jamais** sur cet appel (NFR-10). L'ouverture de la carte ne lit que
  `/contexte` (et sa lecture en base seule) ; l'état du phasage n'est lu qu'au **premier affichage de
  l'onglet Analyse**, avec son propre indicateur, puis reste suivi même si l'on change d'onglet.
  L'onglet existe pour toute étude ; le contexte dit `phasage_attendu` (CE, BC), faux pour une
  convention cadre, dont l'onglet suit le parcours réduit de son analyse ;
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
`ErrorState`, `Alert`. Le SDK n'a qu'un niveau de titre et deux tailles de texte : la hiérarchie
d'une section est fixée une fois, dans `components/Section.tsx`. Le SDK n'offre pas de curseur :
chaque taux de rétribution se saisit dans un `NumberInput` borné de 0 à 100, en % entiers (sans
les flèches d'un `StepperInput`, qui masquaient la valeur dans sa colonne). Les seuils
d'avertissement et leur message sont **servis par le backend** (`seuil_usuel_min_pourcent`,
`seuil_usuel_max_pourcent`, `message_inhabituel`) : aucun n'est écrit dans la carte, et un taux
hors seuils avertit **sans bloquer**.

---

## Scopes de l'app privée (INT-02, NFR-03 — moindre privilège)

Déclarés dans `src/app/app-hsmeta.json` (`requiredScopes`) : des scopes de lecture, plus
l'écriture des montants et des lignes de la transaction. La liste, la raison de chacun et les
scopes délibérément écartés : `INTEGRATIONS.md` §1.2, qui fait foi — un scope ajouté ou retiré
ici s'y justifie dans le même commit, et `backend/tests/test_contrat_carte.py` refuse un écart
entre les deux.

Ces scopes ne se cochent pas dans HubSpot : chaque `hs project upload` (`/deployer-carte`) les
réaligne sur `app-hsmeta.json`.

- **Après un déploiement qui ajoute un scope**, faire approuver l'installation par un
  super-administrateur dans le portail (*Applications connectées*) : jusque-là, le scope n'est
  pas accordé et l'appel qui l'emploie répond `403` (`INTEGRATIONS.md` §7, points 16 et 25).
- **Au premier appel réel du backend**, si l'API renvoie `MISSING_SCOPES` (les associations et
  leurs libellés passent par les scopes de lecture des objets, sans scope dédié), ajouter le scope
  indiqué par l'erreur **et mettre à jour `INTEGRATIONS.md` dans le même commit**.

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

À réaliser par un administrateur du portail — **aucune ne peut être faite depuis le dépôt**. Une
case ⬜ signifie que l'action reste à faire : **l'affichage de la carte ne prouve pas que ces
points soient réglés**.

| # | Action | État | Pourquoi |
|---|---|---|---|
| 1 | Authentifier le CLI sur le portail ETIC (`hs account auth`). | ✅ | Upload du projet. |
| 2 | Relever le **secret client de l'app privée** dans la fiche de l'application et le placer dans `HUBSPOT_APP_SECRET` côté backend. | ✅ | **AUTH-03 / NFR-01** — c'est ce secret qui valide la signature v3 des requêtes de la carte. Sans lui, le backend rejette tout. |
| 3 | Relever le **jeton d'accès de l'app privée** → `HUBSPOT_PRIVATE_APP_TOKEN`. | ✅ | INT-01 — lecture du CRM par le backend, et écriture des montants de la transaction (§15.39). À ne pas confondre avec le secret client de la ligne 2 : intervertis, la signature est rejetée. |
| 4 | Confirmer l'URL publique réelle de l'API et l'aligner sur `config.ts` **et** `permittedUrls.fetch`. | ⬜ | Sinon `hubspot.fetch()` renvoie 403. |
| 5 | Vérifier les **libellés d'association** du portail (§5.2) : `signataire` (= Client), `intervenant`, `signataire_decideur` (= Signataire), `payeur`. | ⬜ | ⚠ Noms internes trompeurs ; une confusion enverrait les documents contractuels au mauvais contact. |
| 6 | Vérifier la **convention de nommage** des transactions existantes (4 chiffres en tête). | ⬜ | Risque 14.7, MET-14 — une transaction non conforme est refusée. |
| 7 | Poser les deux cartes dans les vues de transaction (étape 7 ci-dessus). | ⬜ | Une carte n'apparaît pas d'elle-même. La carte d'étude se pose dans **chaque vue**, colonne du milieu. |
| 8 | Vérifier le format du lien de fiche contact généré (`/contacts/{portalId}/record/0-1/{id}`). | ⬜ | HUB-03 — c'est le format actuel documenté par HubSpot ; reste à le constater sur le portail ETIC. |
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

## Contrat avec le backend

Tous les appels passent par `hubspot.fetch()` vers `/api/v1/carte/*` (`ARCHITECTURE.md` §7) :

| Appel | Route | Ce que la carte en lit |
|---|---|---|
| Ouverture de la carte | `GET /api/v1/carte/contexte?hubspot_deal_id=` | le **contexte** : `etude.numero`, `fraicheur` (date de la dernière synchronisation, `null` si jamais synchronisée, HUB-04), `intervenants` (HUB-03 : identifiant de contact, `nom` lu dans HubSpot à chaque contexte servi — `null` si HubSpot est muet —, `validite` et `validite_libelle` lus avec lui — `valide`, `alumni` ou `invalide`, affichés en étiquette dans la colonne « Validité » ; `null` si HubSpot est muet, rien ne s'affiche —, `nb_jeh` — `null` sans phasage — et `documents`), `permissions` (AUTH-06), `incoherences` (titre et message rédigés, §5.1.1), `verification_montants` (`null`, ou `message` rédigé : ce que HubSpot ne renseigne pas aux contrôles des montants, §15.37 — affiché sous le bandeau, il ne retire aucune écriture), `correction.libelle` et `correction.detail` (comptes `write`), `lien_admin` (comptes `manage`, HUB-05), `phasage_attendu` (faux pour une convention cadre : parcours réduit de l'onglet Analyse, synthèse seule dans l'onglet Contenu), `contexte_manquant` (vrai tant qu'aucune analyse n'a été appliquée : avertissement « Contexte manquant » au-dessus des onglets, sauf sous l'onglet Analyse et pendant une analyse ouverte, avec « Importer le contexte » qui ouvre cet onglet quand le phasage est ouvert à l'écriture — droit `write`, contexte vérifié, aucune incohérence qui ferme le phasage), `documents` (ci-dessous), `verifie` — **un seul aller-retour** porte tout ce que la carte affiche : chaque `hubspot.fetch()` est relayé par HubSpot et coûte une fraction de seconde à lui seul |
| Premier affichage de la carte | `GET /api/v1/carte/contexte?hubspot_deal_id=&verifier=false`, en parallèle du précédent | le même contexte **lu en base seule** (`verifie: false`) : incohérences déjà connues, `correction` et `nom` des intervenants à `null`. Affiché s'il arrive avant le contexte vérifié, jamais après ; toute écriture (synchro, création, génération, analyse, réglages) y est masquée, l'en-tête dit « Vérification avec HubSpot en cours… » (`drapeaux.ts`). Son échec est tu : le contexte vérifié décide de l'état de la carte |
| Toute réponse | champ `chronometrage` du corps JSON | relevé du serveur (`etapes`, `total_ms`, `requete`, `seuil_lent_ms`), retiré par `api/client.ts` avant usage et joint à la durée vue par la carte (§ « Diagnostic — la carte est lente ») |
| Documents référencés | champ `documents` du contexte, toujours présent | `commerciaux` + `contractuels` + `autres` (HUB-01), `tresorerie` (HUB-02) — **classement fait par le serveur** ; par document, `document_parent_id` range les avenants sous leur origine et `rang_avenant` les ordonne et les numérote, `types_avenant_possibles` (`id`, `code`, `libelle`) décide seul du menu « Faire un … » (`types_avenant_acceptes`, propre à l’import, n’est pas lu), `signature` (ci-dessous) ; les documents intervenants n'y sont pas, ils arrivent sous leur intervenant (`intervenants[].documents`, HUB-03) mais comptent dans `total` ; `statut_libelle` affiché, `statut` pour la couleur ; `tronque` et `total` quand la liste est bornée |
| Ouverture de l'aperçu des documents (barre latérale, §7.1) | `GET /api/v1/carte/resume?hubspot_deal_id=` | `etude.numero` (`null` sans étude) et `documents` : ceux de l'étude, des intervenants et des livrables, **à plat, plus récents d'abord**, trésorerie exclue dans la requête (la borne ne compte qu'eux) ; par document (`DocumentResume`) : `designation` (le document tel que son nom de fichier le désigne, numéro compris : `CE`, `RM2`, `PVFR L2`, `CE AV1`, `RM2 RU` — texte du lien Drive, à la place du nom de fichier et du code, qui ne sont pas servis ; numéro de livrable : sa place actuelle dans le JSON d'étude), `statut` et son libellé, `lien_drive`, `lien_pdf`, `document_parent_id` et `rang_avenant` — ni `origine` ni types d'avenant. **Lu en base seule** : aucun appel à HubSpot, aucune incohérence, aucun droit servi — la carte n'offre aucune action. Le seul appel de cette carte, à son ouverture |
| Dossier Drive de l'étude (INT-03) | `GET /api/v1/carte/dossier-drive?hubspot_deal_id=` | `lien`, affiché « Ouvrir le dossier Drive » dans les actions de l'onglet Documents ; `null` tant qu'aucun document n'est déposé (le dossier n'existe pas encore) — rien ne s'affiche ; sans document, l'appel n'est pas fait, et la lecture est refaite quand le nombre de documents du contexte change. Lu après le contexte, sans le retarder ; un échec laisse le lien absent, sans alerte (`hooks/useDossierDrive.ts`) |
| Resynchronisation (HUB-04) | `POST /api/v1/carte/resynchroniser` | le contexte complet, appliqué tel quel |
| Création d'étude (§5.1.1) | `POST /api/v1/carte/etudes` | le contexte complet, appliqué tel quel ; un refus fait relire le contexte (il peut avoir consigné une incohérence) |
| Correction d'incohérence (§5.1.1) | `POST /api/v1/carte/corriger` | le contexte complet, appliqué tel quel. Corps : `hubspot_deal_id`, `action` (celle du bouton cliqué) — le serveur recalcule les corrections et applique celle-là ; `409` si elle n'est plus proposée |
| Contenu en vigueur (onglet Contenu) | `GET /api/v1/carte/contenu?hubspot_deal_id=` | `contenu` (`null` : l'étude n'a pas encore de JSON) : `synthese`, `phases`, `livrables`, `elements_client`, `totaux` du JSON d'étude, même forme que l'`apercu` ci-dessous sans `montants_hubspot` ; `corrections` (`null` sans phase) : `phases`, `livrables` (avec leur `id`), `elements_client` et `intervenants`, formes des demandes de la fenêtre de génération, que « Corriger » pré-remplit. **Lu en base seule**, à chaque affichage de l'onglet ; `404` sans étude, que la carte n'atteint pas : l'onglet n'existe qu'avec une étude qui attend un phasage |
| Correction du contenu (onglet Contenu, GEN-17) | `POST /api/v1/carte/contenu/correction` | Corps : `phases`, `livrables`, `elements_client` (formes de `/generation/correction`) et/ou `synthese` (`description`, `objectifs`, `limites`, remplacée en entier) ; les trois listes ensemble, chaque phase avec son `origine` (nulle : ajoutée) et son `prix_jeh` s'il a changé (nul : prix par défaut ; omis : le prix en place), ajoutent, retirent et renumérotent les phases ; `corrections` sert `prix_jeh` par phase et `prix_jeh_defaut`, `confirmation: true`. Rend `contenu` et `corrections` relus, et `incoherences_creees`. Mêmes règles et refus que la correction de la fenêtre de génération, sans type de document ; `422 liste_non_corrigee` aussi pour une étude sans phase. La carte relit ensuite le contexte (bandeau, livrables) ; sur `409 correction_incoherente`, elle relit le contenu, éditeur ouvert. **Écriture** : un `read` reçoit 403 |
| État du phasage (HUB-07) | `GET /api/v1/carte/phasage?hubspot_deal_id=` | `analyse` (`null` = l'étude n'a jamais reçu de phasage, **pas** une erreur), `depot_possible` — pas `phasage_attendu`, que la carte tient du contexte —, `documents_analysables` (PC, CE, BC de l'étude dont l'analyse se lance, ou la CC d'une étude CC, PHA-08) ; dans l'analyse : `etat` et `etat_libelle` rédigé, `source` et `source_libelle`, `document_id` (`null` : fichier déposé), `fichier` et `lien_drive` (le phasage n'est pas un document d'étude et n'apparaît pas dans `documents`), `manques` (`bloquant`, `element_libelle`, `cible {type, rang}` : la ligne « À compléter » et l'élément qu'elle ouvre, PHA-10), `resultat` (état `incomplete` seul : ce que l'éditeur « À compléter » pré-remplit), `ecarts` (avec `valeurs.etic_docs` / `valeurs.hubspot`), `erreur` (message rédigé), `contextes` — ni modèle ni nombre d'appels à l'IA, réservés à l'admin et aux logs (PHA-07) —, `repartition` (intervenants et phases à répartir, quand la transaction en a plusieurs — PHA-05, sinon `null`), `apercu` **seulement** dans l'état `prete`, restreint aux blocs que la confirmation écrit (`synthese`, `phases` avec leurs semaines, `livrables`, `elements_client`, `totaux`) `changements` (`differences` par bloc, `proprietes_hubspot` actuelle → nouvelle, `avertissement_montant`, PHA-09) ; le prix du JEH d'une phase et le prix total peuvent être `null` (pas connus) ; les intervenants y sont des identifiants, nommés par le contexte. **Appel distinct du contexte**, au premier affichage de l'onglet Analyse seulement : l'aperçu projette le JSON d'étude complet côté serveur, travail que toutes les transactions paieraient s'il était embarqué dans l'ouverture de la carte |
| Lien de dépôt (AUTH-09) | `POST /api/v1/carte/phasage/lien-depot` | `url` — lien **à usage unique**, ouvert dans une fenêtre HubSpot (`openIframeModal`) : le PDF d'un phasage dépasse couramment le plafond de 1 Mo de `hubspot.fetch()` (§4.5) |
| Analyse d'un document de l'étude (PHA-08) | `POST /api/v1/carte/phasage/document` | l'**analyse après l'action**. Corps : `hubspot_deal_id`, `document_id` (l'un des `documents_analysables` de l'état du phasage), `reprise` (vrai après confirmation quand une analyse ouverte serait abandonnée). Refus rendus avec leur message rédigé, affiché tel quel : `404`, `409` (`document_non_analysable`, `format_non_analysable`, `document_absent_du_drive`, `analyse_deja_ouverte` sans `reprise`), `400` (`export_trop_volumineux`, `fichier_trop_volumineux`) |
| Correction de l'aperçu (PHA-06, PHA-10) | `POST /api/v1/carte/phasage/corriger` | l'**analyse après l'action** (aperçu recalculé). Corps : `phases` (`origine` — numéro de la phase en place corrigée, `null` pour une phase ajoutée : la liste remplace alors celle du résultat, renumérotée dans son ordre —, `titre`, `description`, `offerte`, `optionnelle`, `nb_jeh`, `semaine_debut`, `semaine_fin`, `intervenants` ; une phase offerte, ou à 0 JEH, est écrite offerte à 0 JEH sans intervenant, une optionnelle à 0 JEH est refusée en `422`, GEN-16) et/ou `livrables` (`id`, `nom`, `format`, `fonctionnalites`, `utilisation`, `ressources`, `limites` — une par ligne, absentes ou nulles : effacées —, `phase`) et/ou `elements_client` (`nom`, `format`, `fonctionnalites`, `utilisation`, `ressources`, `phases` : numéros des phases où l'élément est nécessaire, GEN-16) et/ou `synthese` (`description`, `objectifs`, `limites`, remplacée en entier ; la fenêtre de génération ne la porte pas). Refus `409 analyse_non_prete`, `422` sur `phases` (phase qui ne tombe pas juste, origine inconnue — `nombre_de_phases` —, aucune phase, phase située ni en semaines ni en dates, `origine` écrite sur certaines phases seulement, phases ajoutées ou retirées sans `livrables` ni `elements_client`), `409 correction_incoherente` (la transaction contredit la correction : rien n'est enregistré, l'analyse reste prête). Sur une convention cadre, le corps est `convention_cadre` seul (`description`, `objectifs` de 0 à 15, `type_client`), `409 analyse_sans_phases` pour des phases, `422` sur `synthese` ; l'aperçu porte `type_client` |
| Issues de l'attente (PHA-05) | `POST /api/v1/carte/phasage/{reverifier,repartir,completer,abandonner}` | l'**analyse après l'action**, appliquée telle quelle ; `repartir` envoie `phases` (par phase, `[{hubspot_contact_id, nb_jeh}]` ; refus `422` sur `phases`, phase nommée, si une somme ne tombe pas juste) ; `completer` envoie `contexte` (4000 caractères au plus, refus `422` au-delà) — proposé aussi sous l'aperçu d'une analyse prête, « Préciser à Claude » |
| Confirmation (PHA-06) | `POST /api/v1/carte/phasage/appliquer` | l'analyse appliquée, et `avertissement` si la resynchronisation qui suit l'écriture dans HubSpot n'a pas abouti (cahier §15.39) ; un refus de HubSpot refuse l'application — `502` dont le message dit la cause, affiché comme les autres refus, rien d'appliqué, l'analyse reste prête — l'aperçu servi avant, `apercu.montants_hubspot`, les annonce (`message`, rédigé par le serveur et affiché tel quel : ce qui change dans HubSpot) ; la carte relit ensuite le contexte, les JEH par intervenant de HUB-03 venant de changer |
| Aperçu d'une génération (HUB-08, HUB-09) | `POST /api/v1/carte/generation/simulation` | `demandes` — ce que la fenêtre demande, **décidé par le serveur** (§5.7), liste ordonnée d'une union discriminée par `sorte` : `intervenant` (`hubspot_contact_id` retenu ou `null`, `modifiable` faux quand le document d'origine le fixe, `options` : identifiants de contact nommés par la carte), `livrable` (`livrable_id` ou `null`, `options` `{id, numero, nom}`), `type_client` (le template interroge `etude.type_client`, GEN-14 : `particulier` ou `entreprise`, pré-rempli, `enregistre`), `synthese_cc` (étude CC dont le template imprime sa description ou ses objectifs, GEN-20 : `description` ou `null`, `objectifs` en liste, `enregistre`, `consignes` à afficher telles quelles — non enregistrée, sa donnée manquante a l'origine `synthese_cc`), `acompte` (PC, CE, BC : `actif`, `pourcentage`, `enregistre`, `montants` ou `null`, avec le pourcentage réel et la composition en frais et JEH — un acompte non enregistré est une donnée manquante d'origine `acompte`), `recettes` (le template porte un échéancier, GEN-13 : `recettes` booléen pré-rempli du dernier choix de l'étude, `true` par défaut, `enregistre`), `phases` (PC, CE, BC dotées de phases : phases pré-remplies, `intervenants` entre qui répartir), `livrables` (PC, CE, BC, PVF), `elements_client` (PC, CE, BC), `confirmation` (`document_id` conservé, `avenant` suggéré `{id, code, libelle}` ou `null`) ; une désignation non répondue arrête l'aperçu (`generation_possible` faux, ni manques ni régénération). `generation_possible`, `generation_forcable` (seules des données manquantes refusent, et le compte est `manage` : la fenêtre propose « Générer quand même », GEN-21), `donnees_manquantes` (`libelle`, `origine_libelle`, `message` **déjà rédigés**, le chemin `source`, et `destination` — libellé du bouton et onglet où la corriger, ou `null` — ; un taux de rétribution non fixé y figure, origine `retribution`, et renvoie à HUB-12), `incoherences_ouvertes`, `regeneration` (`issue`, `message`, `document`), `cible`, `nom_fichier`, `type_libelle`, `famille_libelle` ; `sources_indisponibles` va au `logger`, ce sont des codes machine. Corps : `type_document_id`, `hubspot_contact_id` et `livrable_id` (réponses aux désignations), `document_parent_id` (document d'origine d'un avenant, `null` sinon ; refus `422`, `409 document_parent_non_signe` ou `404` affichés avec le message du serveur). **Écriture** : elle resynchronise (MET-10), donc un `read` reçoit 403 |
| Acompte d'une PC, CE ou BC (GEN-18) | `POST /api/v1/carte/generation/acompte` | l'**aperçu recalculé** de la même cible, qui remplace l'affiché sans seconde simulation. Corps : celui de l'aperçu, plus `actif` et `pourcentage` (de 1 à 99 inclus, au centième, actif ou non ; la carte règle par pas de 1). Écrit le bloc `acompte` du JSON, commun à la PC, la CE et le BC, journalisé, après resynchronisation (MET-10). Refus `422 pourcentage_hors_plage`, `422 pourcentage_au_centieme`, `422 acompte_non_attendu`, avant la resynchronisation, affichés avec le message du serveur |
| Type de client (GEN-14) | `POST /api/v1/carte/generation/type-client` | l'**aperçu recalculé** de la même cible. Corps : celui de l'aperçu, plus `type_client`, envoyé dès que la liste « Client » change. Écrit `type_client` du JSON, journalisé, après resynchronisation (MET-10) ; un contenu incohérent seul ne le refuse pas. Refus `422 type_client_non_attendu` (le template n'interroge pas le type de client), avant la resynchronisation |
| Lignes de recette de l'échéancier (GEN-13) | `POST /api/v1/carte/generation/recettes` | l'**aperçu recalculé** de la même cible. Corps : celui de l'aperçu, plus `recettes` (booléen), envoyé dès que l'interrupteur bascule. Écrit le choix sur l'étude, journalisé, après resynchronisation (MET-10) ; un contenu incohérent seul ne le refuse pas. Refus `422 recettes_non_attendues` (le template n'a pas d'échéancier), avant la resynchronisation |
| Synthèse d'une convention cadre (GEN-20) | `POST /api/v1/carte/generation/synthese-cc` | l'**aperçu recalculé** de la même cible. Corps : celui de l'aperçu, plus `description` (non vide) et `objectifs` (de 1 à 15, chacun non vide et sur une ligne), envoyés par « Enregistrer ». Écrit `synthese.description` et `synthese.objectifs` (un par ligne) du JSON, journalisé, après resynchronisation (MET-10). Refus `422` sur la saisie, `422 synthese_cc_non_attendue` (étude qui n'est pas une CC, ou template sans ces balises), avant la resynchronisation |
| Correction des phases, des livrables et des éléments client (GEN-17) | `POST /api/v1/carte/generation/correction` | `apercu` (l'**aperçu recalculé**) et `incoherences_creees` (`nature_libelle`, `comparaison`, `message`) — annoncées (MET-17) ; un contenu incohérent — un livrable ou un élément client sans phase compris (GEN-16) — n'empêche pas la correction, qui peut le lever, mais l'aperçu rendu est alors non générable. Corps : `type_document_id` et `document_parent_id` de la cible de l'aperçu (`apercu.cible` : le BC d'un BC rectificatif, `null` hors avenant), `phases`, `livrables` et/ou `elements_client` (formes de `/phasage/corriger` ; un livrable ajouté sans `id`), `confirmation: true`. Écrit le JSON, journalisé, après resynchronisation (MET-10). Refus `422` (`liste_non_corrigee`, refus du document d'origine comme à l'aperçu, `nombre_de_phases`, identifiant de livrable inconnu) ; `409 correction_incoherente` (`ecarts: ["repartition_a_saisir"]`, rien d'écrit) si, à plusieurs intervenants, la répartition en omet un de la transaction relue — la carte relance l'aperçu, refus affiché, et l'éditeur garde la saisie en ajoutant l'intervenant (des JEH donnés à un contact qui n'est plus intervenant sont, eux, enregistrés puis signalés) ; type, document d'origine et désignation fournie sont contrôlés avant toute écriture |
| Génération (HUB-08, HUB-09) | `POST /api/v1/carte/generation` | le contexte complet, appliqué tel quel — l'entrée apparaît dans sa section ou sous son intervenant ; ses `avertissements` (une diapositive à reprendre à la main, GEN-12), affichés en tête de carte jusqu'au contexte suivant, toujours vides ailleurs. Même corps que l'aperçu, `document_parent_id` compris, les désignations étant celles des demandes de l'aperçu affiché. `confirmation` n'est envoyé que sur accord explicite, quand l'aperçu porte la demande `confirmation`, après la suggestion d'avenant (GEN-06). `forcer: true` n'est envoyé que par « Générer quand même » (GEN-21, `manage` seul, `403` sinon) : le contexte rendu porte alors `balises_non_remplacees` (mêmes formes que `donnees_manquantes`), récapitulées en tête de carte — donnée, balise, où la compléter — jusqu'au contexte suivant. Acompte, type de client, recettes et correction n'ont pas de champ ici : ils s'enregistrent par leur route, avant la génération (cahier §5.7) |
| Rétribution des intervenants (HUB-12, GEN-08) | `POST /api/v1/carte/retribution/lecture` · `POST /api/v1/carte/retribution` | un taux par intervenant de l'étude, `nb_jeh`, `inhabituel`, pas, seuils et message servis. Seuls les taux **modifiés** sont envoyés — un intervenant omis garde le sien. **Écritures** : elles resynchronisent (MET-10), donc un `read` reçoit 403 |
| Export PDF (HUB-10) | `POST /api/v1/carte/documents/pdf` | le contexte complet : `lien_pdf` du document est renseigné. Refus `409 balises_non_remplacees` (`details.balises`) si le document porte encore une balise en clair (GEN-21), affiché avec le message du serveur |
| Rattachement d'un document orphelin (MET-20) | `POST /api/v1/carte/documents/livrable` | le contexte complet : les documents rangés sous leur nouveau livrable. Corps : `hubspot_deal_id`, `document_ids` (ceux du livrable orphelin, rattachés tout ou rien), `livrable_id`. `write` requis (l'admin demande `manage`) ; `409 livrable_deja_documente` si le livrable a déjà un document de ce type — la carte ne propose que les livrables qui n'en ont pas |
| Aperçu d'un envoi en signature (SIG-02, SIG-04) | `POST /api/v1/carte/documents/signature/apercu` | `document_id`, `envoyable`, `signataires` (`ordre`, `role`, `role_libelle`, `nom`, `email`, `refus`) — nom et e-mail lus à l'instant, affichés dans la confirmation seulement (MET-18). Corps `{hubspot_deal_id, document_id}` ; `write` requis |
| Envoi, annulation, relance (SIG-04, SIG-08) | `POST /api/v1/carte/documents/signature` · `…/signature/annulation` · `…/signature/relance` | le contexte complet : `signature` du document (`statut`, `statut_libelle`, `signataires` avec `statut_libelle` et `horodatage`, `motif_fin`, `lien_pdf_signe`, `actions`). Refus `409` (`details.raison` : `signature_desactivee`, `document_non_signable`, `signature_en_cours`, `signataire_manquant`, `emplacement_signature_absent`, `pdf_illisible`, `balises_non_remplacees`, `credits_insuffisants`, `aucun_envoi_en_cours`, `signature_terminee`) affichés avec le message du serveur |
| Frais de l'étude (HUB-11) | `POST /api/v1/carte/frais/lecture` · `POST /api/v1/carte/frais` | `prix_sans_frais` (montant total sans frais) et `source_prix_sans_frais` (`phasage` ou `hubspot`), `montant_transaction` (`amount` de la transaction HubSpot, `null` s'il n'est pas renseigné), `regles_enregistrees` et, par frais, `montant` (celui que porte la transaction, `null` s'il est absent), `pourcentage_defaut` et `regle` (`{mode, valeur, provenance}`, la règle effective et d'où elle vient — `enregistree`, `hubspot` ou `defaut` —, cahier §15.39) ; la part du montant total se recalcule dans la carte. L'écriture envoie les **deux** frais, chacun `{mode, valeur}` (`mode` : `pourcentage` ou `montant`) : le serveur enregistre les règles, puis écrit dans la transaction HubSpot les frais, le montant total sans frais tiré du phasage et le montant total. `422` si les % atteignent 100 % ensemble ou portent sur un prix inconnu. **Écritures** : elles resynchronisent (MET-10), donc un `read` reçoit 403 |
| Acompte et type de client (GEN-18, GEN-14) | `POST /api/v1/carte/acompte-client/lecture` · `POST /api/v1/carte/acompte` · `POST /api/v1/carte/type-client` | `acompte` et `type_client`, les demandes de la fenêtre de génération (`enregistre` faux tant que rien n'est enregistré : l'acompte proposé actif au pourcentage des Paramètres, le type déduit de l'entreprise associée). Lecture en base, sans resynchronisation : la carte la lance à la fin de chaque lecture ou écriture des frais, qui resynchronisent le total sur lequel l'acompte se calcule ; les écritures (`actif` et `pourcentage`, ou `type_client`) resynchronisent (MET-10, un contenu incohérent seul ne les refuse pas) et rendent l'état relu. `write` requis, lecture comprise |
| Canal Slack des intervenants (HUB-14) | `GET /api/v1/carte/canal-slack?hubspot_deal_id=` · `POST /api/v1/carte/canal-slack` | Appelés seulement si le contexte porte `canal_slack_disponible` (sinon `409 slack_desactive`). La lecture rend `lien` (`null` sans canal), lu à l'affichage de l'onglet Intervenants, une fois par transaction ; un échec laisse le lien absent, sans alerte. L'action (écriture, `write`, MET-10) rend `nom`, `lien`, `cree`, `invites`, `deja_membres`, et par nom `introuvables` et `non_invites`, affichés dans un bilan sous le bouton ; un refus pour incohérence relit le contexte |
| Liage (AUTH-05) | refus `account_link_required` de n'importe quelle route | `details.url_liage` |

**Types générés : `api/openapi.gen.ts` et `api/types.ts`.** Les types de réponse sont générés
depuis l'OpenAPI du backend, comme ceux de l'admin, restreints aux routes `/api/v1/carte/*` et
aux schémas qu'elles atteignent (`ARCHITECTURE.md` §9). Après tout changement de schéma servi à
la carte :

```bash
cd hubspot-card/src/app/cards
npm run gen:api     # backend/scripts/export_openapi.py → api/openapi.gen.ts, à commiter
```

Le script exporte l'OpenAPI avec le Python du venv actif, sinon `python3` : sans venv activé,
`PYTHON=../../../../backend/.venv/bin/python npm run gen:api`. Il emprunte aussi
l'`openapi-typescript` de `frontend/` (`npm ci` dans `frontend/` s'il manque) ;
`scripts/verifier.sh contrat` le lance aussi, et la CI refuse un fichier périmé. `api/types.ts`
ne fait que nommer les schémas générés pour la carte (`ContexteCarte` = `CarteContexteOut`…) :
`tsc` refuse donc la lecture d'un champ que l'API ne sert pas, ou nullable sans précaution. Y
restent écrits à la main les codes que l'OpenAPI ne décrit pas (`CODE_*`, `details.raison`,
cibles, états d'analyse) et la lecture défensive de l'enveloppe d'erreur.

Le reste est gardé côté backend par `tests/test_contrat_carte.py`, qui **lit les sources de la
carte** : `api/client.ts` (routes, méthodes, paramètres de requête, corps, type de réponse attendu
= schéma servi par la route — et chaque route de carte servie doit être appelée), `api/types.ts`
(alias seulement, codes recopiés égaux à ceux du backend), `api/openapi.gen.ts` (routes et
schémas servis, ni plus ni moins), `components/erreurs.tsx` (chaque code du backend a un écran ou
un repli déclaré), `config.ts` et `app-hsmeta.json` (base des appels dans `permittedUrls.fetch`).
Il échoue aussi sur un champ servi à la carte et lu nulle part. Les schémas servis à la carte lui
sont propres (`backend/app/schemas/carte.py`) et ne portent que ce qu'elle lit ; les libellés
(statuts, provenance, natures d'incohérence) arrivent rédigés par le serveur
(`backend/app/core/libelles.py`), la carte n'en tient aucune table. Toute modification de ces
fichiers se vérifie par `.venv/bin/python -m pytest tests/test_contrat_carte.py` depuis
`backend/`, dans le même commit. Un champ nul dégrade l'affichage, il ne casse jamais le rendu
(NFR-06).

HubSpot relaie ces requêtes depuis ses serveurs, y appose la **signature v3** et
l'identité de l'utilisateur en paramètres de requête (`INTEGRATIONS.md` §1.3, §1.4). Le backend **vérifie la
signature avant tout traitement métier** (AUTH-03, NFR-01) et n'accorde jamais de confiance à ce
que la carte déclare d'elle-même.

Limites imposées par HubSpot à `hubspot.fetch()`, à connaître côté backend : 20 requêtes
simultanées par app et par compte (au-delà : 429), délai par défaut 15 s (maximum 120 s),
1 Mo par requête **et** par réponse, une nouvelle tentative automatique sur 5xx. C'est la limite
de 1 Mo qui fait déposer le PDF du phasage sur une page de `docs.etic-insa.com` ouverte
par un lien signé à usage unique, et non par `hubspot.fetch()` (AUTH-09, §4.5).

Le délai est réglé par appel dans `api/client.ts` : **15 s** par défaut, **90 s**
(`TIMEOUT_GENERATION_MS`) sur les routes qui resynchronisent puis copient ou exportent un
document — aperçu, acompte, type de client et correction d'une génération, génération, export
PDF, envoi en signature, analyse d'un document de l'étude — ou écrivent lignes et montants dans
HubSpot — application d'une analyse. L'admin fait de même (`DELAI_LONG`). NFR-10 accorde 60 s à une génération — resynchronisation, copie du
template Google, remplacement des balises, export PDF — et un `hubspot.fetch()` interrompu au
bout de 15 s n'annule rien côté serveur : le document existerait sans que l'utilisateur le sache.
90 s laissent la marge de NFR-10 sous le plafond de 120 s du SDK ; les délais des appels Google
du backend sont bornés en conséquence (`INTEGRATIONS.md` §3.3).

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
bloquante, étude absente, cinq onglets, onglet Contenu, incohérence ouverte, resynchronisation en échec), les
taux et les frais réglés en place, la fenêtre de génération unique (`useGeneration`, l'éditeur de
corrections) et l'échec d'un export dans son onglet, l'aperçu du phasage, `CarteResume.tsx`,
`AiguillageCarte` dans les deux emplacements, les drapeaux d'écriture (`drapeaux.ts`, une ligne
par combinaison d'`actions_fermees`), le fournisseur `ContexteEtude`, les messages de
`components/erreurs.tsx`, l'écran de liage, le modèle de l'éditeur de corrections
(`commun/corrections.test.ts`, lu en nombres comme sur la carte et en texte comme dans l'admin).
**Pas encore** : le suivi du phasage (`usePhasage`, sa cadence se teste avec
`vi.useFakeTimers`), et la tenue de la carte face à une réponse incomplète — un champ absent doit
dégrader l'affichage sans casser le rendu, ce qu'aucun type ne garantit à l'exécution.

Ce que ces tests ne voient pas : le rendu réel dans HubSpot (`permittedUrls`, signature,
fenêtres iframe, mise en page), vérifié par `hs project dev` (skill `/voir-carte`) ou sur le
portail. La jonction avec l'API, elle, est gardée par `backend/tests/test_contrat_carte.py`.

---

## Décisions du cahier et écritures de la carte

- **§15.4** — refus ou échec du liage : carte bloquée, message explicite, relance du liage, aucune
  donnée (§4.3). C'est le comportement de `EtatLiageRequis.tsx`.
- **§15.2** — « Gestion trésorerie » reste un affichage ; sa demande liée relève du Lot 3 (§7.4).
  « Gestion intervenants » porte les JEH, les documents de chaque intervenant (HUB-03) et leur
  génération (HUB-09).

Les actions des onglets (§7.3, §7.4) sont réservées à `eticdocs.write` et retirées tant qu'une
incohérence est signalée (§7.1). Exception de MET-10, décidée par le serveur et non par la carte :
chaque incohérence porte `actions_fermees`, les actions qu'elle refuse
(`synchronisation_action.actions_fermees`, une seule table `ACTIONS_TOLERANTES`). Une incohérence
qui en ferme au moins une ferme les écritures (`ecritureOuverte`, `drapeaux.ts`) ;
`ACTION_APERCU` ferme les fenêtres de génération (`generationOuverte`), `ACTION_PHASAGE` le
phasage (`phasageOuvert`). Un contenu incohérent seul ferme la rétribution, les frais et
l'export, et laisse ouverts le phasage, qu'on reprend pour le corriger, et les fenêtres de
génération : leur correction, leur acompte et leur type de client s'enregistrent, leur aperçu
sert l'incohérence dans `incoherences_ouvertes` (rédigée comme le bandeau,
`components/generation/IncoherencesOuvertes.tsx`) et « Générer » reste désactivé jusqu'à
concordance, comme dans l'admin. Un livrable à rattacher ne ferme rien. Un contenu incohérent
qui se répare dans le contenu, ou un montant incohérent d'une étude à phases, porte aussi
`reparation_contenu` (servi aussi à l'admin) : le libellé du bouton, rédigé par le serveur (« Corriger la répartition des JEH », « Rattacher aux
phases », « Corriger le contenu »), les éléments qu'il ouvre en `{type, rang}` — `rang` nul : la
liste entière —, et `phases`, les numéros des phases dont la répartition est à reprendre.
L'éditeur s'ouvre sur l'élément seul, sur la liste s'ils sont d'une même liste, sinon en
entier ; une phase servie dans `phases`, ou dont la répartition ne tombe pas juste, s'y ouvre
« à corriger ». Ouvert sur une liste, l'éditeur n'envoie qu'elle : des phases renvoyées
seraient écrites dans HubSpot (MET-19) et contrôlées sans être vues. Quand une autre
incohérence ferme le phasage, le bouton reste, grisé, avec la raison : la consigne qui le cite
ne renvoie pas à rien.

La fenêtre de génération renvoie telle quelle la `cible` que sert l'aperçu ; un refus de
génération ou de correction ne resimule que s'il dit que l'étude a bougé
(`client.refusARevoir` : `brouillon_modifie`, `brouillon_concurrent`, `avenant_concurrent`,
`numero_intervenant_concurrent`, `etude_incoherente`, `correction_incoherente` — une correction
dont la répartition omet un intervenant ajouté dans HubSpot : l'aperçu relancé recharge l'éditeur
avec lui —, confirmation requise), et les données manquantes d'un `409 donnees_manquantes` se
lisent dans le refus (`donneesManquantesDuRefus`).

**Rejeu et double clic.** Les actions non idempotentes (génération, phasage, rétribution,
signature) sont protégées contre le rejeu (NFR-09) : une requête signée rejouée est refusée en
401 — sauf la nouvelle tentative du proxy après une réponse 5xx, qui reçoit la même panne
(`ARCHITECTURE.md` §5.2) : la carte affiche la cause, pas un « déjà pris en compte ». Deux clics, eux, feraient deux requêtes signées distinctes, toutes deux acceptées. Le bouton
désactivé pendant l'action (`actionEnCours`) ne suffit pas pour la génération, qui crée un
document : `disabled` parvient à l'hôte HubSpot de façon asynchrone. `useGeneration.generer`
pose donc un verrou synchrone (`generationEnVol`), et un second clic arrivé avant la réponse
n'envoie rien.
