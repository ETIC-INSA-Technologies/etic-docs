# Cahier des charges — ETIC Docs
 
## 1. Rôle de ce document

> **Rôle de ce document.** Ce cahier fixe le **quoi** et le **pourquoi** : les besoins, les règles
> métier et les critères d'acceptation d'ETIC Docs. Il ne duplique pas ce que des documents vivants
> décrivent mieux et plus fidèlement :
>
> | Question | Source de vérité |
> |---|---|
> | Conventions d'implémentation, couches, carte permission → endpoint | `ARCHITECTURE.md` |
> | Schéma de la base (colonnes, types, index, ERD) | `DATABASE.md` |
> | Contrat exact de l'API (schémas de requête/réponse) | OpenAPI — `/docs` (généré par FastAPI) |
> | Intégrations externes (HubSpot, Google Drive, LiveConsent, ETIC Members) | `INTEGRATIONS.md` |
> | Variables d'environnement | `.env.example` (commenté) |
> | Installation, développement, déploiement | `README.md` |
>
> **Règle de maintenance** : quand une règle métier change, ce document est mis à jour ; quand seul
> un détail d'implémentation change, seuls les documents vivants bougent. La numérotation des
> sections est **stable** — le code la référence (`cahier §X.Y`).

### 1.1 Conventions du cahier

- Les choix arbitrés sont notés « **Décision** : … », suivis d'une justification courte.
- Les points ouverts sont notés « **À trancher** » là où ils apparaissent et consolidés en §15. Aucune information manquante n'est supposée.
- Les exigences portent un identifiant stable (`AUTH-01`, `HUB-03`, …), référençable par le code et les tests. Chaque exigence du Lot 1 est testable et assortie d'un **critère d'acceptation** (*CA*).
- Les éléments du Lot 2 sont marqués « **Hors périmètre Lot 1 — contrainte d'extensibilité** » : ils décrivent ce que le socle doit **permettre**, jamais leurs interfaces ni leurs workflows détaillés.
- Les termes métier sont définis au glossaire (§16).
 
## 2. Contexte et objectifs

### 2.1 Contexte

ETIC est une **Junior-Entreprise** (association) de l'INSA. Son activité — la réalisation d'études par des étudiants pour des clients — produit, pour chaque étude, un ensemble de documents : documents contractuels (**convention d'étude CE**, **convention cadre CC**, **bons de commande BC**) et documents de trésorerie (**factures d'acompte FA**, **intermédiaires FI**, **de solde FS**).

L'écosystème dans lequel s'insère ETIC Docs :

- **HubSpot** est le CRM de l'association : chaque étude correspond à une **transaction** HubSpot, à laquelle sont associés des contacts (rôles définis en §5.2) et une entreprise. L'abonnement est **HubSpot Pro**.
- **Pennylane** opère la comptabilité et la **génération des factures**, avec sa propre extension HubSpot.
- **ETIC Members** (backend FastAPI, admin React, PostgreSQL) est l'application de gestion des membres : elle fournit le **SSO** et une **API annuaire**, dont les contrats sont documentés dans `docs/etic-members/AUTHENTICATION.md` et `docs/etic-members/DIRECTORY_API.md`. ETIC Members est l'unique source de vérité des identités et des droits. L'architecture de l'application ETIC Members est décrite dans `docs/etic-members/ARCHITECTURE_REFERENCE.md`.

ETIC Docs réutilise la stack et le VPS d'ETIC Members (§10) afin que les conventions soient identiques sur les deux projets.

### 2.2 Objectifs d'ETIC Docs

ETIC Docs centralise la gestion, la génération et la signature de tous les documents d'études :

1. **Référencer et stocker** tous les documents d'une étude (générés ou importés), avec un point d'accès unique : interface d'administration web et carte HubSpot.
2. **Structurer le suivi des études** dans un **JSON d'étude** validé et versionné, synchronisé avec HubSpot, servant de source de vérité de suivi (§5.4).
3. **Outiller le poste de travail HubSpot** : une carte sur la fiche Transaction donne accès aux documents et aux actions (§7).
4. **Préparer le Lot 2** — génération pré-remplie de documents, envoi en signature, formulaires avancés, recherche vectorielle : le socle met en place les systèmes et l'accès aux bonnes informations qui les rendront possibles (§3).

### 2.3 Usage du document

ETIC Docs est développé principalement par des **agents IA**. Ce cahier est la **source de vérité** du projet : il est rédigé pour être lu et référencé par des agents autant que par des humains — précis, non ambigu, numérotation stable, aucune information implicite. Les identifiants d'exigences et la numérotation `§X.Y` sont référencés depuis le code et les tests.
 
## 3. Périmètre

### 3.1 Lot 1 — Socle (périmètre du développement initial)

Le Lot 1 livre les fondations suivantes :

1. **Squelette applicatif** : backend FastAPI et admin React, déployés sur le VPS (§10).
2. **Authentification et droits** : SSO ETIC Members, droits `eticdocs.read` / `eticdocs.write` / `eticdocs.manage`, identité HubSpot signée, liage de compte (§4).
3. **Connecteurs externes** : HubSpot (app privée), Google Drive (compte de service), ETIC Members (SSO + annuaire) (§6).
4. **Modèle de données** : études, documents et statuts, référentiel des types de documents et balises, JSON d'étude en JSONB versionné, liaisons de comptes, journal d'audit (§5, §9).
5. **Carte HubSpot** en lecture + actions de base (§7).
6. **Interface d'administration** : explorateur de documents, import manuel, configuration des types, paramètres, JSON d'étude (§8).
7. **Stockage et référencement des documents** : Drive partagé « ETIC Docs » + métadonnées PostgreSQL (§6.3, §9).
8. **Exigences transverses** : sécurité, audit, RGPD, sauvegardes, résilience, observabilité (§11).

Le socle ne livre ni génération ni signature de documents : il met en place **les systèmes et l'accès aux bonnes informations** qui rendront le Lot 2 possible.

### 3.2 Lot 2 — Fonctionnalités métier — Hors périmètre Lot 1

Le Lot 2, à cadrer ultérieurement, couvrira :

- la **génération pré-remplie des documents** (CE, CC, BC…) : copie de template Google Docs/Slides, remplacement de balises, export PDF (§5.5) ;
- l'**envoi en signature** via LiveConsent (§6.4) ;
- les **formulaires avancés de la carte HubSpot**, dont les demandes liées à la trésorerie s'appuyant sur les devis HubSpot existants (§7.3) ;
- la **recherche vectorielle** sur les études (§5.4.6) ;
- l'**automatisation du statut des documents** : les transitions `brouillon` → `envoyé` → `signé` suivent la génération et la signature, sans changement manuel dans le flux courant (DATA-03, INT-06).

Le présent cahier ne spécifie **ni les interfaces ni les workflows** du Lot 2. Il n'en retient que les **contraintes structurantes** imposées au socle, marquées « **Hors périmètre Lot 1 — contrainte d'extensibilité** » (§5.4.6, §5.5, §6.4, §7.3, §8.3).

### 3.3 Hors périmètre (tous lots)

- **Génération de factures et comptabilité.** **Décision** : la comptabilité et la génération des factures sont gérées par **Pennylane**, qui dispose de sa propre extension HubSpot. **ETIC Docs ne génère aucune facture.** *Justification : éviter toute duplication d'un outil comptable déjà en place et certifié.* La « gestion trésorerie » d'ETIC Docs se limite au référencement et à la visualisation des documents de trésorerie associés à l'étude (§6.5, §7.2). Le rôle « payeur » et la typologie FA/FI/FS sont néanmoins modélisés dès le Lot 1 pour les usages futurs (envoi de documents au bon contact).
- **Gestion des identités, des membres et des droits** : portée par ETIC Members, unique source de vérité (§4).
- **Vectorisation et recherche sémantique** : hors périmètre Lot 1 ; seule l'**exportabilité** des JSON d'étude est exigée (MET-12).
- **Gestion des devis** : native dans HubSpot ; ETIC Docs ne les gère pas (le Lot 2 pourra s'y appuyer, §7.3).
 
## 4. Acteurs, authentification et droits

### 4.1 Acteurs

| Acteur | Description | Canal d'accès |
|---|---|---|
| Membre ETIC | Membre de l'association disposant d'un compte ETIC Members ; consulte et agit selon ses droits | Carte HubSpot ; admin web limitée à sa page de profil (AUTH-08) |
| Administrateur ETIC Docs | Membre titulaire du droit `eticdocs.manage` (DSI) : administre ETIC Docs | Carte HubSpot, admin web |
| Utilisateur ETIC Docs | Membre titulaire du droit `eticdocs.write` (chargés et responsables commerciaux) : agit sur les études depuis la carte | Carte HubSpot ; admin web limitée à sa page de profil (AUTH-08) |
| Lecteur | Membre titulaire du droit `eticdocs.read` | Carte HubSpot ; admin web limitée à sa page de profil (AUTH-08) |
| Systèmes externes | HubSpot, ETIC Members, Google Drive (Lot 2 : LiveConsent) | API |

### 4.2 Authentification de l'admin web

**Décision** : l'admin web (`docs.etic-insa.com`) s'authentifie exclusivement via le **SSO ETIC Members**, conformément à `docs/etic-members/AUTHENTICATION.md`. **ETIC Members reste l'unique source de vérité des identités et des droits.** *Justification : une seule gestion de comptes pour toute l'association ; conventions identiques entre les projets.*

Le cahier ne décrit pas le protocole SSO : le contrat de référence est `docs/etic-members/AUTHENTICATION.md` ; les modalités d'appel sont tenues à jour dans `INTEGRATIONS.md`.

- **AUTH-01** — Aucun contenu ni endpoint métier n'est accessible sans session SSO valide. *CA : un utilisateur non authentifié est redirigé vers le SSO ; tout appel API sans session valide reçoit 401.*
- **AUTH-02** — Trois droits applicatifs **cumulatifs**, déclarés et attribués dans ETIC Members : **`eticdocs.read`** (lecture seule, depuis la carte HubSpot), **`eticdocs.write`** (`read` + actions d'écriture de la carte HubSpot) et **`eticdocs.manage`** (`write` + administration : accès à l'admin web et à toutes ses actions). Un titulaire de `manage` détient donc `write` et `read`, un titulaire de `write` détient `read`, sans attribution séparée. *CA : un utilisateur `read` reçoit 403 sur toute action d'écriture ; un utilisateur `write` exécute les actions d'écriture de la carte et reçoit 403 sur toute route de l'admin ; un utilisateur `manage` peut exécuter toutes les actions ; un utilisateur sans droit ETIC Docs n'accède à aucune donnée.*

**Décision** : l'admin web est **réservée au droit `eticdocs.manage`**. Un membre authentifié qui ne le détient pas n'y dispose que d'une page de profil ; il consulte les études — et, avec `eticdocs.write`, agit sur elles — depuis la carte HubSpot (AUTH-06). *Justification : l'admin est l'outil de configuration et de pilotage, la carte celui du travail quotidien sur une transaction ; renoncer à une variante lecture seule de chaque écran allège l'admin et les développements du Lot 2.*

- **AUTH-08** — Seul un titulaire de `eticdocs.manage` accède aux écrans et aux données de l'admin web. Tout autre membre authentifié (`eticdocs.read`, `eticdocs.write` ou aucun droit ETIC Docs) voit une page de profil — identité, droits ETIC Docs, déconnexion — et aucune navigation. *CA : un utilisateur `read` ou `write` connecté à l'admin, quelle que soit l'URL demandée, voit la page de profil ; tout appel à une route de données de l'admin avec sa session reçoit 403 ; le profil de session et la déconnexion restent accessibles.*

### 4.3 Identité sur la carte HubSpot

**Décision** : les appels de la carte vers le backend passent par **`hubspot.fetch()`** — requêtes **signées par HubSpot**, **signature vérifiée côté backend**. *Justification : identité HubSpot fiable sans session propre dans l'extension.*

- **AUTH-03** — Toute requête issue de la carte dont la signature HubSpot est absente ou invalide est rejetée (401) avant tout traitement métier. *CA : test automatisé — signature altérée → 401 ; signature valide → traitement normal.*
- **AUTH-04** — **Rapprochement automatique par email** : à la première requête d'un utilisateur HubSpot inconnu, le backend recherche un compte ETIC Members portant le même email ; s'il existe, l'association `hubspot_user_id ↔ membre` est créée et persistée sans action de l'utilisateur. *CA : sur un jeu de test avec emails concordants, l'association est créée dès la première requête, sans interaction.*
- **AUTH-05** — **Liage de compte unique** : si aucun compte ne correspond par email, la carte propose une popup SSO ETIC Members ; après authentification réussie, l'association `hubspot_user_id ↔ membre` est persistée. Aucune ressaisie manuelle en masse d'identifiants HubSpot n'est requise ; aucun re-liage n'est demandé aux requêtes suivantes. *CA : après un liage réussi, les requêtes suivantes du même `hubspot_user_id` sont attribuées au membre sans nouvelle interaction.*
- **AUTH-06** — Les droits appliqués aux requêtes de la carte sont ceux du compte ETIC Members associé (AUTH-02). *CA : un utilisateur HubSpot lié à un compte `read` ne peut déclencher aucune action d'écriture (403) ; l'UI de la carte masque ces actions ; un utilisateur lié à un compte `write` crée l'étude et la resynchronise depuis la carte.*
- **À trancher** (§15.4) — comportement de la carte pour un utilisateur HubSpot sans compte ETIC Members qui refuse ou échoue le liage.

### 4.4 Annuaire ETIC Members

- **AUTH-07** — Le backend interroge l'**API annuaire ETIC Members** (`docs/etic-members/DIRECTORY_API.md`) pour récupérer des informations générales sur l'association, notamment l'identité du **président**, du **secrétaire général** et du **trésorier** en poste. Ces informations sont nécessaires à terme à la génération de documents (Lot 2) ; le Lot 1 pose l'accès et les expose au contexte d'étude agrégé (GEN-01). *CA : un service interne restitue ces trois identités depuis l'annuaire ; l'indisponibilité de l'annuaire est gérée conformément à NFR-06.*

Le cahier n'invente aucun détail de cette API : le contrat de référence est `docs/etic-members/DIRECTORY_API.md`.
 
## 5. Règles métier

### 5.1 Étude et numéro d'étude

Une **étude** est l'unité de travail d'ETIC. Elle correspond à **une transaction HubSpot** (relation 1 ↔ 1) et est identifiée par un **numéro à 4 chiffres**.

**Décision** (§15.1 tranchée) : le numéro d'étude est **dérivé du nom de la transaction HubSpot** — ce sont **systématiquement les 4 premiers caractères** de la propriété `dealname` (exemple : transaction « 0421 - Refonte du site X » → numéro `0421`). ETIC Docs ne dispose donc **d'aucune séquence interne** et ne demande **aucune saisie manuelle** du numéro. *Justification : le numéro existe déjà dans la convention de nommage HubSpot appliquée par l'association ; toute autre source créerait une deuxième vérité et un risque de divergence.*

- **MET-01** — Le numéro d'étude (4 chiffres) est unique dans ETIC Docs. *CA : contrainte d'unicité en base ; la création d'un doublon est rejetée avec une erreur explicite.*
- **MET-02** — Chaque étude référence l'identifiant de sa transaction HubSpot ; cette référence est obligatoire et unique. *CA : impossible de créer une étude sans identifiant de transaction ; deux études ne peuvent référencer la même transaction.*
- **MET-13** — **Dérivation du numéro d'étude** : le numéro est extrait des **4 premiers caractères du nom de la transaction HubSpot** (`dealname`), par une **fonction unique** du code également utilisée à la création de l'étude et à chaque resynchronisation (MET-09). Le numéro n'est jamais saisi manuellement. *CA : tests unitaires de la fonction d'extraction (nom nominal, espaces de tête, nom trop court, 4 premiers caractères non numériques) ; aucune autre voie d'attribution du numéro n'existe dans le code.*
- **MET-14** — **Nom de transaction non conforme** : si les 4 premiers caractères du `dealname` ne forment pas 4 chiffres (ou si le nom est plus court), aucune étude n'est créée ni mise à jour silencieusement : l'opération est **rejetée avec une erreur explicite** citant le nom de transaction fautif, et la carte HubSpot affiche un message invitant à corriger le nom de la transaction. *CA : transaction nommée « Refonte site X » → création refusée avec message explicite ; aucune écriture partielle en base ; l'incident est journalisé (NFR-04).*
- **MET-15** — **Renommage d'une transaction** : si une resynchronisation (MET-09) fait apparaître un numéro dérivé différent du numéro de l'étude existante, le numéro en base **n'est pas modifié automatiquement** ; l'écart est signalé (erreur explicite dans l'admin et la carte) et journalisé, la correction relevant d'une action d'administration `manage`. *CA : après renommage d'une transaction de test, la resynchronisation signale l'écart, ne renumérote pas l'étude et ne casse pas les rattachements Drive (INT-03).*
- **Tranché** (§15.6, 2026-09-13) — procédure de création d'une étude, détaillée en §5.1.1 ci-dessous.

#### 5.1.1 Création d'une étude et types de contrat (décision §15.6)

> **Portée.** Cette décision **amende** MET-01, MET-13 et INT-03 là où ils supposaient un numéro à 4 chiffres et un dossier `ETUDE <numéro>` : les conventions cadres et leurs bons de commande imposent un identifiant de 5 chiffres ou plus et une autre convention de nommage. Là où les deux textes divergent, cette section fait foi.

**Types de contrat.** Toute transaction porte la propriété HubSpot obligatoire **« Type de contrat »** (nom interne `type_de_contrat`), de valeur `CE` (convention d'étude, cas le plus courant), `CC` (convention cadre, transaction sans montant) ou `BC` (bon de commande encadré par une CC). Chacun des trois types donne lieu à une ligne `etudes`, qui porte son **type** pour permettre le tri et l'exclusion de certains types dans les recherches. Une propriété absente ou hors de ces trois valeurs est une **erreur explicite**.

**Identifiant d'étude** (dérivé du `dealname`, jamais saisi) :

| Type | Nom de transaction | Identifiant | Dossier Drive |
|---|---|---|---|
| CE | `3732 - Audit de l'infrastructure …` | `3732` | `ETIC Docs/Etudes/3732 - CE` |
| CC | `4117 - EDF …` | `4117` | `ETIC Docs/Etudes/4117 - CC` |
| BC | `4117 - BC 1 - Etude de …` | `41171` (CC + numéro de BC, concaténés ; `BC 12` → `411712`) | `ETIC Docs/Etudes/41171 - BC1` |

- Le nom d'un BC est reconnu sous la **forme stricte** `NNNN - BC n` ; aucune variante d'écriture n'est tolérée.
- Les dossiers sont **à plat** sous `Etudes` : l'identifiant suffit à retrouver n'importe quel dossier par recherche.
- Un `type_de_contrat` qui **contredit la forme du nom** (type BC sans `BC n`, ou type CE/CC avec `BC n`) fait **refuser la création**.

**Déclenchement et droits.** Une étude est créée **depuis la carte HubSpot** (état vide de HUB-06) par un utilisateur `eticdocs.write`, ou **depuis l'admin** par un utilisateur `eticdocs.manage`. La création automatique à la détection d'une transaction relève du **Lot 2**. Aucune reprise en masse de l'existant : les études en cours sont créées à l'unité, à la demande.

**Création d'un BC.** ETIC Docs cherche dans HubSpot la transaction de la CC : nom commençant par `NNNN - ` et `type_de_contrat = CC`. Si l'étude CC n'existe pas encore dans ETIC Docs, elle est **créée automatiquement** dans la même opération. Aucune transaction CC trouvée, ou plusieurs : **erreur explicite**, rien n'est créé.

**Initialisation.** La création déclenche une **resynchronisation immédiate** : le JSON d'étude naît avec son bloc Personnes et sa fraîcheur. Le dossier Drive n'est créé qu'au **premier import**. Au Lot 1, le JSON est resynchronisé à la **création** et à **chaque import de document** (en plus du bouton « Rafraîchir la synchro ») ; si HubSpot est indisponible lors d'un import — ou si l'étude est incohérente avec sa transaction —, l'import est **maintenu** et la resynchronisation sautée, journalisée. Le dossier Drive étant désigné par l'identifiant **en base**, que rien ne modifie, l'import reste sûr dans les deux cas. La resynchronisation systématique avant toute action sensible relève du Lot 2 (MET-10).

**Refus et journalisation.** Une création refusée pour nom non conforme (MET-14) est tracée par un **log applicatif structuré** — le journal d'audit reste réservé aux actions qui ont eu lieu. Une création réussie est journalisée (NFR-04), y compris celle d'une CC créée automatiquement.

**Incohérences.** Sont des incohérences : deux transactions désignant le **même identifiant** (la seconde création est refusée), une transaction **renommée** dont l'identifiant ne correspond plus à son étude (MET-15), un `type_de_contrat` **devenu contradictoire** avec le nom. Elles sont :
- **listées dans un écran de l'admin** ;
- **signalées sur la carte** par un bandeau d'erreur, tant qu'elles persistent — la consultation reste possible, les actions d'écriture sont désactivées, et l'utilisateur est invité à corriger la transaction dans HubSpot ;
- **levées automatiquement** dès que la cause disparaît (vérification à la synchronisation et à l'ouverture de la carte), chaque levée étant journalisée.

**L'étude suit HubSpot quand HubSpot est juste** (2026-09-15). HubSpot est souvent mal renseigné à la création ; une fois la transaction corrigée, l'incohérence qui en résulte ne se lèverait qu'en rendant la transaction fausse à nouveau. La carte propose donc, sous le bandeau, une **correction** ouverte à tout utilisateur `eticdocs.write` — jamais automatique, toujours dans le sens de HubSpot :
- **aligner l'étude** sur sa transaction : identifiant, type de contrat et convention cadre d'un BC sont **redérivés** du nom et du type actuels, par la même règle qu'à la création. Couvre le type corrigé (CE ↔ CC), le numéro corrigé, et l'étude qui était en réalité un bon de commande (ou l'inverse) — la convention cadre est alors retrouvée, ou créée depuis HubSpot comme à la création d'un BC ;
- **rattacher l'étude** à la transaction affichée, quand celle qui la portait **ne la désigne plus** (supprimée, fusionnée ou renommée) et que la transaction affichée en revendique l'identifiant.

Refus, sans rien modifier : nom ou type de transaction non conformes (c'est HubSpot qui est faux) ; identifiant cible déjà porté par une autre étude ; convention cadre qui encadre des bons de commande (leurs identifiants dérivent du sien) ; rattachement tant que l'autre transaction désigne toujours l'étude. Une correction resynchronise l'étude, **renomme son dossier Drive** s'il existe (`4117 - CE` → `4118 - CC`), lève les incohérences et est journalisée (`etude.alignement_hubspot`, `etude.rattachement`). Les documents restent rattachés : ils sont désignés par leur identifiant Drive, pas par leur chemin.

**Aucune renumérotation automatique.** La resynchronisation refuse toujours une étude incohérente (MET-15) : seule une correction explicite, depuis la carte, modifie l'identifiant, le type ou la transaction d'une étude, et uniquement pour reprendre ce que porte HubSpot. Cela précise MET-15 : la « correction relevant d'une action d'administration » est une action dans HubSpot, ou cette correction explicite — ouverte à `eticdocs.write`, car c'est à qui suit l'étude de constater que HubSpot est désormais juste.

### 5.2 Libellés d'associations HubSpot (contacts ↔ transaction)

Les rôles des contacts d'une étude sont portés par les **libellés d'association** HubSpot entre le contact et la transaction :

| Rôle métier | Libellé affiché | Nom interne HubSpot | Usage |
|---|---|---|---|
| Client | « Client.e » | `signataire` ⚠️ (nom interne trompeur) | Contact client de l'étude |
| Intervenant | « Intervenant.e » | `intervenant` | Étudiant réalisant l'étude |
| Signataire des documents légaux | « Signataire » | `signataire_decideur` | Destinataire des documents contractuels : convention d'étude (CE), convention cadre (CC), bons de commande (BC) |
| Payeur | « payeur » | `payeur` | Destinataire des factures : acompte (FA), intermédiaire (FI), solde (FS) — factures générées par Pennylane, hors ETIC Docs |

⚠️ **Avertissement — noms internes trompeurs** : le rôle métier « Client » porte le nom interne `signataire`, tandis que le rôle « Signataire des documents légaux » porte le nom interne `signataire_decideur`. Toute confusion enverrait des documents contractuels au mauvais contact.

- **MET-03** — Le mapping rôle métier ↔ nom interne HubSpot est défini **en un unique endroit du code**, conforme au tableau ci-dessus ; toute résolution de contact par rôle passe par ce mapping. *CA : tests unitaires du mapping ; aucun usage direct des noms internes hors de ce module (vérifiable par recherche dans le code).*

### 5.3 Nomenclature des documents

- **Documents contractuels** — destinataire par défaut : rôle « Signataire » (`signataire_decideur`) : **CE** (convention d'étude), **CC** (convention cadre), **BC** (bon de commande).
- **Documents de trésorerie** — destinataire par défaut : rôle « payeur » (`payeur`) : **FA** (facture d'acompte), **FI** (facture intermédiaire), **FS** (facture de solde). Ces factures sont générées par Pennylane, hors ETIC Docs (§3.3) ; ETIC Docs les référence et les visualise seulement.

- **MET-04** — Les types de documents forment un **référentiel configurable** (§8.3). Les types CE, CC, BC, FA, FI, FS existent dès l'initialisation. *CA : les six types sont présents après le seed de la base et visibles dans l'admin.*
- **MET-05** — Chaque type de document porte un **rôle destinataire par défaut**, exprimé comme libellé d'association (§5.2). *CA : dans le seed, CE/CC/BC → « Signataire » et FA/FI/FS → « payeur » ; propriété modifiable dans l'admin.*

### 5.4 JSON d'étude

Chaque étude possède un **JSON d'étude** : document structuré, stocké en JSONB (§9), qui constitue la **source de vérité de suivi** de l'étude.

#### 5.4.1 Contenu

| Bloc | Champs |
|---|---|
| **Phases** (liste) | numéro, titre, description, nombre de JEH, prix unitaire du JEH, **prix de la phase (calculé** = nb JEH × prix unitaire du JEH**)**, date de début, date de fin |
| **Livrables** (liste — fournis au client) | nom, fonctionnalités, utilisation, ressources, format (champs texte) |
| **Éléments à fournir par le client** (liste — prérequis client) | nom, fonctionnalités, utilisation, ressources, format (champs texte) |
| **Dates** | date de signature, date de fin de l'étude |
| **Taux** | taux de frais de gestion, taux d'éco-participation |
| **Synthèse** | description courte de l'étude ; texte « objectifs de l'étude » ; texte « limites de l'étude » (ces deux textes cadrent le périmètre contractuel) |
| **Totaux (calculés)** | prix total (somme des prix de phases), nombre total de JEH (somme des JEH des phases) |
| **Personnes** | liste des intervenants et liste des clients, chacun avec son **identifiant de contact HubSpot** (permet des requêtes ultérieures) |
| **Métadonnées** | version du schéma, `updated_at`, provenance de la dernière synchronisation |

Exemple **illustratif, non normatif** — le schéma normatif est le modèle Pydantic versionné :

```json
{
  "schema_version": 1,
  "etude": { "numero": "0421", "hubspot_deal_id": "…" },
  "synthese": { "description": "…", "objectifs": "…", "limites": "…" },
  "dates": { "signature": "2026-09-01", "fin_etude": "2026-12-15" },
  "taux": { "frais_gestion": 0.05, "eco_participation": 0.01 },
  "phases": [
    { "numero": 1, "titre": "…", "description": "…", "nb_jeh": 4,
      "prix_jeh": 400.0, "prix_phase": 1600.0,
      "date_debut": "2026-09-02", "date_fin": "2026-09-30" }
  ],
  "livrables": [
    { "nom": "…", "fonctionnalites": "…", "utilisation": "…", "ressources": "…", "format": "…" }
  ],
  "elements_client": [
    { "nom": "…", "fonctionnalites": "…", "utilisation": "…", "ressources": "…", "format": "…" }
  ],
  "totaux": { "prix_total": 1600.0, "nb_jeh_total": 4 },
  "personnes": {
    "intervenants": [ { "hubspot_contact_id": "…" } ],
    "clients": [ { "hubspot_contact_id": "…" } ]
  },
  "sync": { "updated_at": "2026-08-14T10:00:00Z", "source": "hubspot" }
}
```

#### 5.4.2 Champs calculés

- **MET-06** — Les champs calculés (prix de phase, prix total, nombre total de JEH) ne sont **jamais saisis à la main** : le backend les recalcule systématiquement à chaque écriture ; toute valeur fournie pour un champ calculé est ignorée et remplacée par le recalcul. *CA : après toute écriture, les champs calculés valent exactement les valeurs recalculées ; l'admin les présente en lecture seule (ADM-05).*

#### 5.4.3 Schéma versionné et validation

- **MET-07** — Le JSON d'étude est validé à l'écriture par un **schéma Pydantic versionné** ; chaque document persisté porte sa version de schéma. Toute écriture non conforme est rejetée avec une erreur explicite. *CA : tests de validation (champ manquant, type invalide → rejet explicite) ; la version de schéma figure dans chaque JSON persisté ; la procédure de migration de version est documentée.*

#### 5.4.4 Fraîcheur et synchronisation HubSpot

- **MET-08** — Chaque JSON porte des **métadonnées de fraîcheur** : `updated_at` et provenance de la dernière synchronisation. *CA : ces métadonnées sont présentes et mises à jour à chaque synchronisation ou édition.*
- **MET-09** — Le socle expose une opération de **resynchronisation** du JSON avec HubSpot (données de la transaction, contacts et associations concernés), déclenchable depuis la carte (HUB-04) et l'admin (ADM-05). *CA : après resynchronisation, les données issues de HubSpot et les métadonnées de fraîcheur sont à jour ; l'opération est journalisée (NFR-04).*
- **MET-10** — **Règle de fraîcheur** — **Hors périmètre Lot 1 — contrainte d'extensibilité** pour ses cas d'usage : avant toute **action sensible** (génération de document, envoi en signature — Lot 2), le JSON est resynchronisé ou revalidé avec HubSpot. Le Lot 1 fournit le mécanisme (MET-09) sous forme réutilisable ; le Lot 2 devra l'invoquer systématiquement. *CA (Lot 1) : le contrôle de fraîcheur est disponible comme service dédié et testé.*
- **Partiellement tranché** (§15.5, 2026-09-18) — bloc Personnes, identité de l'étude, montants et dates de la transaction sont synchronisés depuis HubSpot, qui fait foi ; phases, livrables, synthèse et taux sont saisis dans ETIC Docs ; la répartition du reste est à confirmer. **À trancher** (§15.7) — resynchronisation automatique périodique en complément de l'action manuelle.

#### 5.4.5 Personnes

- **MET-11** — Chaque personne du bloc Personnes (intervenant ou client) porte son **identifiant de contact HubSpot**. *CA : la validation du schéma rejette toute personne sans identifiant de contact.*

#### 5.4.6 Export en masse — Hors périmètre Lot 1 — contrainte d'extensibilité

- **MET-12** — Les JSON d'étude sont **exportables en masse** dans un format stable (schéma versionné), afin d'alimenter à terme une base vectorisée et des recherches par domaine, phase ou livrable. La vectorisation elle-même est **hors périmètre Lot 1**. *CA (Lot 1) : une commande ou un endpoint exporte l'ensemble des JSON valides, chacun avec sa version de schéma.*

### 5.5 Contexte d'étude agrégé — préparation de la génération

**Décision** : la génération de documents (Lot 2) procédera par **copie de template Google Docs/Slides, remplacement de balises et export PDF** via les API Google. *Justification : formats natifs de l'association ; templates maintenables directement par les membres.*

**Hors périmètre Lot 1 — contrainte d'extensibilité** : le Lot 1 ne génère aucun document, mais pose les trois briques nécessaires : le connecteur Drive (§6.3), le référentiel des types de documents et de leurs balises (§8.3), et l'agrégation du contexte :

- **GEN-01** — Un service agrège, pour une étude donnée : les données de la **transaction**, de ses **contacts** (avec leurs rôles §5.2) et de l'**entreprise** HubSpot ; le **JSON d'étude** ; les informations d'**annuaire ETIC Members** (président, secrétaire général, trésorier — AUTH-07). *CA (Lot 1) : pour une étude de test, le service retourne un contexte complet et typé, couvert par des tests, prêt à être consommé par la génération future.*
 
## 6. Intégrations externes

Les contrats détaillés (endpoints, scopes, formats, gestion des erreurs par service) sont tenus à jour dans **`INTEGRATIONS.md`**. Cette section fixe les décisions et les exigences.

### 6.1 HubSpot

**Décision** : projet développeur HubSpot avec **app privée** + **UI Extension React** affichée sur la fiche **Transaction**, en **barre latérale droite**. Les appels de la carte vers le backend passent par **`hubspot.fetch()`** (requêtes signées, vérifiées côté backend — AUTH-03). *Justification : intégration native au poste de travail des membres ; identité fiable sans session dédiée.*

- **INT-01** — Le backend lit dans HubSpot les transactions, contacts, entreprises et associations (avec leurs libellés §5.2) nécessaires au JSON d'étude et à la carte. *CA : la resynchronisation (MET-09) alimente correctement le JSON depuis une transaction de test et ses associations.*
- **INT-02** — Les scopes de l'app privée respectent le **moindre privilège** ; le Lot 1 ne requiert a priori que des scopes de lecture, et toute demande d'écriture doit être justifiée. La liste des scopes est documentée dans `INTEGRATIONS.md`. *CA : revue de la liste des scopes ; aucun scope non utilisé par le Lot 1.*

### 6.2 ETIC Members

**Décision** : ETIC Docs est **client** des contrats ETIC Members — SSO (`docs/etic-members/AUTHENTICATION.md`) et annuaire (`docs/etic-members/DIRECTORY_API.md`) — et n'en duplique aucun détail. *Justification : source de vérité unique, documentation vivante maintenue côté ETIC Members.*

Exigences associées : AUTH-01 et AUTH-02 (SSO), AUTH-07 (annuaire), NFR-06 (indisponibilité).

### 6.3 Google Drive

**Décision** : les fichiers sont stockés sur le **Drive partagé Google « ETIC Docs »** (100 To), via l'**API Google Drive** et un **compte de service** ayant accès à ce Drive partagé. *Justification : volumétrie disponible et formats natifs Google (Docs, Slides) requis par la génération future.*

- **INT-03** — Arborescence imposée : `ETIC Docs/Etudes/ETUDE <numéro à 4 chiffres>` pour les fichiers d'une étude ; `ETIC Docs/Templates` pour les templates. *CA : tout fichier importé pour l'étude 0421 est déposé dans `ETIC Docs/Etudes/ETUDE 0421` ; le dossier est créé automatiquement s'il n'existe pas.*
- **INT-04** — PostgreSQL stocke les **métadonnées et références** (identifiant Drive, type, étude, statut) ; le Drive stocke les fichiers volumineux (PDF, Google Docs, Google Slides…). *CA : le modèle Document ne comporte aucune colonne de contenu binaire ; l'ouverture d'un document passe par son lien Drive.*
- **INT-05** — Le compte de service applique le **moindre privilège** : accès au seul Drive partagé « ETIC Docs » (NFR-03) ; ses identifiants sont fournis par variables d'environnement (NFR-02). *CA : la configuration documentée n'accorde aucun autre accès Google.*

### 6.4 LiveConsent — Hors périmètre Lot 1 — contrainte d'extensibilité

**Décision** : la signature électronique (Lot 2) s'appuiera sur le prestataire **LiveConsent**. *Justification : prestataire retenu par l'association.*

- **INT-06** — Le socle définit une **abstraction « fournisseur de signature »** (interface neutre, indépendante du prestataire) et le **suivi de statut** des documents : `brouillon` / `envoyé` / `signé`. Aucun code spécifique LiveConsent n'entre dans le Lot 1. *CA (Lot 1) : le statut existe sur chaque document et ses transitions sont contrôlées (DATA-03) ; l'interface d'abstraction est définie et testée avec une implémentation factice.*

### 6.5 Pennylane

**Décision** : la comptabilité et la **génération des factures** sont gérées par **Pennylane**, qui dispose de sa propre extension HubSpot. **ETIC Docs ne génère aucune facture** et n'intègre pas l'API Pennylane. *Justification : outil comptable déjà en place ; éviter tout doublon de responsabilité.*

- **INT-07** — ETIC Docs se limite au **référencement et à la visualisation** des documents de trésorerie (FA/FI/FS) associés à une étude, comme tout autre document (import §8.2, affichage §7.2 et §8.1). *CA : aucun endpoint ni écran de génération de facture ; une FA importée apparaît dans la section « Gestion trésorerie » de la carte avec son lien Drive.*
 
## 7. Carte HubSpot (fiche Transaction)

### 7.1 Structure

La carte comporte trois sections : **« Documents d'étude »**, **« Gestion trésorerie »**, **« Gestion intervenants »**. Elle est structurée pour accueillir les actions du Lot 2 sans refonte (emplacements d'actions prévus par section).

### 7.2 Périmètre Lot 1

- **HUB-01** — **Documents d'étude** : liste des documents contractuels et autres fichiers associés à la transaction (référencés dans ETIC Docs), avec type, statut et lien d'ouverture (Drive). *CA : pour une transaction liée à une étude comportant N documents référencés, la carte affiche les N entrées avec leur statut exact et des liens fonctionnels.*
- **HUB-02** — **Gestion trésorerie** : liste des documents de trésorerie référencés (FA/FI/FS…), statut et liens d'ouverture. Aucune action de génération (§6.5). *CA : une FS importée via l'admin apparaît dans cette section avec son lien Drive.*
- **HUB-03** — **Gestion intervenants** : affichage des intervenants de l'étude issus du JSON d'étude (bloc Personnes), avec lien vers la fiche contact HubSpot. *CA : les intervenants listés correspondent exactement au JSON après resynchronisation.* Le contenu au-delà de cet affichage minimal est **À trancher** (§15.2).
- **HUB-04** — Action **« Rafraîchir la synchro »** : déclenche la resynchronisation du JSON d'étude (MET-09) et affiche la fraîcheur (date et provenance de la dernière synchronisation). *CA : après le clic, `updated_at` et la provenance sont mis à jour et affichés.*
- **HUB-05** — Action **« Ouvrir l'admin »** : lien profond vers l'étude concernée dans `docs.etic-insa.com`, proposé aux seuls titulaires de `eticdocs.manage` (AUTH-08). *CA : le lien ouvre directement la vue de l'étude ; il n'est proposé ni à un utilisateur `read` ni à un utilisateur `write`.*
- **HUB-06** — Si la transaction n'est associée à aucune étude ETIC Docs, la carte affiche un état vide explicite (message, pas d'erreur). *CA : transaction sans étude → message explicite ; aucun appel en échec visible.*

### 7.3 Lot 2 — Hors périmètre Lot 1 — contraintes d'extensibilité

Le socle (carte et backend) doit permettre, sans refonte :

- la **création de documents pré-remplis** depuis la carte, s'appuyant sur le référentiel des types et balises (§8.3) et le contexte d'étude agrégé (GEN-01) ;
- l'**envoi en signature** LiveConsent au contact de rôle « Signataire » (`signataire_decideur`), via l'abstraction fournisseur de signature (INT-06) et après contrôle de fraîcheur (MET-10) ;
- un **formulaire de demande liée à la trésorerie** s'appuyant sur les **devis HubSpot** existants.

Ces actions de la carte sont des écritures : elles requièrent `eticdocs.write` (AUTH-02).

Aucune interface ni workflow de ces fonctionnalités n'est spécifié dans ce cahier.
 
## 8. Interface d'administration (`docs.etic-insa.com`)

L'admin est accessible après SSO (§4.2) et réservée aux titulaires de `eticdocs.manage` (AUTH-08) : ses écrans ne connaissent donc pas de variante lecture seule. Pages minimales du Lot 1 :

### 8.1 Explorateur de documents

- **ADM-01** — Explorateur de **tous les documents stockés ou référencés**, filtrable par **étude**, **type** et **statut** (filtres combinables), avec lien d'ouverture Drive. *CA : sur un jeu de données de test, chaque combinaison de filtres retourne exactement les documents attendus.*

### 8.2 Import manuel de documents

- **ADM-02** — Import de documents **non générés par ETIC Docs**, avec **rattachement à une étude** : le fichier est déposé dans le dossier Drive de l'étude (INT-03) et référencé en base (type, statut, étude). *CA : après import, le document apparaît dans l'explorateur, dans la carte HubSpot de la transaction liée et dans le bon dossier Drive.* L'import relève de l'administration : il est réservé à `eticdocs.manage` et n'est pas proposé depuis la carte.
- **À trancher** (§15.3) — statut attribué aux documents importés.

### 8.3 Configuration des types de documents

- **ADM-03** — Gestion du référentiel des **types de documents** : propriétés du type (code, libellé, famille, rôle destinataire par défaut — §5.3), **template Drive associé** (fichier de `ETIC Docs/Templates`), et **balises** à remplir automatiquement à la génération. *CA : création, modification et désactivation d'un type ; association d'un template existant du Drive ; liste des balises éditable et persistée.*
- **Hors périmètre Lot 1 — contrainte d'extensibilité** : la sémantique d'exécution des balises (résolution balise → valeur du contexte GEN-01) relève du Lot 2 ; le Lot 1 stocke leur définition dans un format stable.

### 8.4 Paramètres

- **ADM-04** — Page de **paramètres** applicatifs, extensible au fil du développement. *CA : la page existe et permet de modifier au moins un paramètre persisté (valeur relue après redémarrage de l'application).*

### 8.5 JSON d'étude

- **ADM-05** — **Consultation et édition contrôlée** du JSON d'étude : validation par le schéma versionné (MET-07), champs calculés en lecture seule et recalculés (MET-06), affichage de la fraîcheur (MET-08), déclenchement de la resynchronisation (MET-09). L'édition du JSON d'étude relève de l'administration et est réservée à `eticdocs.manage` ; la resynchronisation reste ouverte à `eticdocs.write` depuis la carte (HUB-04). *CA : une édition invalide est rejetée avec un message explicite ; une édition valide est persistée, recalculée et journalisée (NFR-04).*
 
## 9. Modèle de données et stockage

### 9.1 Principes

**Décision** : PostgreSQL porte les **métadonnées, les références et le JSON d'étude** ; le Drive partagé porte les **fichiers**. *Justification : recherche et intégrité côté base, volumétrie et formats natifs côté Drive.* Le schéma détaillé (tables, colonnes, types, index, ERD) est tenu à jour dans **`DATABASE.md`** ; cette section fixe les entités et contraintes de niveau métier.

### 9.2 Entités minimales

| Entité | Rôle | Références clés |
|---|---|---|
| Étude | Unité de travail | Numéro à 4 chiffres (unique, dérivé du nom de la transaction — MET-13), identifiant de transaction HubSpot (unique) |
| JSON d'étude | Source de vérité de suivi | JSONB versionné, rattaché à l'étude (§5.4) |
| Document | Référence d'un fichier | Identifiant Drive, type, étude, statut |
| Type de document | Référentiel configurable | Code, famille, rôle destinataire par défaut, template Drive, balises |
| Balise | Champ à remplir à la génération (Lot 2) | Rattachée à un type de document |
| Liaison de compte | Identité de la carte | `hubspot_user_id` ↔ membre ETIC Members (§4.3) |
| Événement d'audit | Traçabilité | Horodatage, acteur, action, cible (NFR-04) |

- **DATA-01** — Le JSON d'étude est stocké en **JSONB** et validé à l'écriture par le schéma Pydantic versionné (MET-07). *CA : aucune écriture ne peut contourner la validation via l'API.*
- **DATA-02** — Des **index** couvrent les champs de recherche : numéro d'étude, dates, intervenants. *CA : les index figurent dans les migrations Alembic ; les filtres de la **liste des études** (période de signature, période de fin, intervenant) s'appuient dessus.*
- **DATA-03** — Statuts de document : `brouillon`, `envoyé`, `signé` (INT-06), extensibles ; les transitions sont contrôlées par une machine à états. Au Lot 1, le changement de statut est **manuel**, depuis l'admin, et réservé à `eticdocs.manage` ; il sera automatisé au Lot 2 (§3.2). *CA : toute transition invalide est rejetée.*

### 9.3 Stockage Drive

Arborescence et répartition fichiers/métadonnées : INT-03 à INT-05 (§6.3).
 
## 10. Stack technique et déploiement

### 10.1 Décisions de stack

| Domaine | **Décision** | Justification |
|---|---|---|
| Backend | Python 3.12+, **FastAPI**, Pydantic v2, SQLAlchemy 2 + Alembic, pytest | Conventions identiques à ETIC Members : les agents IA travaillent avec les mêmes règles sur les deux projets |
| Conventions | Mêmes conventions de couches et de qualité qu'ETIC Members (référence : `ARCHITECTURE.md`) | Cohérence inter-projets, revue simplifiée |
| Base de données | **PostgreSQL** sur le **même VPS qu'ETIC Members** : base dédiée **`eticdocs`** sur **ETIC Data**, l'instance mutualisée de l'association (`docs/etic-data/README.md`) | Mutualisation de l'infrastructure et des sauvegardes |
| Frontend admin | **React + TypeScript + Vite**, Tailwind CSS, TanStack Query ; servi derrière le reverse proxy existant du VPS sur `docs.etic-insa.com` | Cohérence avec l'admin ETIC Members |
| Déploiement | **Docker Compose** sur le VPS mutualisé, en projet **Dokploy** comme ETIC Members (Traefik pour le TLS) | Simplicité et homogénéité d'exploitation |
| CI | Lint + tests sur chaque commit | Qualité minimale garantie en continu |
| Sauvegardes | Base `eticdocs` intégrée au dispositif existant : le service backup d'ETIC Members sauvegarde toute l'instance ETIC Data | Pas de dispositif parallèle à maintenir |

### 10.2 Exigences de déploiement

- **DEP-01** — L'application se déploie par Docker Compose sur le VPS (projet Dokploy) ; l'admin est servi en HTTPS sur `docs.etic-insa.com` derrière le reverse proxy existant, le Traefik de Dokploy. *CA : procédure documentée dans `README.md` et reproductible ; l'admin répond en HTTPS sur ce domaine.*
- **DEP-02** — La CI exécute lint et tests sur chaque commit ; un échec bloque la livraison. *CA : un commit cassant un test rend la CI rouge et empêche le déploiement.*
- **DEP-03** — La base `eticdocs` est couverte par les sauvegardes de l'instance ETIC Data ; une **restauration est testée** au moins une fois avant la mise en production. *CA : compte rendu du test de restauration.*
 
## 11. Exigences non fonctionnelles

### 11.1 Sécurité

- **NFR-01** — Vérification systématique des **signatures HubSpot** sur toutes les requêtes issues de la carte (AUTH-03) — aucune exception, aucun mode « debug » la désactivant en production. *CA : couvert par les tests d'AUTH-03 ; aucune configuration de contournement en production.*
- **NFR-02** — Tous les **secrets** (HubSpot, Google, ETIC Members, base de données) sont fournis par **variables d'environnement**, documentées dans `.env.example` (commenté), jamais commités. *CA : aucun secret dans l'historique Git ; l'application refuse de démarrer si un secret requis manque, avec un message explicite.*
- **NFR-03** — **Principe du moindre privilège** : compte de service Google limité au Drive partagé (INT-05), scopes HubSpot limités (INT-02), droits applicatifs à trois niveaux (AUTH-02).

### 11.2 Journal d'audit

- **NFR-04** — Les **actions sensibles** sont journalisées : import de document, édition du JSON d'étude, resynchronisation, modification du référentiel des types, liage de compte, changement de statut d'un document. Chaque entrée comporte : horodatage, acteur, action, cible. Le journal est consultable par un utilisateur `manage` et n'est pas modifiable via l'API. *CA : chaque action listée produit une entrée exacte ; toute tentative de modification d'une entrée est rejetée.*

### 11.3 RGPD

- **NFR-05** — **Minimisation des données personnelles** : ETIC Docs conserve les identifiants de contacts HubSpot et les seuls champs requis par le JSON d'étude et l'acheminement des documents ; pas de réplication massive du CRM. La suppression ou la rectification des données personnelles d'un contact sur demande est possible et documentée. *CA : procédure d'effacement documentée et exécutable ; revue des champs personnels stockés consignée dans `DATABASE.md`.*

### 11.4 Résilience et gestion des erreurs

- **NFR-06** — L'indisponibilité de HubSpot, du Drive ou d'ETIC Members ne corrompt aucune donnée et produit des **erreurs explicites** ; la carte et l'admin affichent un **état dégradé lisible** (message clair, pas d'écran vide). *CA : tests simulant l'indisponibilité de chaque service externe ; aucune écriture partielle non signalée.*
- **NFR-07** — Tous les appels externes ont des **timeouts** et des **retries** raisonnables ; les modalités précises relèvent de `ARCHITECTURE.md` et `INTEGRATIONS.md`. *CA : aucun appel externe sans timeout (vérifiable par revue de la couche d'intégration).*

### 11.5 Observabilité

- **NFR-08** — **Logs structurés** (format JSON, niveau configurable) avec identifiant de corrélation par requête ; les erreurs d'intégration sont identifiables par service externe. *CA : une requête peut être suivie de bout en bout dans les logs via son identifiant.*
 
## 12. Charte graphique

- **CHA-01** — Les interfaces (admin web et carte HubSpot) sont **claires (thème clair)**, modernes et sobres. Couleur d'accent : **orange HubSpot `#FF7A59`**. *CA : revue visuelle ; la couleur d'accent est définie en un point unique (configuration Tailwind pour l'admin).*
- **CHA-02** — La carte HubSpot respecte les **composants et contraintes du SDK UI Extensions** ; la charte s'applique dans les limites permises par le SDK. *CA : la carte n'utilise que des composants du SDK UI Extensions.*
 
## 13. Critères d'acceptation du Lot 1

Le Lot 1 est accepté quand : (1) chaque exigence du cahier satisfait son critère d'acceptation ; (2) le scénario de recette bout-en-bout (§13.2) passe sur un environnement de recette.

### 13.1 Récapitulatif par domaine

| Domaine | Exigences | Sections |
|---|---|---|
| Authentification et droits | AUTH-01 à AUTH-08 | §4 |
| Règles métier et JSON d'étude | MET-01 à MET-15, GEN-01 | §5 |
| Intégrations externes | INT-01 à INT-07 | §6 |
| Carte HubSpot | HUB-01 à HUB-06 | §7 |
| Interface d'administration | ADM-01 à ADM-05 | §8 |
| Données | DATA-01 à DATA-03 | §9 |
| Déploiement | DEP-01 à DEP-03 | §10 |
| Transverses | NFR-01 à NFR-08 | §11 |
| Charte graphique | CHA-01, CHA-02 | §12 |

### 13.2 Scénario de recette bout-en-bout

1. Un membre ETIC ouvre la carte sur une transaction de test : son compte HubSpot est rapproché automatiquement par email (AUTH-04) ou lié via la popup SSO (AUTH-05).
2. Il déclenche « Rafraîchir la synchro » : le JSON d'étude est resynchronisé depuis HubSpot et la fraîcheur affichée est à jour (HUB-04, MET-08, MET-09).
3. Dans l'admin, un utilisateur `manage` importe un PDF et le rattache à l'étude : le fichier apparaît dans le dossier de l'étude nommé selon §5.1.1 (ex. `ETIC Docs/Etudes/0421 - CE`), dans l'explorateur et dans la section adéquate de la carte, avec un lien Drive fonctionnel (ADM-02, INT-03, HUB-01/HUB-02).
4. Un utilisateur `write` crée une étude depuis l'état vide de la carte d'une autre transaction de test et la resynchronise ; la carte ne lui propose pas « Ouvrir l'admin ». Connecté à l'admin, il ne voit que sa page de profil, et tout appel à une route de données de l'admin lui répond 403 (AUTH-02, AUTH-06, AUTH-08, HUB-05).
5. Un utilisateur `read` consulte l'étude depuis la carte sans pouvoir la créer ni la resynchroniser ; connecté à l'admin, il ne voit que sa page de profil, et tout appel à une route de données de l'admin lui répond 403 (AUTH-02, AUTH-06, AUTH-08).
6. Le journal d'audit contient les entrées de liage, de resynchronisation et d'import (NFR-04).
7. HubSpot est rendu indisponible (simulation) : la carte et l'admin affichent un état dégradé explicite, sans corruption de données (NFR-06).
 
## 14. Risques et points de vigilance

| # | Risque | Impact | Mitigation |
|---|---|---|---|
| 14.2 | **Emails HubSpot ↔ ETIC Members** non concordants pour certains membres | Rapprochement automatique impossible | Liage de compte unique par popup SSO (AUTH-05) ; suivi des comptes non liés |
| 14.3 | **Quotas API Google** (Drive) | Lenteurs ou erreurs lors des imports et listages | Métadonnées servies depuis PostgreSQL (INT-04), appels Drive minimisés, retries avec backoff (NFR-07) |
| 14.4 | **Dépendance à la fraîcheur du JSON** d'étude | Actions du Lot 2 (génération, signature) exécutées sur des données périmées | Règle de fraîcheur (MET-10), resynchronisation exposée (MET-09), fraîcheur visible (HUB-04, ADM-05) |
| 14.5 | VPS **mutualisé** avec ETIC Members | Incidents de ressources croisés entre applications | Limites de ressources dans Docker Compose ; supervision existante du VPS |
| 14.6 | Capacités de l'**API LiveConsent** non validées à ce stade | Remise en cause du choix ou du modèle d'intégration au Lot 2 | Abstraction « fournisseur de signature » (INT-06) : aucun couplage dans le socle |
| 14.7 | **Convention de nommage des transactions HubSpot** non respectée (nom ne commençant pas par les 4 chiffres) ou transaction renommée | Numéro d'étude indérivable, création refusée, ou divergence entre le numéro en base et le nom de la transaction | Rejet explicite et message d'invitation à corriger le nom (MET-14) ; pas de renumérotation automatique et signalement de l'écart (MET-15) ; convention de nommage rappelée aux membres et vérifiée sur les transactions existantes en début de projet |
 
## 15. Questions « À trancher »

| # | Question | Options envisagées |
|---|---|---|
| 15.1 | ~~Source d'attribution du **numéro d'étude** (MET-01)~~ — **tranchée** | **Décision** : les **4 premiers caractères du nom de la transaction HubSpot** (`dealname`) — voir §5.1, MET-13 à MET-15. Ni séquence interne, ni saisie manuelle. |
| 15.2 | Contenu Lot 1 des sections « Gestion trésorerie » et « Gestion intervenants » au-delà de l'affichage minimal (HUB-02, HUB-03) | Affichage seul ; ajout d'indicateurs simples (compteurs, fraîcheur) |
| 15.3 | **Statut des documents importés** manuellement (ADM-02, DATA-03) | Statut dédié `importé` ; réutilisation de `brouillon`/`signé` selon la nature déclarée à l'import |
| 15.4 | Comportement de la carte pour un utilisateur HubSpot **sans compte ETIC Members** (liage refusé ou échoué) (§4.3) | Carte bloquée avec message explicite ; lecture minimale sans compte (déconseillée) |
| 15.5 | **Répartition champ par champ** du JSON d'étude entre données synchronisées depuis HubSpot et données saisies dans ETIC Docs (§5.4.4) — **partiellement tranchée** (2026-09-18) | **Décision (2026-09-18)** : bloc Personnes, identité de l'étude (numéro, type, titre), montants de la transaction (`amount`, frais de gestion, éco-participation) et dates (`date_signature`, `date_de_fin`) sont synchronisés depuis HubSpot, qui fait foi ; ils se corrigent dans HubSpot. Phases, livrables, synthèse et taux restent saisis dans ETIC Docs — la répartition du reste est à confirmer. |
| 15.6 | ~~Procédure de **création d'une étude** et de rattachement à sa transaction (§5.1)~~ — **tranchée** (2026-09-13) | **Décision** : création depuis la carte par un `write` et depuis l'admin par un `manage` ; trois types de contrat (CE, CC, BC) lus dans `type_de_contrat` ; identifiant à 5 chiffres ou plus pour un BC ; création automatique de la CC d'un BC ; incohérences listées et signalées, corrigées uniquement dans HubSpot. Création automatique : Lot 2. Voir §5.1.1. |
| 15.7 | **Resynchronisation automatique** périodique du JSON, en complément de l'action manuelle (§5.4.4) | Aucune (manuel seulement) ; tâche planifiée (quotidienne par exemple) |
| 15.8 | Valeurs par défaut des **taux** (frais de gestion, éco-participation) et leur lieu de configuration | Page Paramètres (ADM-04) ; saisie à chaque étude |
| 15.9 | Politique de **rétention et d'archivage** des études clôturées et de leurs documents | Conservation illimitée sur le Drive ; archivage avec statut dédié |
| 15.10 | Objectifs de **performance** chiffrés | Aucun objectif formel au Lot 1 ; seuils simples (affichage de la carte, explorateur) |
 
## 16. Glossaire

| Terme | Définition |
|---|---|
| Junior-Entreprise | Association étudiante réalisant des études rémunérées pour des clients |
| Étude | Prestation réalisée par ETIC pour un client ; correspond à une transaction HubSpot ; identifiée par un numéro à 4 chiffres, constitué des 4 premiers caractères du nom de la transaction (MET-13) |
| JEH | Journée Étude Homme : unité de valorisation des études (prix de phase = nb JEH × prix unitaire du JEH) |
| CE | Convention d'étude — document contractuel, destinataire « Signataire » |
| CC | Convention cadre — document contractuel, destinataire « Signataire » |
| BC | Bon de commande — document contractuel, destinataire « Signataire » |
| FA / FI / FS | Factures d'acompte / intermédiaire / de solde — destinataire « payeur » ; générées par Pennylane, seulement référencées par ETIC Docs |
| Transaction | Objet HubSpot représentant une affaire ; support de la carte ETIC Docs ; une transaction ↔ une étude |
| Libellé d'association | Étiquette HubSpot qualifiant le rôle d'un contact vis-à-vis d'une transaction (§5.2) |
| Carte HubSpot / UI Extension | Composant React affiché sur la fiche Transaction, communiquant avec le backend via `hubspot.fetch()` |
| `hubspot.fetch()` | Mécanisme d'appel HTTP des UI Extensions : requêtes signées par HubSpot, signature vérifiée par le backend |
| App privée HubSpot | Application interne au portail HubSpot, porteuse des scopes d'accès à l'API |
| JSON d'étude | Document structuré (JSONB, schéma Pydantic versionné) servant de source de vérité de suivi d'une étude (§5.4) |
| Balise | Champ d'un template destiné à être rempli automatiquement lors de la génération (Lot 2) |
| Template | Modèle Google Docs/Slides stocké dans `ETIC Docs/Templates` |
| Drive partagé | Espace Google Drive « ETIC Docs » (100 To) détenu par l'organisation, accessible au compte de service |
| Compte de service | Identité technique Google utilisée par le backend pour accéder au Drive partagé |
| ETIC Members | Application de gestion des membres et des droits ; fournit le SSO (`docs/etic-members/AUTHENTICATION.md`) et l'API annuaire (`docs/etic-members/DIRECTORY_API.md`) |
| SSO | Authentification unique portée par ETIC Members |
| JSONB | Type PostgreSQL de stockage JSON binaire, indexable |
| Socle | Lot 1 : fondations techniques et fonctionnelles d'ETIC Docs |
| LiveConsent | Prestataire de signature électronique retenu pour le Lot 2 |
| Pennylane | Outil de comptabilité et de facturation ; génère les factures, hors ETIC Docs |
