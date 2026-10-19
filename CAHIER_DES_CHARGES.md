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
> | Intégrations externes (HubSpot, Google Drive, Anthropic, LiveConsent, ETIC Members) | `INTEGRATIONS.md` |
> | Variables d'environnement | `.env.example` (commenté) |
> | Installation, développement, déploiement | `README.md` |
>
> **Règle de maintenance** : quand une règle métier change, ce document est mis à jour ; quand seul
> un détail d'implémentation change, seuls les documents vivants bougent. La numérotation des
> sections est **stable** — le code la référence (`cahier §X.Y`) : une section nouvelle prend un
> numéro libre, jamais celui d'une section existante.

### 1.1 Conventions du cahier

- Les choix arbitrés sont notés « **Décision** : … », suivis d'une justification courte.
- Les points ouverts sont notés « **À trancher** » là où ils apparaissent et consolidés en §15. Aucune information manquante n'est supposée.
- Les exigences portent un identifiant stable (`AUTH-01`, `HUB-03`, …), référençable par le code et les tests. Chaque exigence des Lots 1 et 2 est testable et assortie d'un **critère d'acceptation** (*CA*).
- Une exigence amendée garde son identifiant ; l'amendement est daté quand il change une règle déjà livrée.
- Les éléments du Lot 3 sont marqués « **Hors périmètre Lot 2 — contrainte d'extensibilité** » : ils décrivent ce que les Lots 1 et 2 doivent **permettre**, jamais leurs interfaces ni leurs workflows détaillés.
- Les termes métier sont définis au glossaire (§16).
 
## 2. Contexte et objectifs

### 2.1 Contexte

ETIC est une **Junior-Entreprise** (association) de l'INSA. Son activité — la réalisation d'études par des étudiants pour des clients — produit, pour chaque étude, un ensemble de documents : documents commerciaux et contractuels (**proposition commerciale PC**, **accord de confidentialité NDA**, **convention d'étude CE**, **convention cadre CC**, **bons de commande BC** et leurs **avenants**), documents intervenants (**récapitulatif de mission RM** et ses **avenants**) et documents de trésorerie (**factures d'acompte FA**, **intermédiaires FI**, **de solde FS**).

L'écosystème dans lequel s'insère ETIC Docs :

- **HubSpot** est le CRM de l'association : chaque étude correspond à une **transaction** HubSpot, à laquelle sont associés des contacts (rôles définis en §5.2) et une entreprise. L'abonnement est **HubSpot Pro**.
- **Pennylane** opère la comptabilité et la **génération des factures**, avec sa propre extension HubSpot.
- **ETIC Members** (backend FastAPI, admin React, PostgreSQL) est l'application de gestion des membres : elle fournit le **SSO** et une **API annuaire**, dont les contrats sont documentés dans `docs/etic-members/AUTHENTICATION.md` et `docs/etic-members/DIRECTORY_API.md`. ETIC Members est l'unique source de vérité des identités et des droits. L'architecture de l'application ETIC Members est décrite dans `docs/etic-members/ARCHITECTURE_REFERENCE.md`.
- **Claude** (API Anthropic) analyse, à partir du Lot 2, le **phasage technique** d'une étude pour en extraire les phases, les livrables et la répartition des intervenants (§5.6).

ETIC Docs réutilise la stack et le VPS d'ETIC Members (§10) afin que les conventions soient identiques sur les deux projets.

### 2.2 Objectifs d'ETIC Docs

ETIC Docs centralise la gestion, la génération et la signature de tous les documents d'études :

1. **Référencer et stocker** tous les documents d'une étude (générés ou importés), avec un point d'accès unique : interface d'administration web et carte HubSpot.
2. **Structurer le suivi des études** dans un **JSON d'étude** validé et versionné, alimenté sans saisie depuis HubSpot et le phasage technique, et corrigeable par un administrateur, servant de source de vérité de suivi (§5.4).
3. **Outiller le poste de travail HubSpot** : une carte sur la fiche Transaction donne accès aux documents et aux actions (§7).
4. **Générer les documents d'étude et les documents intervenants** pré-remplis à partir de templates maintenus par l'association (Lot 2, §5.5).
5. **Préparer le Lot 3** — signature électronique, trésorerie, automatisations, recherche vectorielle : les Lots 1 et 2 posent les systèmes et l'accès aux bonnes informations qui les rendront possibles (§3.4).

### 2.3 Usage du document

ETIC Docs est développé principalement par des **agents IA**. Ce cahier est la **source de vérité** du projet : il est rédigé pour être lu et référencé par des agents autant que par des humains — précis, non ambigu, numérotation stable, aucune information implicite. Les identifiants d'exigences et la numérotation `§X.Y` sont référencés depuis le code et les tests.
 
## 3. Périmètre

### 3.1 Lot 1 — Socle (livré)

Le Lot 1 livre les fondations suivantes :

1. **Squelette applicatif** : backend FastAPI et admin React, déployés sur le VPS (§10).
2. **Authentification et droits** : SSO ETIC Members, droits `eticdocs.read` / `eticdocs.write` / `eticdocs.manage`, identité HubSpot signée, liage de compte (§4).
3. **Connecteurs externes** : HubSpot (app privée), Google Drive (compte de service), ETIC Members (SSO + annuaire) (§6).
4. **Modèle de données** : études, documents et statuts, référentiel des types de documents et balises, JSON d'étude en JSONB versionné, liaisons de comptes, journal d'audit (§5, §9).
5. **Carte HubSpot** en lecture + actions de base (§7).
6. **Interface d'administration** : explorateur de documents, import manuel, configuration des types, paramètres, JSON d'étude (§8).
7. **Stockage et référencement des documents** : Drive partagé « ETIC Docs » + métadonnées PostgreSQL (§6.3, §9).
8. **Exigences transverses** : sécurité, audit, RGPD, sauvegardes, résilience, observabilité (§11).

Le socle ne génère ni ne signe aucun document : il met en place **les systèmes et l'accès aux bonnes informations** qui rendent le Lot 2 possible.

### 3.2 Lot 2 — Documents d'étude, documents intervenants et génération (livré, sauf génération composée)

**Décision** (2026-09-18) : le Lot 2 est centré sur la **production documentaire** : documents d'étude et documents intervenants, et leur **génération pré-remplie**. *Justification : c'est le besoin quotidien des chargés d'affaires ; la signature, la trésorerie et les automatisations supposent une production documentaire fiable et passent au Lot 3.*

Le Lot 2 couvre :

1. **JSON d'étude sans saisie manuelle** : blocs issus de HubSpot et blocs issus du **phasage technique** analysé par IA ; édition libre conservée dans l'admin pour les corrections rapides (§5.4, §5.6).
2. **Analyse du phasage technique** par Claude : dépôt du PDF, extraction structurée, signalement des manques, contrôle de cohérence avec HubSpot, aperçu et confirmation (§5.6).
3. **Documents intervenants** : documents rattachés à un intervenant de l'étude, rangés par intervenant sur le Drive, affichés par intervenant sur la carte (§5.3, §6.3, §7.3).
4. **Génération pré-remplie** des documents d'étude (PC, NDA, CE, CC, BC, avenants) et des documents intervenants (RM, avenants) : copie de template Google Docs/Slides, remplacement de balises, export PDF à la demande (§5.5).
5. **Paramètres** : pourcentages par défaut de frais de gestion et d'éco-participation, clé API et modèle Claude (§8.4).
6. **Import** avec choix obligatoire du statut (§8.2).
7. **Synchronisation à l'action** : le JSON est resynchronisé avant chaque action ETIC Docs et sur demande, jamais automatiquement (MET-10).
8. **Génération composée** (§5.7), ajoutée le 2026-10-19 et **à livrer** :
   - un catalogue de rendus génériques produit des tableaux, cartes, diapositives, échéanciers et blocs conditionnels de taille variable ;
   - le sommaire se calcule ;
   - les phases peuvent être offertes ou optionnelles, et les livrables sont rattachés à leur phase ;
   - des fenêtres de correction et d'acompte s'ouvrent à la génération ;
   - les contacts ETIC sont lus dans l'annuaire.

   Elle suppose les **types de référence** (MET-04 amendée, §15.19 — livrés) et le PVFR désignant son livrable (MET-20, à livrer). Les points 1 à 7 sont livrés.

Au Lot 2, les statuts des documents restent **changés à la main**, depuis l'admin, par un titulaire de `eticdocs.manage` (DATA-03).

### 3.3 Hors périmètre (tous lots)

- **Génération de factures et comptabilité.** **Décision** : la comptabilité et la génération des factures sont gérées par **Pennylane**, qui dispose de sa propre extension HubSpot. **ETIC Docs ne génère aucune facture.** *Justification : éviter toute duplication d'un outil comptable déjà en place et certifié.* La « gestion trésorerie » d'ETIC Docs se limite au référencement et à la visualisation des documents de trésorerie associés à l'étude (§6.5, §7.2). Le rôle « payeur » et la typologie FA/FI/FS sont néanmoins modélisés pour les usages futurs (envoi de documents au bon contact).
- **Gestion des identités, des membres et des droits** : portée par ETIC Members, unique source de vérité (§4).
- **Gestion des devis** : native dans HubSpot ; ETIC Docs ne les gère pas (le Lot 3 pourra s'y appuyer, §7.4).

### 3.4 Lot 3 — Hors périmètre Lot 2

Le Lot 3, à cadrer ultérieurement, couvrira :

- l'**envoi en signature** via LiveConsent (§6.4) et l'**automatisation du statut des documents** : les transitions `brouillon` → `envoyé` → `signé` suivent la signature, sans changement manuel dans le flux courant (DATA-03, INT-06) ;
- la **trésorerie** : formulaires de la carte, dont les demandes liées à la trésorerie s'appuyant sur les devis HubSpot existants (§7.4) ;
- la **création automatique** d'une étude à la détection d'une transaction (§5.1.1) ;
- la **synchronisation automatique**, complète ou partielle, du JSON avec HubSpot à plus grande échelle (§5.4.4) ;
- la **recherche vectorielle** sur les études, alimentée par l'export en masse (§5.4.6) ;
- le **choix du fournisseur d'IA** : prise en charge d'OpenAI en plus de Claude (§6.6).

Le présent cahier ne spécifie **ni les interfaces ni les workflows** du Lot 3. Il n'en retient que les **contraintes structurantes** imposées aux Lots 1 et 2, marquées « **Hors périmètre Lot 2 — contrainte d'extensibilité** » (§5.4.6, §6.4, §6.6, §7.4).
 
## 4. Acteurs, authentification et droits

### 4.1 Acteurs

| Acteur | Description | Canal d'accès |
|---|---|---|
| Membre ETIC | Membre de l'association disposant d'un compte ETIC Members ; consulte et agit selon ses droits | Carte HubSpot ; admin web limitée à sa page de profil (AUTH-08) |
| Administrateur ETIC Docs | Membre titulaire du droit `eticdocs.manage` (DSI) : administre ETIC Docs | Carte HubSpot, admin web |
| Utilisateur ETIC Docs | Membre titulaire du droit `eticdocs.write` (chargés et responsables commerciaux) : agit sur les études depuis la carte | Carte HubSpot ; page de dépôt du phasage (AUTH-09) ; admin web limitée à sa page de profil (AUTH-08) |
| Lecteur | Membre titulaire du droit `eticdocs.read` | Carte HubSpot ; admin web limitée à sa page de profil (AUTH-08) |
| Systèmes externes | HubSpot, ETIC Members, Google Drive, Anthropic (Lot 3 : LiveConsent, OpenAI) | API |

### 4.2 Authentification de l'admin web

**Décision** : l'admin web (`docs.etic-insa.com`) s'authentifie exclusivement via le **SSO ETIC Members**, conformément à `docs/etic-members/AUTHENTICATION.md`. **ETIC Members reste l'unique source de vérité des identités et des droits.** *Justification : une seule gestion de comptes pour toute l'association ; conventions identiques entre les projets.*

Le cahier ne décrit pas le protocole SSO : le contrat de référence est `docs/etic-members/AUTHENTICATION.md` ; les modalités d'appel sont tenues à jour dans `INTEGRATIONS.md`.

- **AUTH-01** — Aucun contenu ni endpoint métier n'est accessible sans session SSO valide, à la seule exception de la page de dépôt du phasage, protégée par son lien signé (AUTH-09). *CA : un utilisateur non authentifié est redirigé vers le SSO ; tout appel API sans session valide reçoit 401.*
- **AUTH-02** — Trois droits applicatifs **cumulatifs**, déclarés et attribués dans ETIC Members : **`eticdocs.read`** (lecture seule, depuis la carte HubSpot), **`eticdocs.write`** (`read` + actions d'écriture de la carte HubSpot, dont la génération de documents et l'analyse du phasage) et **`eticdocs.manage`** (`write` + administration : accès à l'admin web et à toutes ses actions). Un titulaire de `manage` détient donc `write` et `read`, un titulaire de `write` détient `read`, sans attribution séparée. *CA : un utilisateur `read` reçoit 403 sur toute action d'écriture ; un utilisateur `write` exécute les actions d'écriture de la carte et reçoit 403 sur toute route de l'admin ; un utilisateur `manage` peut exécuter toutes les actions ; un utilisateur sans droit ETIC Docs n'accède à aucune donnée.*

**Décision** : l'admin web est **réservée au droit `eticdocs.manage`**. Un membre authentifié qui ne le détient pas n'y dispose que d'une page de profil ; il consulte les études — et, avec `eticdocs.write`, agit sur elles — depuis la carte HubSpot (AUTH-06). *Justification : l'admin est l'outil de configuration et de pilotage, la carte celui du travail quotidien sur une transaction ; renoncer à une variante lecture seule de chaque écran allège l'admin.*

- **AUTH-08** — Seul un titulaire de `eticdocs.manage` accède aux écrans et aux données de l'admin web. Tout autre membre authentifié (`eticdocs.read`, `eticdocs.write` ou aucun droit ETIC Docs) voit une page de profil — identité, droits ETIC Docs, déconnexion — et aucune navigation. La page de dépôt du phasage (AUTH-09) n'est pas un écran de l'admin : elle reste ouverte au titulaire du lien. *CA : un utilisateur `read` ou `write` connecté à l'admin, quelle que soit l'URL demandée, voit la page de profil ; tout appel à une route de données de l'admin avec sa session reçoit 403 ; le profil de session et la déconnexion restent accessibles.*

### 4.3 Identité sur la carte HubSpot

**Décision** : les appels de la carte vers le backend passent par **`hubspot.fetch()`** — requêtes **signées par HubSpot**, **signature vérifiée côté backend**. *Justification : identité HubSpot fiable sans session propre dans l'extension.*

- **AUTH-03** — Toute requête issue de la carte dont la signature HubSpot est absente ou invalide est rejetée (401) avant tout traitement métier. *CA : test automatisé — signature altérée → 401 ; signature valide → traitement normal.*
- **AUTH-04** — **Rapprochement automatique par identifiant HubSpot** : à la première requête d'un utilisateur HubSpot inconnu, le backend recherche un compte ETIC Members dont la fiche porte ce `hubspot_id` (inscrit par ETIC Docs au terme d'un liage SSO, ou par un administrateur d'ETIC Members) ; s'il existe, l'association `hubspot_user_id ↔ membre` est créée et persistée sans action de l'utilisateur. **L'email n'est jamais un critère de liaison silencieuse** : signé par HubSpot, il ne prouve pas que l'utilisateur possède la boîte — un administrateur du portail peut créer un utilisateur à l'adresse d'un membre. Un utilisateur que seul l'email désignerait passe par le liage explicite (AUTH-05). *CA : sur un jeu de test avec `hubspot_id` concordant, l'association est créée dès la première requête, sans interaction ; avec un email concordant seul, aucune association n'est créée et la carte reçoit `account_link_required` avec le lien de liage.*
- **AUTH-05** — **Liage de compte unique** : si aucun compte ne correspond par `hubspot_id` (AUTH-04), la carte propose une popup SSO ETIC Members ; après authentification réussie, l'association `hubspot_user_id ↔ membre` est persistée. Aucune ressaisie manuelle en masse d'identifiants HubSpot n'est requise ; aucun re-liage n'est demandé aux requêtes suivantes. *CA : après un liage réussi, les requêtes suivantes du même `hubspot_user_id` sont attribuées au membre sans nouvelle interaction.*
- **AUTH-06** — Les droits appliqués aux requêtes de la carte sont ceux du compte ETIC Members associé (AUTH-02). *CA : un utilisateur HubSpot lié à un compte `read` ne peut déclencher aucune action d'écriture (403) ; l'UI de la carte masque ces actions ; un utilisateur lié à un compte `write` crée l'étude, la resynchronise, dépose et applique un phasage et génère des documents depuis la carte.*
- **Tranché** (§15.4, 2026-09-18) — un utilisateur HubSpot sans compte ETIC Members qui refuse ou échoue le liage voit une **carte bloquée** : message explicite et bouton pour relancer le liage ; aucune donnée d'étude n'est affichée.

### 4.4 Annuaire ETIC Members

- **AUTH-07** — Le backend interroge l'**API annuaire ETIC Members** (`docs/etic-members/DIRECTORY_API.md`) pour récupérer des informations générales sur l'association, notamment l'identité du **président**, du **secrétaire général** et du **trésorier** en poste. Ces informations alimentent le contexte d'étude agrégé (GEN-01) et donc la génération des documents (§5.5). *CA : un service interne restitue ces trois identités depuis l'annuaire ; l'indisponibilité de l'annuaire est gérée conformément à NFR-06.*

Le cahier n'invente aucun détail de cette API : le contrat de référence est `docs/etic-members/DIRECTORY_API.md`.

### 4.5 Page de dépôt du phasage

**Décision** (2026-09-18) : le PDF du phasage technique se dépose sur une **page de `docs.etic-insa.com`** ouverte depuis la carte, et non par `hubspot.fetch()`. *Justification : `hubspot.fetch()` limite chaque requête à 1 Mo, taille qu'un phasage dépasse couramment ; le mécanisme reprend celui, éprouvé, de la popup de liage (AUTH-05).*

- **AUTH-09** — La carte obtient du backend, par une requête signée (AUTH-03) d'un utilisateur `eticdocs.write`, un **lien de dépôt** propre à une étude : **signé, à usage unique, de courte durée**, rattaché au membre qui l'a demandé. La page de dépôt n'accepte qu'un dépôt de phasage pour cette étude, au nom de ce membre ; elle ne donne accès à aucune autre donnée ni action. *CA : un lien expiré, déjà utilisé, altéré ou présenté pour une autre étude est refusé (401) ; le dépôt est journalisé au nom du membre qui a demandé le lien ; un utilisateur `read` n'obtient pas de lien (403).*
 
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

**Déclenchement et droits.** Une étude est créée **depuis la carte HubSpot** (état vide de HUB-06) par un utilisateur `eticdocs.write`, ou **depuis l'admin** par un utilisateur `eticdocs.manage`. La création automatique à la détection d'une transaction relève du **Lot 3** (§3.4). Aucune reprise en masse de l'existant : les études en cours sont créées à l'unité, à la demande.

**Création d'un BC.** ETIC Docs cherche dans HubSpot la transaction de la CC : nom commençant par `NNNN - ` et `type_de_contrat = CC`. Si l'étude CC n'existe pas encore dans ETIC Docs, elle est **créée automatiquement** dans la même opération. Aucune transaction CC trouvée, ou plusieurs : **erreur explicite**, rien n'est créé.

**Initialisation.** La création déclenche une **resynchronisation immédiate** : le JSON d'étude naît avec ses blocs issus de HubSpot et sa fraîcheur ; les blocs issus du phasage restent vides jusqu'à la première analyse appliquée (§5.6). Le dossier Drive n'est créé qu'au **premier dépôt** d'un fichier (import, phasage ou génération). Le JSON est resynchronisé à la **création**, à **chaque import de document**, **avant chaque action ETIC Docs** (MET-10) et par le bouton « Rafraîchir la synchro ». **L'import suit MET-10 comme toute autre action** (2026-09-24) : HubSpot indisponible, ou étude incohérente avec sa transaction, et l'import est **refusé** avec une erreur explicite nommant la cause, sans rien déposer sur le Drive. *Une exception était prévue pour l'import — il était « maintenu », la resynchronisation sautée —, au motif que le dossier Drive était désigné par l'identifiant en base, que rien ne modifie. Ce motif est faux depuis les documents intervenants : leur dossier est nommé « Prénom Nom », lu dans HubSpot et jamais stocké (MET-18). Sans le CRM, il n'y a pas de dossier où déposer. Une règle unique vaut mieux qu'une exception dont la justification ne tient plus.*

**Refus et journalisation.** Une création refusée pour nom non conforme (MET-14) est tracée par un **log applicatif structuré** — le journal d'audit reste réservé aux actions qui ont eu lieu. Une création réussie est journalisée (NFR-04), y compris celle d'une CC créée automatiquement.

**Incohérences.** Sont des incohérences : deux transactions désignant le **même identifiant** (la seconde création est refusée), une transaction **renommée** dont l'identifiant ne correspond plus à son étude (MET-15), un `type_de_contrat` **devenu contradictoire** avec le nom, une transaction **introuvable** — supprimée ou fusionnée dans HubSpot sans qu'aucune autre ne reprenne l'identifiant de son étude (2026-09-21) —, et — depuis le 2026-09-18 — un **JSON d'étude corrigé par un administrateur** qui s'écarte de HubSpot ou des contrôles de cohérence du phasage (MET-17). Elles sont :
- **listées dans un écran de l'admin** ;
- **signalées sur la carte** par un bandeau d'erreur, tant qu'elles persistent — la consultation reste possible, les actions d'écriture sont désactivées, et l'utilisateur est invité à corriger la transaction dans HubSpot ;
- **levées automatiquement** dès que la cause disparaît (vérification à la synchronisation et à l'ouverture de la carte), chaque levée étant journalisée.

**Transaction introuvable** (2026-09-21). Une transaction supprimée n'a plus de carte : son étude ne serait plus jamais relue et resterait « fantôme ». Elle est détectée à la resynchronisation (qui est alors refusée, comme l'import qui la déclenche) et par l'action **« Vérifier les transactions »** de l'écran des incohérences (`eticdocs.manage`), qui relit la transaction de **chaque** étude — lecture groupée, puis confirmation à l'unité de chaque absente ; une lecture qui n'aboutit pas ne lève ni n'ouvre rien. Elle est levée quand la transaction revient (restaurée depuis la corbeille HubSpot) ou quand l'étude est rattachée à une autre transaction. L'étude n'est **jamais supprimée automatiquement** : seul un administrateur peut la supprimer (ci-dessous).

**Suppression d'une étude** (2026-10-05). Un utilisateur `eticdocs.manage` peut supprimer une étude d'ETIC Docs depuis sa vue dans l'admin, après confirmation. Disparaissent l'étude, son JSON, ses analyses de phasage et ses incohérences, ainsi que les **références** de ses documents — une étude qui en référence demande une seconde confirmation qui en annonce le nombre. Ne sont touchés ni la transaction HubSpot (l'étude peut être recréée depuis la carte), ni le journal d'audit, qui consigne la suppression. Au choix de l'administrateur (2026-10-06, case décochée par défaut), le **dossier Drive** de l'étude part à la **corbeille** avec tout son contenu — documents, PDF, dossiers des intervenants — récupérable 30 jours ; sinon il reste en place. La corbeille a lieu après les refus et avant la suppression en base : un Drive indisponible fait échouer la suppression sans rien supprimer. Une convention cadre qui encadre encore des bons de commande n'est jamais supprimée : ses BC doivent l'être d'abord.

**L'étude suit HubSpot quand HubSpot est juste** (2026-09-15). HubSpot est souvent mal renseigné à la création ; une fois la transaction corrigée, l'incohérence qui en résulte ne se lèverait qu'en rendant la transaction fausse à nouveau. La carte propose donc, sous le bandeau, une **correction** ouverte à tout utilisateur `eticdocs.write` — jamais automatique, toujours dans le sens de HubSpot :
- **aligner l'étude** sur sa transaction : identifiant, type de contrat et convention cadre d'un BC sont **redérivés** du nom et du type actuels, par la même règle qu'à la création. Couvre le type corrigé (CE ↔ CC), le numéro corrigé, et l'étude qui était en réalité un bon de commande (ou l'inverse) — la convention cadre est alors retrouvée, ou créée depuis HubSpot comme à la création d'un BC ;
- **rattacher l'étude** à la transaction affichée, quand celle qui la portait **ne la désigne plus** (supprimée, fusionnée ou renommée) et que la transaction affichée en revendique l'identifiant.

Refus, sans rien modifier : nom ou type de transaction non conformes (c'est HubSpot qui est faux) ; identifiant cible déjà porté par une autre étude ; convention cadre qui encadre des bons de commande (leurs identifiants dérivent du sien) ; rattachement tant que l'autre transaction désigne toujours l'étude. Une correction resynchronise l'étude, **renomme son dossier Drive** s'il existe (`4117 - CE` → `4118 - CC`), lève les incohérences et est journalisée (`etude.alignement_hubspot`, `etude.rattachement`). Les documents restent rattachés : ils sont désignés par leur identifiant Drive, pas par leur chemin.

**Aucune renumérotation automatique.** La resynchronisation refuse toujours une étude incohérente (MET-15) : seule une correction explicite, depuis la carte, modifie l'identifiant, le type ou la transaction d'une étude, et uniquement pour reprendre ce que porte HubSpot. Cela précise MET-15 : la « correction relevant d'une action d'administration » est une action dans HubSpot, ou cette correction explicite — ouverte à `eticdocs.write`, car c'est à qui suit l'étude de constater que HubSpot est désormais juste.

### 5.2 Libellés d'associations HubSpot (contacts ↔ transaction)

Les rôles des contacts d'une étude sont portés par les **libellés d'association** HubSpot entre le contact et la transaction :

| Rôle métier | Libellé affiché | Nom interne HubSpot | Usage |
|---|---|---|---|
| Client | « Client.e » | `signataire` ⚠️ (nom interne trompeur) | Contact client de l'étude ; destinataire de la proposition commerciale |
| Intervenant | « Intervenant.e » | `intervenant` | Étudiant réalisant l'étude ; sujet des documents intervenants (RM, avenants au RM) |
| Signataire des documents légaux | « Signataire » | `signataire_decideur` | Destinataire des documents contractuels : NDA, convention d'étude (CE), convention cadre (CC), bons de commande (BC) et leurs avenants |
| Payeur | « payeur » | `payeur` | Destinataire des factures : acompte (FA), intermédiaire (FI), solde (FS) — factures générées par Pennylane, hors ETIC Docs |

⚠️ **Avertissement — noms internes trompeurs** : le rôle métier « Client » porte le nom interne `signataire`, tandis que le rôle « Signataire des documents légaux » porte le nom interne `signataire_decideur`. Toute confusion enverrait des documents contractuels au mauvais contact.

- **MET-03** — Le mapping rôle métier ↔ libellé d'association HubSpot est défini **en un unique endroit du code**, conforme au tableau ci-dessus ; toute résolution de contact par rôle passe par ce mapping. L'API HubSpot ne sert que le **libellé affiché** : c'est lui que le mapping compare, tel quel, le nom interne ne figurant au tableau que parce que les paramètres de HubSpot le montrent (précisé le 2026-10-14). *CA : tests unitaires du mapping ; aucun usage direct des noms internes hors de ce module (vérifiable par recherche dans le code).*

### 5.3 Nomenclature des documents

- **Documents d'étude** — rattachés à l'étude :
  - **commerciaux** — destinataire par défaut : rôle « Client » (`signataire`) : **PC** (proposition commerciale) ;
  - **contractuels** — destinataire par défaut : rôle « Signataire » (`signataire_decideur`) : **NDA** (accord de confidentialité), **CE** (convention d'étude), **CC** (convention cadre), **BC** (bon de commande), **AV** (avenant à une CE ou à un BC ; remplacé le 2026-10-19 par un avenant par document d'origine, AVCE, AVCC et AVBC, et par les ruptures CER et BCR, MET-04 amendée), **PVFR** (procès-verbal de fin de recette d'un livrable, qu'il désigne : MET-20) et **PVF** (procès-verbal de fin d'étude) — ces deux derniers ajoutés le 2026-10-19 (MET-04 amendée).
- **Documents intervenants** — rattachés à l'étude **et** à un intervenant de l'étude ; destinataire par défaut : rôle « Intervenant » (`intervenant`), la personne concernée : **RM** (récapitulatif de mission), **ARM** (avenant au récapitulatif de mission) et, depuis le 2026-10-19, **RMR** (avenant de rupture du récapitulatif de mission). Sous un BC, le RM et ses avenants ont leur propre template (MET-04 amendée, template selon le contrat).
- **Documents de trésorerie** — destinataire par défaut : rôle « payeur » (`payeur`) : **FA** (facture d'acompte), **FI** (facture intermédiaire), **FS** (facture de solde). Ces factures sont générées par Pennylane, hors ETIC Docs (§3.3) ; ETIC Docs les référence et les visualise seulement. Elles n'ont pas de type de référence : leurs types se créent comme types libres (MET-04 amendée).
- Le **phasage technique** n'est **pas un document d'étude** (§15.11) : rédigé par les intervenants et donné à ETIC Docs pour compléter les informations de l'étude, il est déposé pour analyse (§5.6), rangé dans le dossier Drive de l'étude et désigné par son analyse ; il n'a pas de type au référentiel et n'est jamais généré.

**Avenants** (décision du 2026-10-05, §15.14) : un avenant se rattache **toujours au document d'origine** qu'il complète, jamais à un autre avenant ; les avenants d'un même document se numérotent dans l'ordre de leur création (AV1, AV2…). Seul un document **signé** peut recevoir un avenant, et seulement si un type d'avenant est prévu pour son type. Les liens entre types sont configurables dans l'admin, depuis le type d'avenant comme depuis le type qu'il complète, qui doit être déclaré comme **recevant des avenants** — un type qui en reçoit n'est l'avenant d'aucun autre (précision du 2026-10-06, §15.15) ; liens de départ : AV → CE, CC, BC ; ARM → RM (remplacés le 2026-10-19 par ceux des types de référence, MET-04 amendée : AVCE et CER → CE, AVCC → CC, AVBC et BCR → BC, ARM et RMR → RM). Un avenant **importé** se rattache, comme un avenant généré, à un document signé de la même étude. Un ARM reprend l'intervenant de son RM. Les avenants référencés avant cette décision restent sans document d'origine. Un avenant peut citer la **date de signature** de son document d'origine, présumée jusqu'au Lot 3 (§15.16).

Précision (2026-09-18) : l'**accord de confidentialité (NDA)** est un document **entre ETIC et le client**, par lequel ETIC et tous ses membres s'engagent à respecter la confidentialité ; ce n'est pas un document intervenant.

- **MET-04** — Les types de documents forment un **référentiel configurable** (§8.3), organisé en **familles** : `commercial`, `contractuel`, `intervenant`, `tresorerie`, `autre`. Le référentiel est **entièrement administré** : aucun type n'est créé d'office, et aucun traitement n'attend l'existence d'un type particulier — le type de contrat d'une étude (CE, CC, BC, §5.1.1) n'est pas un type de document (décision §15.13). *CA : une base neuve démarre sans type de document ; un type créé dans l'admin y est visible dans sa famille.*

  **Amendement** (2026-10-19, §15.13 révisée et §15.19 ; livré, sauf le livrable que désigne le PVFR, MET-20 ; préalable à la génération composée §5.7) : la base démarre avec des **types de référence**, un par **nature** de document d'étude du cadre légal des Junior-Entreprises, avec leurs liens d'avenant de départ (§5.3). Il y a quinze natures :

  | Nature | Libellé par défaut | Famille | Cible | Avenant de |
  |---|---|---|---|---|
  | PC | Proposition commerciale | commercial | — | — |
  | NDA | Accord de confidentialité | contractuel | — | — |
  | CE | Convention d'étude | contractuel | — | — (reçoit des avenants) |
  | CC | Convention cadre | contractuel | — | — (reçoit des avenants) |
  | BC | Bon de commande | contractuel | — | — (reçoit des avenants) |
  | AVCE | Avenant à la convention d'étude | contractuel | — | CE |
  | AVCC | Avenant à la convention cadre | contractuel | — | CC |
  | AVBC | Avenant au bon de commande | contractuel | — | BC |
  | CER | Avenant de rupture de la convention d'étude | contractuel | — | CE |
  | BCR | Bon de commande de rupture | contractuel | — | BC |
  | PVFR | Procès-verbal de fin de recette | contractuel | livrable | — |
  | PVF | Procès-verbal de fin d'étude | contractuel | — | — |
  | RM | Récapitulatif de mission | intervenant | intervenant | — (reçoit des avenants) |
  | ARM | Avenant au récapitulatif de mission | intervenant | intervenant | RM |
  | RMR | Avenant de rupture du récapitulatif de mission | intervenant | intervenant | RM |

  Chaque avenant a sa nature propre, parce que chaque document d'origine a son propre template d'avenant (précision de Lino du 2026-10-19). Une rupture est un avenant de son document d'origine : elle se numérote parmi ses avenants.
  - **Nature** : elle fixe le code, la **famille** et la **cible** du type. La cible est ce que le document désigne en plus de l'étude : rien, un intervenant (RM, ARM ; MET-16) ou un livrable (PVFR ; MET-20). Ce code, cette famille et cette cible ne se modifient pas. Un type de référence s'archive, mais ne se supprime pas. Un type de référence manquant est recréé au démarrage.
  - **Ce que l'admin règle** : le libellé, le rôle destinataire (MET-05), le template, les balises et les liens d'avenant.
  - **Template selon le contrat** : un type, de référence ou libre, peut porter, en plus de son template, un **template propre à un type de contrat d'étude** (CE, CC ou BC, §5.1.1). Exemple : le RM d'une étude sous BC et son avenant ont leur propre template. À la génération, le template du type de contrat de l'étude est retenu s'il existe, sinon le template du type. Le commercial n'a rien à choisir. Les balises du type valent pour tous ses templates, et l'écran les confronte à chacun (ADM-03). Le type de contrat reste distinct des types de document : il ne fait que choisir le template.
  - **Types libres** : l'admin en crée toujours, sans comportement propre. Leur famille décide de leur cible, comme avant : un type de la famille `intervenant` désigne un intervenant, un type d'une autre famille ne désigne rien. Le code d'une nature est refusé à un type libre.
  - **Factures** : les factures FA, FI et FS ne sont pas des types de référence. Pennylane les produit hors d'ETIC Docs (§3.3), et elles n'appellent aucun comportement propre. Un type de la famille `tresorerie` se crée comme type libre.
  - **Comportements** : les comportements propres à un document s'attachent à sa nature, et non plus à sa famille : acompte de la CE et du BC, fenêtres de correction, livrable désigné du PVFR (§5.7).
  - **Mise en place** : au déploiement, la base est remise à zéro, sauf les paramètres (§15.19). Les types de référence sont semés sur la base vide.

  Le type de contrat d'une étude reste distinct des types de document. *CA : une base neuve démarre avec les quinze types de référence et leurs liens (AVCE et CER → CE, AVCC → CC, AVBC et BCR → BC, ARM et RMR → RM) ; leur suppression et la modification de leur code ou de leur famille sont refusées ; un type libre se crée et se supprime comme avant, et le code « PC » lui est refusé ; un PVFR exige un livrable, un RM un intervenant ; un type libre de la famille `intervenant` exige un intervenant ; un RM généré sur une étude sous BC part du template « BC » du type s'il en a un, sinon de son template ; une rupture de CE après un AVCE est l'avenant n° 2 de la CE.*
- **MET-05** — Chaque type de document porte un **rôle destinataire par défaut**, exprimé comme libellé d'association (§5.2). *CA : le rôle destinataire se choisit à la création d'un type, parmi les rôles métier, et reste modifiable dans l'admin.*
- **MET-16** — Un **document intervenant** désigne un intervenant de l'étude, par son identifiant de contact HubSpot, présent dans le bloc Personnes du JSON au moment de son import ou de sa génération. Un document dont le type n'a pas l'intervenant pour cible (MET-04) ne désigne aucun intervenant. *CA : import ou génération d'un RM sans intervenant, ou pour un contact qui n'est pas intervenant de l'étude → refus explicite ; un RM apparaît sous son intervenant dans la carte et dans l'admin.*
- **MET-20** — Un **document de livrable** (2026-10-19, non livré) désigne un livrable de l'étude par son **identifiant**. Aujourd'hui, seul le PVFR en est un : un PVFR certifie la recette d'un livrable.
  - **Identifiant** : chaque livrable du JSON (§5.4.1) en porte un. ETIC Docs l'attribue et ne l'affiche jamais. Il ne change ni quand le livrable est renommé, ni quand il est déplacé, que ce soit dans la fenêtre de correction (GEN-17) ou dans l'édition du JSON (MET-17).
  - **Nouvelle application d'un phasage** (PHA-06) : un livrable garde son identifiant si son nom est identique à celui d'un seul livrable de part et d'autre, sans tenir compte de la casse ni des espaces. Sinon, il en reçoit un nouveau : un nom reformulé ou deux livrables homonymes ne sont jamais rapprochés au hasard.
  - **Numéro** : le numéro du livrable (L1, L2…) est sa position dans la liste. C'est celui que cite le PVFR (PV/<identifiant d'étude>/FR<n>), lu à la génération. Il doit suivre la numérotation de la CE : réordonner les livrables après la signature de la CE modifie la CE elle-même, ce qui relève d'un avenant (§5.3).
  - **Désignation** : à l'import comme à la génération, le livrable se choisit parmi ceux du JSON. Les balises de livrable ne s'emploient que sur un type qui a le livrable pour cible.
  - **Livrable disparu** : un livrable désigné par un document peut disparaître du JSON. Cela arrive après une nouvelle application du phasage, une correction ou une édition.
    - Le document est alors **signalé** avec les incohérences de l'étude (MET-17), sous son nom.
    - Par exception à MET-10, ce signalement ne refuse que la régénération de ce document, et aucune autre action.
    - Il se lève quand le document désigne de nouveau un livrable du JSON, quand le document est supprimé, ou quand l'admin le rattache à un autre livrable.

  *CA : import ou génération d'un PVFR sans livrable, ou pour un livrable inconnu → refus explicite ; un PVFR généré pour L2 désigne toujours le même livrable après un renommage dans la fenêtre de correction ; le livrable d'un PVFR retiré du JSON → signalement qui nomme le PVFR, régénération de ce PVFR refusée, génération des autres documents possible ; rattaché par l'admin à un autre livrable → signalement levé ; un document d'une autre cible ne désigne aucun livrable.*

### 5.4 JSON d'étude

Chaque étude possède un **JSON d'étude** : document structuré, stocké en JSONB (§9), qui constitue la **source de vérité de suivi** de l'étude.

**Décision** (§15.5 tranchée, 2026-09-18) : **aucun champ du JSON n'est à saisir à la main** dans le flux courant ; un administrateur peut néanmoins le **corriger librement** (MET-17). Chaque bloc a une **provenance unique** :

| Provenance | Blocs | Mise à jour |
|---|---|---|
| **HubSpot** | identité de l'étude, transaction (montants ; frais calculés selon §5.4.4), dates, personnes | Resynchronisation (MET-09) |
| **Carte** (HUB-11, GEN-08) | frais de gestion et éco-participation fixés pour l'étude ; taux de rétribution de chaque intervenant | Enregistrement des frais ; confirmation de la fenêtre « Rétribution » |
| **Phasage technique** analysé par IA (§5.6) | synthèse, phases (avec leurs intervenants), livrables, éléments à fournir par le client | Application d'une analyse confirmée (PHA-06) ; et la fenêtre de correction à la génération (GEN-17, §5.7) |
| **Génération de la CE ou du BC** (GEN-18, à livrer) | acompte : activé ou non, pourcentage | Confirmation de la fenêtre d'acompte |
| **Calcul** | prix de phase, totaux, JEH par intervenant, dates des phases planifiées en semaines | À chaque écriture (MET-06) |

*Justification : HubSpot reste la source des données commerciales, et il fait foi : ses données se corrigent dans HubSpot ; le phasage technique, rédigé par l'intervenant, est la seule source fiable du contenu technique ; rien n'est ressaisi.* Seule exception (2026-10-05) : la répartition des JEH d'une phase entre plusieurs intervenants, qu'aucun phasage n'écrit, est saisie sur l'analyse (PHA-05) avant d'être appliquée avec elle. Une resynchronisation ne modifie **que** les blocs de provenance HubSpot ; une application de phasage ne modifie **que** les blocs de provenance phasage.

**Décision** (2026-09-18) : le JSON reste **librement modifiable par un administrateur** (`eticdocs.manage`), pour des corrections rapides — sa compétence est supposée. *Justification : une donnée fausse ne doit pas bloquer la production d'un document le temps de corriger la source.* Une correction vaut jusqu'à la prochaine écriture du bloc par sa provenance : une resynchronisation réécrit les blocs HubSpot, une application de phasage les blocs phasage, une confirmation de rétribution les taux de rétribution. **Précision** (2026-10-05) : la
justification ne vaut pas pour les blocs de provenance HubSpot. Toute action qui lit le JSON le
resynchronise d'abord (MET-10), si bien qu'une correction d'un bloc HubSpot est écrasée avant même
la génération du document : une donnée HubSpot fausse se corrige dans HubSpot. La correction libre
sert aux blocs phasage et aux taux de rétribution ; les champs calculés, eux, sont recalculés à
chaque écriture (MET-06). L'interface n'en dit rien (interface sobre).

#### 5.4.1 Contenu

| Bloc | Champs | Provenance |
|---|---|---|
| **Étude** | numéro, identifiant de transaction, type de contrat, titre | HubSpot |
| **Transaction** | montant, total signé sans frais, montant de frais de gestion, montant d'éco-participation (en euros) | HubSpot ; frais : carte, sinon HubSpot, sinon pourcentage par défaut des paramètres (§5.4.4) |
| **Frais fixés** | montant de frais de gestion, montant d'éco-participation fixés depuis la carte (en euros) | Carte (HUB-11) |
| **Dates** | date de signature, date de fin de l'étude | HubSpot |
| **Synthèse** | description courte de l'étude ; texte « objectifs de l'étude » ; texte « limites de l'étude » (ces deux textes cadrent le périmètre contractuel) | Phasage |
| **Phases** (liste) | numéro, titre, description, **offerte** et **optionnelle** (GEN-16, à livrer), nombre de JEH, prix unitaire du JEH, **prix de la phase (calculé** = nb JEH × prix unitaire du JEH**)**, **semaine de début et semaine de fin** (comptées depuis la signature), date de début, date de fin (**calculées** quand la phase est planifiée en semaines, §5.4.2), **intervenants de la phase** avec, pour chacun, son identifiant de contact HubSpot et **son nombre de JEH sur la phase** | Phasage ; prix du JEH et intervenants : analyse (PHA-04) ; dates : calcul |
| **Livrables** (liste — fournis au client) | nom, fonctionnalités, utilisation, ressources, format (champs texte) ; **phase de rattachement** (GEN-16, à livrer) ; **identifiant** attribué par ETIC Docs, jamais affiché (MET-20, à livrer) | Phasage |
| **Éléments à fournir par le client** (liste — prérequis client) | nom, fonctionnalités, utilisation, ressources, format (champs texte) | Phasage |
| **Totaux (calculés)** | prix total (somme des prix de phases), nombre total de JEH (somme des JEH des phases), **JEH par intervenant** (somme de ses JEH sur toutes les phases) | Calcul |
| **Personnes** | liste des intervenants et liste des clients, chacun avec son **identifiant de contact HubSpot** (permet des requêtes ultérieures) ; pour chaque intervenant, son **taux de rétribution** (pourcentage du prix du JEH facturé au client) | HubSpot ; rétribution : fenêtre « Rétribution » de la carte (GEN-08) |
| **Phasage** | identifiant de l'analyse appliquée, date d'application, fichier source | Phasage |
| **Métadonnées** | version du schéma, `synchronise_le` (date de la dernière synchronisation HubSpot ; bloc absent tant qu'aucune n'a eu lieu — amendée le 2026-10-06) | — |

Exemple **illustratif, non normatif** — le schéma normatif est le modèle Pydantic versionné :

```json
{
  "schema_version": 4,
  "etude": { "numero": "0421", "hubspot_deal_id": "…", "type_contrat": "CE", "titre": "…" },
  "synthese": { "description": "…", "objectifs": "…", "limites": "…" },
  "dates": { "signature": "2026-09-01", "fin_etude": "2026-12-15" },
  "transaction": { "montant": 1805.0, "total_signe_sans_frais": 1800.0,
                   "montant_frais_gestion": 0.0, "montant_eco_participation": 5.0 },
  "phases": [
    { "numero": 1, "titre": "…", "description": "…", "nb_jeh": 4,
      "prix_jeh": 400.0, "prix_phase": 1600.0,
      "semaine_debut": 1, "semaine_fin": 4,
      "date_debut": "2026-09-07", "date_fin": "2026-10-02",
      "intervenants": [ { "hubspot_contact_id": "…", "nb_jeh": 4 } ] }
  ],
  "livrables": [
    { "nom": "…", "fonctionnalites": "…", "utilisation": "…", "ressources": "…", "format": "…" }
  ],
  "elements_client": [
    { "nom": "…", "fonctionnalites": "…", "utilisation": "…", "ressources": "…", "format": "…" }
  ],
  "totaux": { "prix_total": 1600.0, "nb_jeh_total": 4,
              "jeh_par_intervenant": [ { "hubspot_contact_id": "…", "nb_jeh": 4 } ] },
  "personnes": {
    "intervenants": [ { "hubspot_contact_id": "…", "taux_retribution": 0.55 } ],
    "clients": [ { "hubspot_contact_id": "…" } ]
  },
  "phasage": { "analyse_id": "…", "applique_le": "2026-09-01T09:00:00Z", "fichier": "…" },
  "sync": { "synchronise_le": "2026-08-14T10:00:00Z" }
}
```

#### 5.4.2 Champs calculés

- **MET-06** — Les champs calculés (prix de phase, prix total, nombre total de JEH, JEH par intervenant) ne sont **jamais saisis à la main** : le backend les recalcule systématiquement à chaque écriture ; toute valeur fournie pour un champ calculé est ignorée et remplacée par le recalcul. *CA : après toute écriture, les champs calculés valent exactement les valeurs recalculées ; l'admin et la carte les présentent en lecture seule.*

  **Dates d'une phase planifiée en semaines** (amendé le 2026-10-05). Un phasage planifie ses phases en semaines comptées depuis la signature, date inconnue quand il est analysé et que la proposition commerciale est générée. Une phase qui porte sa semaine de début et sa semaine de fin a donc des dates **calculées** : la semaine 1 commence le **lundi qui suit la date de signature** (le jour même si la signature tombe un lundi) ; la phase commence le lundi de sa semaine de début et finit le **vendredi** de sa semaine de fin. Tant que la date de signature est inconnue, ces dates restent vides ; la resynchronisation qui apporte la signature (MET-09) les fait apparaître. Une phase sans semaines garde les dates écrites par le phasage ou par un administrateur. *CA : phase des semaines 2 à 3, signature le mercredi 2026-10-07 → du lundi 2026-10-19 au vendredi 2026-10-30 ; sans date de signature, dates vides et semaines conservées ; une resynchronisation qui apporte la signature remplit les dates sans toucher au reste des phases.*

#### 5.4.3 Schéma versionné et validation

- **MET-07** — Le JSON d'étude est validé à l'écriture par un **schéma Pydantic versionné** ; chaque document persisté porte sa version de schéma. Toute écriture non conforme est rejetée avec une erreur explicite. Le Lot 2 introduit la **version 2** (intervenants des phases, JEH par intervenant, taux de rétribution, bloc Phasage) ; les JSON en version 1 sont migrés **une fois**, par une migration de base, sans perte des blocs issus de HubSpot ; aucun code ne lit ensuite la version 1. *CA : tests de validation (champ manquant, type invalide → rejet explicite) ; la version de schéma figure dans chaque JSON persisté ; la migration de la version 1 à la version 2 est documentée et testée.*
- **MET-17** — **Édition libre par l'administrateur** : un utilisateur `eticdocs.manage` modifie librement tout bloc du JSON depuis l'admin (ADM-05). L'enregistrement est précédé d'une **simple confirmation**, sous la forme d'un élément d'interface léger, et non d'une fenêtre bloquante. Toute édition reste validée par le schéma (MET-07). Les champs calculés sont recalculés (MET-06). Chaque édition est journalisée. En dehors de l'admin, le JSON n'est écrit que par les quatre voies prévues : resynchronisation (MET-09), application d'une analyse de phasage (PHA-06), confirmation de la rétribution (GEN-08, HUB-12), fixation des frais (HUB-11).

  **Contrôle d'incohérence à la confirmation** (2026-09-18) : avant l'enregistrement, le backend vérifie si la modification **créerait une incohérence**. Deux cas sont contrôlés :
  - un champ de provenance HubSpot qui ne correspondrait plus à la transaction (identité, montants, dates, personnes) ;
  - un bloc de provenance phasage qui échouerait aux contrôles de PHA-04 : intervenant non associé à la transaction, total de JEH, répartition des JEH d'une phase entre ses intervenants, prix total.

  Les incohérences prévues sont **annoncées dans l'élément de confirmation**. L'administrateur **peut confirmer malgré tout**. La modification est alors enregistrée et chaque incohérence créée rejoint les **incohérences de l'étude** (§5.1.1) : elle est listée dans l'admin, signalée sur la carte, et levée automatiquement quand sa cause disparaît, par exemple quand une resynchronisation réécrit le bloc corrigé.

  *CA :*
  - *un administrateur corrige un livrable, confirme, et la correction est persistée et journalisée ;*
  - *sans confirmation, rien n'est enregistré ;*
  - *une édition invalide est rejetée avec un message explicite ;*
  - *un utilisateur `read` ou `write` reçoit 403 sur la route d'édition ;*
  - *un montant modifié à une valeur différente de la transaction est annoncé comme incohérence avant confirmation, puis, une fois la modification confirmée, figure dans la liste des incohérences de l'admin et sur la carte ;*
  - *une resynchronisation ultérieure réécrit les blocs HubSpot corrigés, et eux seuls, et lève l'incohérence.*

#### 5.4.4 Fraîcheur et synchronisation HubSpot

- **MET-08** — Chaque JSON synchronisé porte des **métadonnées de fraîcheur** : `synchronise_le`, date de la dernière synchronisation HubSpot. Seule une synchronisation les pose ; elles sont **absentes tant qu'aucune n'a eu lieu**, et un tel JSON est tenu pour périmé (amendée le 2026-10-06). *CA : ces métadonnées sont posées à chaque synchronisation, conservées par toute autre écriture, et absentes d'un JSON jamais synchronisé.*
- **MET-09** — Le socle expose une opération de **resynchronisation** du JSON avec HubSpot (données de la transaction, contacts et associations concernés), déclenchable depuis la carte (HUB-04) et l'admin (ADM-05). Elle ne modifie que les blocs de provenance HubSpot (§5.4). *CA : après resynchronisation, les données issues de HubSpot et les métadonnées de fraîcheur sont à jour, les blocs issus du phasage, les taux de rétribution et les frais fixés depuis la carte sont inchangés ; l'opération est journalisée (NFR-04).*
- **MET-10** — **Synchronisation à l'action** : **avant toute action ETIC Docs** qui lit ou écrit le JSON — génération d'un document, lancement, revérification ou application d'une analyse de phasage, lecture ou confirmation de la rétribution (HUB-12), lecture ou fixation des frais (HUB-11) —, le JSON est **resynchronisé** avec HubSpot. Si HubSpot est indisponible ou si l'étude est incohérente avec sa transaction (§5.1.1), l'action est **refusée** avec une erreur explicite, sans écriture. **Exception** : une incohérence de phasage seule (« phasage incohérent avec la transaction », MET-17) ne refuse **pas** les actions de phasage — dépôt, revérification, complément, application —, puisque c'est en reprenant le phasage qu'on la corrige ; l'application d'une analyse cohérente la lève. Elle refuse toujours la génération, la rétribution et la fixation des frais. *CA : une génération sur une transaction modifiée dans HubSpot produit un document à jour ; HubSpot simulé indisponible → action refusée, aucune écriture ; étude incohérente → action refusée.*
- **Tranché** (§15.7, 2026-09-18) — au Lot 2, le JSON n'est synchronisé **que** lors d'une action ETIC Docs (MET-10) et par le bouton « Rafraîchir la synchro » (HUB-04, ADM-05) ; aucune synchronisation périodique ni déclenchée par HubSpot. La synchronisation automatique, complète ou partielle, est étudiée au Lot 3 (§3.4).
- **MET-19** — **Frais de gestion et éco-participation.** Le JSON les porte en **montants** (euros). Un pourcentage est toujours rapporté au **prix total signé** de l'étude, frais compris : prix total signé = prix sans frais + frais de gestion + éco-participation, où le prix sans frais est le total signé sans frais de la transaction, à défaut le prix total des phases. Le montant de chaque frais est, par priorité : celui **fixé depuis la carte** (HUB-11) ; à défaut, la propriété de la transaction HubSpot (un montant à zéro est un montant) ; à défaut, le **pourcentage par défaut** des paramètres (ADM-04) appliqué au prix total signé. Sans prix connu, un frais calculé par défaut reste vide et la génération le signale (GEN-04). *CA : sur une étude de 1 000 € sans frais, sans frais dans HubSpot, avec 15 % et 3 % par défaut → 182,93 € de frais de gestion et 36,59 € d'éco-participation ; avec 150 € de frais de gestion dans HubSpot → 150 € et 35,57 € ; sans total signé ni phasage → frais vides.*

#### 5.4.5 Personnes

- **MET-11** — Chaque personne du bloc Personnes (intervenant ou client) porte son **identifiant de contact HubSpot**. *CA : la validation du schéma rejette toute personne sans identifiant de contact.*
- **MET-18** — Le bloc Personnes ne contient **aucune donnée personnelle** au-delà de l'identifiant de contact et du taux de rétribution : nom, adresse, date de naissance, nationalité, numéro de sécurité sociale sont lus dans HubSpot au moment de la génération (GEN-07) et ne sont jamais persistés par ETIC Docs (NFR-05). *CA : revue du schéma ; aucune de ces données n'apparaît en base après une génération.*

#### 5.4.6 Export en masse — Hors périmètre Lot 2 — contrainte d'extensibilité

- **MET-12** — Les JSON d'étude sont **exportables en masse** dans un format stable (schéma versionné), afin d'alimenter la base vectorisée et les recherches par domaine, phase ou livrable du Lot 3. La vectorisation elle-même relève du **Lot 3** (§3.4). *CA : une commande ou un endpoint exporte l'ensemble des JSON valides, chacun avec sa version de schéma.*

### 5.5 Contexte d'étude agrégé et génération des documents

**Décision** : la génération de documents procède par **copie de template Google Docs/Slides, remplacement de balises et export PDF** via les API Google. *Justification : formats natifs de l'association ; templates maintenables directement par les membres.* **Amendement** (2026-10-19, à livrer) : la génération compose en outre des tableaux, cartes, diapositives et échéanciers de taille variable (§5.7).

- **GEN-01** — Un service agrège, pour une étude donnée : les données de la **transaction**, de ses **contacts** (avec leurs rôles §5.2) et de l'**entreprise** HubSpot ; le **JSON d'étude** ; les informations d'**annuaire ETIC Members** (président, secrétaire général, trésorier — AUTH-07). *CA : pour une étude de test, le service retourne un contexte complet et typé, couvert par des tests.*
- **GEN-02** — **Balises** (amendée le 2026-10-06, §15.15). Une balise s'écrit `{{cle}}` dans le template. Elle se **définit une fois**, dans un référentiel de balises commun à tous les types (§8.3) : sa clé, unique, sa **source** et son **format** (texte, montant, date, liste) ; chaque type de document choisit ensuite les balises que ses documents remplissent. La source est toujours renseignée : soit une **donnée préparée par ETIC Docs** — un chemin du contexte d'étude (GEN-01), du contexte intervenant (GEN-07) ou du document d'origine d'un avenant —, soit une **propriété du portail HubSpot** de la transaction, de son entreprise, du client, du signataire, du payeur ou de l'intervenant, désignée par son nom interne. Les propriétés du portail que désignent les balises du type sont lues **en amont, en une lecture groupée**, au moment de la génération ; la résolution balise → valeur est ensuite faite par **un service unique**, sans appel réseau. Une option de liste de choix s'imprime sous son libellé. Depuis le 2026-10-19 (à livrer), des balises de **rendu** composent des tableaux, cartes, diapositives et échéanciers (GEN-09, §5.7). *CA : tests de résolution couvrant chaque format, les listes (phases, livrables), une propriété du portail (texte, montant, date, option de liste), un chemin absent et une clé du template que le type n'emploie pas.*
- **GEN-03** — **Génération.** Un utilisateur `eticdocs.write` (depuis la carte) ou `eticdocs.manage` (depuis l'admin) génère un document d'un type actif doté d'un template : après resynchronisation (MET-10), le template est copié dans le dossier Drive de l'étude — ou de l'intervenant (INT-03) —, ses balises sont remplacées, et le document est référencé en base au statut `brouillon`, avec son type, son étude et, pour un document intervenant, son intervenant (MET-16). *CA : pour une CE de test, un Google Doc aux balises remplies apparaît dans le dossier de l'étude, dans l'explorateur et dans la carte, au statut `brouillon` ; la génération est journalisée ; un échec après la copie ne laisse ni fichier orphelin ni ligne partielle (NFR-06).*
- **GEN-04** — **Données manquantes.** Si une balise du template ne peut pas être remplie, **rien n'est généré** (sauf une liste facultative, GEN-14, à livrer) : l'utilisateur reçoit la liste des données manquantes et, pour chacune, l'endroit où la corriger (propriété HubSpot, phasage technique, fenêtre de rétribution, balises du type de document). *CA : template contenant une balise dont la donnée est vide, ou une clé que le type n'emploie pas → refus listant cette donnée et sa provenance ; aucun fichier créé.*
- **GEN-05** — **Format de sortie.** La génération produit le document **Google Docs ou Google Slides** rempli, éditable. Un **export PDF** est produit **à la demande**, à côté du document, et rattaché à lui. *CA : l'action « Exporter en PDF » crée le PDF dans le même dossier ; la carte et l'admin proposent l'ouverture des deux fichiers.*
- **GEN-06** — **Régénération.** Générer à nouveau un document de même type (et, pour un document intervenant, de même intervenant) :
  - si le document existant est au statut `brouillon`, il est **remplacé** : le nouveau fichier prend sa place, l'ancien est **mis à la corbeille** du Drive (précision du 2026-09-26 : une mise à la corbeille, récupérable, et non une suppression définitive — celle-ci exigerait d'élever les droits du compte de service au-delà du moindre privilège d'INT-05, et une compensation après échec (NFR-06) ne doit pas être irréversible) ;
  - s'il est `envoyé` ou `signé`, l'utilisateur doit **confirmer explicitement** ; pour un document **signé**, la confirmation lui **suggère de passer par un avenant** (AV pour une CE ou un BC, ARM pour un RM — les liens configurés entre types, §5.3) — un document seulement envoyé ne peut pas encore en recevoir (amendé le 2026-10-05, §15.14). S'il confirme malgré tout, le document envoyé ou signé est **conservé** et un **nouveau document** est créé.
  - un **avenant** se régénère parmi les avenants de son document d'origine : son brouillon généré est remplacé et garde son rang ; un avenant envoyé ou signé n'appelle aucune confirmation — en refaire un produit l'avenant suivant (AV2 après AV1).

  *CA : régénération d'un brouillon → un seul document, le nouveau ; régénération d'un document signé → confirmation proposant l'avenant ; après confirmation, deux documents, l'ancien intact ; chaque cas est journalisé.*
- **GEN-07** — **Contexte intervenant.** Pour un document intervenant, le contexte est complété des données de l'intervenant concerné : propriétés de son **contact HubSpot** (civilité, prénom, nom, email, adresse, code postal, date de naissance, nationalité, numéro de sécurité sociale), ses **phases** et **JEH** (JSON, §5.4.1) et son **taux de rétribution**. Les données personnelles sont **lues au moment de la génération et jamais persistées** (MET-18). *CA : un RM de test porte l'identité, les phases, les JEH et la rétribution exacts de l'intervenant ; aucune donnée personnelle n'est écrite en base.*
- **GEN-08** — **Rétribution des intervenants** (amendé le 2026-10-19). Une fenêtre « **Rétribution** », ouverte depuis la section « Gestion intervenants » de la carte comme la fenêtre des frais l'est depuis « Documents d'étude » (HUB-11), fixe **pour chaque intervenant** son **taux de rétribution** : pourcentage du prix du JEH facturé au client, réglé par pas de **1 %**, un contrôle par intervenant. Un taux **inférieur à 50 % ou supérieur à 60 %** affiche un **avertissement** signalant un taux inhabituel, sans bloquer. La fenêtre est pré-remplie avec les taux déjà enregistrés. Les taux confirmés sont écrits dans le JSON (§5.4.1) et journalisés. C'est le seul endroit où le taux se règle, hors de l'édition libre du JSON par un administrateur (MET-17) : aucune génération ne le règle. Un document qui imprime le taux (RM, ARM) ne peut être généré tant qu'il n'est pas fixé (GEN-04), et la donnée manquante renvoie à la fenêtre. *Justification de l'amendement : la fenêtre s'ouvrait à la génération de la proposition commerciale, document client qui affiche le prix et jamais la part de chaque JEH qui revient à l'intervenant ; elle faisait régler une donnée que ce document n'utilise pas. Le taux est une donnée de l'intervenant, réglée à part comme les frais le sont pour l'étude.* *CA : fenêtre « Rétribution » → un contrôle par intervenant de l'étude ; 45 % → avertissement, enregistrement possible ; taux enregistrés et pré-remplis à la réouverture ; génération d'une PC → aucun taux demandé ; RM sans taux enregistré → génération refusée, la donnée manquante renvoyant à la fenêtre « Rétribution ».*

### 5.6 Analyse du phasage technique

**Décision** (2026-09-18) : le contenu technique du JSON — synthèse, phases, livrables, éléments à fournir par le client, intervenants des phases et leurs JEH — est extrait par une **IA (Claude)** du **phasage technique** rédigé par l'intervenant, puis **validé par un humain** avant d'être appliqué. *Justification : le phasage technique existe déjà pour chaque étude ; le ressaisir serait une double saisie source d'erreurs ; la validation humaine et le signalement explicite des manques préviennent toute donnée inventée.*

**Amendement** (2026-10-05) : un phasage réel ne nomme pas les intervenants, ne donne pas le prix du JEH — laissé au chargé d'affaires — et planifie ses phases en **semaines** comptées depuis la signature, pas en dates. Ces trois informations ne sont plus demandées au document : l'IA extrait ce qu'il dit (phases, JEH, semaines, livrables, synthèse), et l'analyse complète le reste depuis HubSpot — **prix du JEH** déduit de la transaction, **intervenants** pris parmi les contacts « Intervenant.e » de la transaction —, la **répartition des JEH** étant saisie par l'utilisateur quand la transaction a plusieurs intervenants. Les dates des phases se calculent dès que la signature est connue (MET-06). *Justification : constaté sur les phasages réels (étude 3943, modèle de phasage de l'association) ; ces informations n'y figurent pas, et les attendre du document mettait toute analyse en échec.* Conséquence : aucune donnée personnelle n'est plus lue dans le PDF, ni conservée avec l'analyse.

Une analyse de phasage concerne une étude de type **CE** ou **BC** ; une CC, sans phases propres, n'en a pas.

- **PHA-01** — **Dépôt.** Le phasage est un fichier **PDF**, déposé par un utilisateur `eticdocs.write` via la page de dépôt ouverte depuis la carte (AUTH-09), ou par un utilisateur `eticdocs.manage` depuis l'admin. Le fichier est rangé dans le dossier Drive de l'étude et désigné par l'analyse, qui en donne le lien ; ce n'est pas un document d'étude (§15.11). Le dépôt lance une **analyse**. *CA : un PDF déposé apparaît dans le Drive de l'étude, s'ouvre depuis l'état du phasage dans la carte et l'admin, et lance une analyse ; il ne figure pas parmi les documents de l'étude ; un fichier non PDF ou trop volumineux est refusé avec un message explicite.*
- **PHA-02** — **Extraction structurée.** L'IA reçoit le PDF et produit un résultat **conforme à un schéma imposé** : le respect du schéma est garanti par le mécanisme de **sortie structurée** du fournisseur, puis vérifié par la validation Pydantic du backend. Chaque champ attendu est soit **extrait du document**, soit déclaré **manquant** dans une liste dédiée (`manques` : champ concerné et raison) ; l'IA a pour consigne de **ne rien inférer ni compléter** de ce qui n'est pas écrit. Pour chaque phase, le résultat porte son nombre de JEH et sa planification : **semaines de début et de fin** telles que le document les écrit (jamais converties en dates par l'IA), ou dates complètes si le document en donne ; le prix du JEH n'est retenu que s'il est écrit. Les **intervenants ne sont pas demandés au document** (amendé le 2026-10-05) : ni nom, ni répartition. Une phase sans nombre de JEH, ou ni semaines ni dates, est un manque ; un prix du JEH absent n'en est pas un, il est repris de la transaction (PHA-04). *CA : sur un jeu de phasages de test, un phasage complet produit un résultat sans manque ; un phasage sans semaines ni dates de phase produit les manques correspondants et aucune valeur inventée ; aucun nom de personne ne figure dans le résultat ; un résultat hors schéma est rejeté.*
- **PHA-03** — **Traitement asynchrone à état persisté.** L'analyse s'exécute en arrière-plan ; son état et son résultat sont **conservés en base** et suivis depuis la carte. États : `en_cours`, `incomplete` (des manques), `en_attente` (écart avec HubSpot, PHA-04), `prete` (aperçu disponible), `appliquee`, `abandonnee`, `echouee` (fournisseur indisponible, réponse inexploitable). Une étude n'a qu'**une analyse ouverte** à la fois. *CA : la carte affiche l'état courant sans bloquer ; un redémarrage du backend pendant une analyse la laisse dans un état explicite (`echouee`, relançable) ; une nouvelle analyse n'est pas lancée tant qu'une autre est ouverte, sauf reprise de zéro (PHA-05).*
- **PHA-04** — **Complément et cohérence avec HubSpot — bloquants** (amendé le 2026-10-05). Un résultat complet est complété puis confronté à HubSpot, après resynchronisation (MET-10) :
  - **prix du JEH** : celui que le document écrit, sinon le prix unitaire de la transaction — total signé sans frais, à défaut montant moins frais de gestion et éco-participation, divisé par le nombre de JEH de la transaction, arrondi au centime. Indéterminable (propriété manquante, nombre de JEH nul), c'est un écart ;
  - **intervenants** : les contacts associés à la transaction avec le libellé « Intervenant.e ». Aucun, c'est un écart. Un seul : il réalise tous les JEH de chaque phase, sans saisie. Plusieurs : la **répartition** des JEH de chaque phase entre eux est saisie par l'utilisateur (PHA-05) ; tant qu'elle manque, ou qu'elle cite un contact qui n'est plus « Intervenant.e », c'est un écart ;
  - la somme des JEH des phases doit égaler le nombre de JEH de la transaction quand il est renseigné ;
  - dans chaque phase, la somme des JEH de ses intervenants doit égaler les JEH de la phase, et un intervenant n'y figure qu'une fois : la CE et les RM ne peuvent pas se contredire ;
  - le prix total doit égaler le **total signé sans frais** de la transaction quand il est renseigné : c'est la propriété qui porte le prix des phases, quand le **montant** de la transaction y ajoute les frais de gestion et l'éco-participation. L'écart admis couvre l'**arrondi du prix du JEH** — un prix unitaire arrondi à l'euro décale le total d'autant de fois qu'il y a de JEH.

  Tout écart met l'analyse **en attente** : rien n'est appliqué, le résultat est **conservé**. *CA : transaction sans intervenant associé → analyse en attente avec l'écart nommé ; deux intervenants associés → en attente de la répartition ; un seul → prête, tous les JEH à cet intervenant ; prix du JEH absent du document → celui de la transaction (7 140 € dont 700 € de frais de gestion et 140 € d'éco-participation pour 14 JEH → 450 €) ; total de JEH différent → en attente ; aucun cas n'écrit dans le JSON.*
- **PHA-05** — **Sortie de l'attente, sans perdre le travail fait.** Une analyse `incomplete` ou `en_attente` propose trois issues à l'utilisateur `eticdocs.write`, et une quatrième quand la transaction a plusieurs intervenants :
  - **revérifier** après correction de HubSpot : la cohérence (PHA-04) est recontrôlée sur le résultat conservé, **sans nouvel appel à l'IA** ;
  - **répartir** (amendé le 2026-10-05) : pour chaque phase, l'utilisateur saisit le nombre de JEH de chaque intervenant associé ; la somme d'une phase doit égaler ses JEH, sinon la saisie est refusée en nommant la phase. La répartition est conservée avec l'analyse, puis la cohérence est recontrôlée comme pour une revérification, sans appel à l'IA. Elle reste modifiable tant que l'analyse n'est pas appliquée ;
  - **compléter** : l'utilisateur rédige un **contexte complémentaire** (zone de texte, **1000 caractères au plus**) ; l'IA reprend le résultat conservé et le document à la lumière de ce contexte, pour lever les manques ou corriger une information ;
  - **reprendre de zéro** : un nouveau PDF est déposé ; l'analyse en cours est abandonnée et une nouvelle commence.

  *CA : après ajout de l'intervenant dans HubSpot, « revérifier » fait passer l'analyse à `prete` sans appel au fournisseur (vérifiable dans les journaux) ; avec deux intervenants, une répartition dont une phase ne somme pas à ses JEH est refusée, une répartition juste fait passer l'analyse à `prete` sans appel au fournisseur ; un contexte de 1001 caractères est refusé ; « compléter » lève un manque signalé ; « reprendre de zéro » abandonne l'analyse précédente.*
- **PHA-06** — **Aperçu et confirmation.** Une analyse `prete` présente un **aperçu** : synthèse, phases avec leurs semaines, leur prix du JEH, leurs intervenants et leurs JEH, livrables, éléments à fournir par le client, totaux calculés. Rien n'est écrit tant que l'utilisateur ne **confirme** pas. La confirmation remplace **intégralement** les blocs de provenance phasage du JSON (§5.4) et enregistre l'analyse appliquée dans le bloc Phasage. Les documents déjà générés ne sont pas modifiés. Depuis le 2026-10-19 (à livrer), l'aperçu devient corrigeable avant confirmation (GEN-17). *CA : l'aperçu reflète exactement le résultat ; tant qu'il n'est pas confirmé, le JSON est inchangé ; après confirmation, les blocs phasage correspondent à l'aperçu et l'application est journalisée.*
- **PHA-07** — **Traçabilité et coûts.** Chaque dépôt, appel au fournisseur d'IA, contexte complémentaire, revérification et application est journalisé ; chaque appel à l'IA consigne dans les logs applicatifs le modèle et la consommation de jetons (NFR-08), sans le contenu du document. *CA : le cycle complet d'une analyse se reconstitue dans le journal d'audit et les logs.*

### 5.7 Génération composée

**Décision** (2026-10-19, Lot 2, à livrer) : la génération ne se limite plus au remplacement de texte. Elle **compose** des structures de taille variable : tableaux, cartes, diapositives et échéancier, dont la taille suit le nombre de phases ou de livrables et la durée de l'étude. Elle le fait par un **catalogue de rendus génériques**, et non par du code propre à un document. **Le template porte le style et les variantes, le code porte la géométrie** : couleurs, polices, modèles de ligne, de carte et de diapositive se dessinent dans le template ; le nombre d'éléments, la variante retenue, l'échelle de temps et la position de chaque objet se calculent. Tout ce que produit un rendu est un objet **natif** de Google Docs ou Slides, modifiable à la main après génération. Aucune image n'est calculée : seules les photos des contacts ETIC sont insérées (GEN-19). *Justification : l'ancien ETIC Docs se limitait au remplacement de balises, et les documents qui portent le plus de valeur — la proposition commerciale (PC), la convention d'étude (CE), le procès-verbal de fin d'étude (PVF) — exigent des structures de taille variable. La mise en page change à chaque refonte des templates : coder un générateur par document lierait chaque retouche à un développement. Seul le métier propre à la **nature** d'un document est codé (types de référence, §15.13 révisée). Un rendu natif reste retouchable dans Slides ou Docs. Une image figée imposerait au contraire de développer un éditeur dans ETIC Docs pour la refaire.*

Les documents visés sont :
- la **PC** et la **CE**, deux Google Slides de forme très proche : sommaire, contacts ETIC, cahier des charges par livrable, éléments à fournir par le client, phases en cartes puis une diapositive par phase, échéancier, budget, modalités de paiement, récapitulatif ;
- le **PVF**, un Google Docs : tableau des livrables validés, avec leur nom, leur description et leur pièce de validation.

Les rendus restent ouverts à tout type qui les emploie. Ce qui ne relève pas de la mise en page, comme une fenêtre de génération ou une donnée propre à un document, s'attache à la nature du document (MET-04, tableau en fin de section). Les templates fournis à ETIC Docs ne portent pas les consignes de rédaction des templates manuels : ces consignes ne sont pas retirées à la génération.

- **GEN-09** — **Catalogue de rendus.** Le référentiel des balises (GEN-02, ADM-03) admet, en plus des quatre formats du Lot 2, des balises de **rendu**. Une telle balise désigne un **rendu** du catalogue (GEN-10 à GEN-14) et la **liste** qu'il compose : phases, livrables, éléments à fournir par le client ou intervenants. Le catalogue est fixé par le code. Il connaît des formes de rendu et des listes, **jamais un type de document**. Dans le template, la balise marque l'emplacement du rendu, et le modèle qu'il reproduit porte des **balises d'élément** (`{{phase.titre}}`, `{{livrable.format}}`), résolues pour chaque élément selon les formats de GEN-02. Les règles du Lot 2 valent pour les rendus :
  - une liste vide ou un élément sans valeur requise refuse la génération (GEN-04), sauf une liste facultative (GEN-14) ;
  - un échec en cours de composition, qui demande désormais plusieurs requêtes, ne laisse ni fichier ni ligne partielle (NFR-06) ;
  - la génération reste sous 60 s (NFR-10).

  À l'association d'un template à un type (ADM-03), l'écran vérifie que le template porte ce que ses rendus attendent : ligne modèle, variantes, zone, légende des jalons. Il nomme ce qui manque. *CA : un même rendu sert deux types sans code propre à l'un d'eux ; un template sans ligne modèle est signalé à l'association ; un échec simulé à mi-composition met la copie à la corbeille et ne référence rien.*
- **GEN-10** — **Tableau à lignes répétées.** Le template porte un tableau : un en-tête, une **ligne modèle** aux balises d'élément, et d'éventuelles lignes fixes, comme les totaux, en balises ordinaires. La ligne modèle est reproduite pour chaque élément, dans l'ordre de la liste. Dans **Google Docs**, le tableau s'étend sur autant de pages qu'il faut, et son en-tête se répète en haut de chaque page. Dans **Google Slides**, le tableau occupe la **zone** que lui donne le template :
  - avec peu de lignes, leur hauteur s'étire pour remplir la zone, dans une limite qui évite un tableau distendu ;
  - au-delà de la capacité de la zone, la diapositive est dupliquée en **diapositive de suite**, avec l'en-tête repris, et les lignes fixes ne figurent que sur la dernière.

  *CA : budget de la PC à 2, 6 et 15 phases → tableau qui remplit sa zone sans en sortir, avec une diapositive de suite à 15 phases et le total sur la dernière seulement ; tableau des livrables d'un PVF en Docs sur deux pages, en-tête répété.*
- **GEN-11** — **Grille de cartes paginée** (Slides). Le template fournit plusieurs **variantes** d'une même diapositive, chacune avec sa capacité de cartes : par exemple 4 cartes sur une ligne, 10 sur deux. La génération retient la plus petite variante qui contient toute la liste, supprime les cartes inutilisées et les autres variantes. Au-delà de la plus grande capacité, elle pagine sur autant de diapositives qu'il faut, en répartissant les cartes de façon équilibrée entre elles. *CA : 3 phases → variante à une ligne, une carte vide supprimée ; 7 phases → variante à deux lignes ; 14 phases → deux diapositives de 7 cartes ; la carte d'une phase optionnelle prend le style « option » du template (GEN-16).*
- **GEN-12** — **Diapositive répétée** (Slides). Une diapositive modèle est reproduite pour chaque élément de la liste, comme une diapositive par phase ou par livrable, dans l'ordre de la liste. Le texte doit occuper son cadre sans en déborder. L'ajustement automatique du cadre n'est pas garanti quand le texte est écrit par l'API, donc la génération choisit la taille du texte dans une plage bornée : la taille du modèle au plus, et un minimum lisible. Un texte qui déborde encore à la taille minimale n'est pas coupé. La génération aboutit et nomme la diapositive à reprendre. *CA : 5 phases → 5 diapositives dans l'ordre ; une description longue est réduite dans la plage ; une description qui ne tient pas est signalée, pas tronquée.*
- **GEN-13** — **Échéancier** (Slides), tableau natif comme dans le template actuel :
  - **lignes** : une par phase, suivie des recettes qui en découlent ;
  - **colonnes** : des unités de temps comptées depuis la signature. L'**échelle** se choisit sur la durée de l'étude : la semaine, puis des groupes de semaines, puis le mois, pour que le nombre de colonnes reste dans une plage lisible pour la largeur de la zone, que l'étude dure 3 ou 25 semaines. Les en-têtes portent les semaines (S1…) et, quand la date de signature est connue, les dates (MET-06) ;
  - **barres** : les cellules couvertes par chaque phase, aux couleurs que le template donne aux phases, aux recettes et aux phases optionnelles ;
  - **jalons** : « livrable envoyé » et « livrable validé », reproduits depuis la légende du template et positionnés par calcul ;
  - **pagination** : au-delà de la capacité de lignes de la zone, l'échéancier se poursuit sur une diapositive de suite (« Échéancier (1/2) »).

  **Recettes et jalons sont déduits par règle**, sans saisie et sans être écrits dans le JSON. Une phase à laquelle au moins un livrable est rattaché (GEN-16) porte le jalon « envoyé » à sa fin. Elle est suivie d'une **recette**, de 2 semaines par défaut (durée réglée dans les paramètres, ADM-04), et le jalon « validé » marque la fin de la recette. La durée de l'étude inclut les recettes. Le résultat reste modifiable dans Slides : couleur d'une cellule, ligne ajoutée. *CA : études de 3, 12 et 25 semaines → échelle respectivement en semaines, en semaines et en groupes de semaines ou mois, sans débordement de la zone ; 12 lignes → deux diapositives ; une phase optionnelle a la couleur « option » ; chaque recette suit sa phase avec la durée paramétrée.*
- **GEN-14** — **Bloc conditionnel.** Une diapositive, un paragraphe, une ligne de tableau ou un groupe de formes du template peut être **conditionnel** : il est gardé ou supprimé selon une condition. Les conditions se choisissent dans un catalogue fixé par le code, comme les sources de balises : liste vide ou non, nombre d'éléments (« un seul livrable »), valeur d'une donnée (client particulier ou entreprise). Une liste qu'un bloc conditionnel encadre est **facultative** : vide, elle retire son bloc au lieu de refuser la génération, par exception à GEN-04. Toute autre donnée manquante refuse toujours. *CA : étude sans élément à fournir par le client → la diapositive « Livrables clients » est supprimée et la génération aboutit ; un seul livrable → son nom figure au récapitulatif ; client particulier → les paragraphes réservés aux entreprises disparaissent.*
- **GEN-15** — **Sommaire et pagination.** Les rendus ajoutent et retirent des pages, donc les numéros qui en dépendent se calculent **après** la composition : numéro de la première page de chaque section que le template marque (sommaire), nombre total de pages et nombre de pages d'annexe. *CA : une CE à 12 phases, dont les cartes et l'échéancier prennent chacun une diapositive de plus qu'à 4 phases, porte un sommaire et un nombre de pages exacts.*
- **GEN-16** — **Phases et livrables enrichis.** Le JSON (§5.4.1) et l'extraction du phasage (PHA-02) portent trois informations de plus. Elles se corrigent dans l'aperçu de l'analyse (PHA-06) et dans la fenêtre de génération (GEN-17) :
  - une phase **offerte** est réalisée et comptée dans les JEH, les JEH par intervenant et la rétribution, mais elle est facturée 0 € : elle n'entre pas dans le prix total, et le budget l'affiche « OFFERT » ;
  - une phase **optionnelle** est proposée au client en plus de la prestation de base : elle n'entre dans aucun total, et les rendus la présentent à part, avec le style « option » du template ;
  - chaque **livrable** est rattaché à la phase qui le produit. Le rattachement détermine les recettes et les jalons de l'échéancier (GEN-13) et la numérotation des livrables (L1, L2…).

  La cohérence avec HubSpot (PHA-04) ne porte que sur les phases facturées, ni offertes ni optionnelles. Une phase que le phasage ne dit ni offerte ni optionnelle est une phase facturée ordinaire : ce n'est pas un manque. Un livrable sans phase de rattachement n'est pas non plus un manque, mais une **incohérence**. Elle est signalée comme les autres (MET-17) : à l'aperçu de l'analyse, dans la fenêtre de correction et dans le JSON. La génération d'un document qui emploie ce rattachement (échéancier, recettes, livrables d'une phase) est alors refusée, avec un message qui nomme le livrable et l'endroit où le rattacher (GEN-04). *CA : un phasage qui marque une phase « offerte » et une autre « en option » donne, dans l'aperçu, une phase offerte comptée dans les JEH mais pas dans le prix, et une phase optionnelle hors des totaux ; un livrable sans phase est signalé comme incohérence, et la génération d'une PC qui affiche l'échéancier est refusée en le nommant ; corrigée dans la fenêtre, une phase change de style dans le document généré.*
- **GEN-17** — **Fenêtre de correction à la génération.** La fenêtre de génération propose de corriger les listes que fixe la nature du document (tableau ci-dessous). Elle est pré-remplie depuis le JSON :
  - **phases** : titre, description, offerte, optionnelle, JEH, semaines ;
  - **livrables** : nom, format, fonctionnalités, utilisation, ressources, phase de rattachement. On peut aussi en ajouter, en retirer et les réordonner : les livrables d'un PVF peuvent avoir changé au fil de la mission.

  Le même composant rend l'aperçu de l'analyse corrigeable avant confirmation (PHA-06). Confirmer la fenêtre **écrit les corrections dans le JSON** : elles remplacent les champs du bloc phasage concerné, les champs calculés sont recalculés (MET-06) et l'écriture est journalisée. Un **avertissement bref** prévient que le JSON sera modifié. Les incohérences créées sont annoncées comme pour une édition du JSON (MET-17), par exemple une somme de JEH qui ne correspond plus à la transaction ou une répartition entre intervenants qui ne tombe plus juste, sans bloquer la génération. La fenêtre de rétribution (GEN-08) est conservée. *CA : PVF avec un livrable renommé et un ajouté → document et JSON portent les deux changements, l'écriture est journalisée ; PC avec une phase passée à 5 JEH → incohérence annoncée, génération possible, JSON recalculé.*

- **GEN-18** — **Acompte et modalités de paiement.** La génération d'une CE ou d'un BC ouvre une fenêtre qui **active ou non l'acompte** et en fixe le **pourcentage** du montant total hors taxe de l'étude, frais compris. La fenêtre est pré-remplie avec le dernier choix enregistré, sinon avec le pourcentage par défaut des paramètres (30 %, ADM-04). Le choix est écrit dans le JSON et journalisé, comme la rétribution (GEN-08). Le contexte de génération en déduit les montants de l'acompte et du solde, hors taxe et, à titre indicatif, toutes taxes comprises. Chaque montant s'écrit **en chiffres et en toutes lettres** : c'est un nouveau format de balise, « montant en lettres ». Sans acompte, le solde porte le total. *CA : CE à 13 000 € HT, acompte à 30 % → acompte de 3 900 € HT, « trois mille neuf cents euros », solde de 9 100 € HT ; acompte désactivé → solde de 13 000 € HT ; le choix est pré-rempli à la génération suivante.*
- **GEN-19** — **Contacts ETIC.** Deux personnes sont désignées sur la transaction par une propriété HubSpot qui pointe vers un utilisateur du portail : le **chef de projet** (`charge_de_qualite` sur le portail d'ETIC) et le **responsable suivi d'étude** (`responsable_ua`), normalement un responsable commercial membre du conseil d'administration. Ces noms se règlent dans la Correspondance HubSpot (§15.12). Chaque utilisateur est retrouvé dans l'annuaire ETIC Members par son identifiant HubSpot, qui sert son nom, son poste, son e-mail, son téléphone et sa photo. Ces données sont lues à la génération et ne sont jamais persistées (NFR-05). Quand le template emploie une donnée qui manque, la génération est refusée (GEN-04) avec l'endroit où corriger. Les cas de manque : propriété vide, utilisateur HubSpot rattaché à aucun membre ETIC Members, téléphone ou photo absents. On corrige dans la transaction HubSpot ou sur la fiche du membre dans ETIC Members. *CA : CE dont le chef de projet est renseigné → nom, poste, e-mail, téléphone et photo exacts ; chef de projet sans compte ETIC Members rattaché, ou sans téléphone → refus qui le dit ; aucune de ces données n'est écrite en base.*

Les comportements propres à une nature de document, qui ne relèvent pas de la mise en page :

| Nature | Fenêtre de génération |
|---|---|
| PC | Correction des phases et des livrables (GEN-17) |
| CE, BC | Acompte (GEN-18), correction des phases et des livrables (GEN-17) |
| PVF | Correction des livrables (GEN-17) |
| PVFR | Livrable désigné (MET-20) |
| RM, ARM | Intervenant désigné (MET-16) ; rétribution déjà fixée dans la fenêtre « Rétribution » de la carte, sinon refus (GEN-08) |

Ce que la fenêtre demande, c'est le serveur qui le décide, d'après la nature, la cible et les balises du type ; la carte et l'admin ne font que l'afficher. Chaque fenêtre qui écrit le JSON (correction, acompte) **s'enregistre à part, avant la génération**, et renvoie l'aperçu recalculé. Un échec de la génération qui suit ne perd donc jamais une correction déjà enregistrée (décision du 2026-10-19).

**Exception à §5.4** (2026-10-19, à livrer) : la fenêtre de correction (GEN-17) devient une seconde voie d'écriture des blocs de provenance phasage. Une correction y vaut jusqu'à la prochaine application d'un phasage. L'acompte (GEN-18) est un nouveau bloc, de provenance « génération de la CE ou du BC ».
 
## 6. Intégrations externes

Les contrats détaillés (endpoints, scopes, formats, gestion des erreurs par service) sont tenus à jour dans **`INTEGRATIONS.md`**. Cette section fixe les décisions et les exigences.

### 6.1 HubSpot

**Décision** : projet développeur HubSpot avec **app privée** + **UI Extension React** affichée sur la fiche **Transaction**, en **barre latérale droite**. Les appels de la carte vers le backend passent par **`hubspot.fetch()`** (requêtes signées, vérifiées côté backend — AUTH-03). *Justification : intégration native au poste de travail des membres ; identité fiable sans session dédiée.*

- **INT-01** — Le backend lit dans HubSpot les transactions, contacts, entreprises et associations (avec leurs libellés §5.2) nécessaires au JSON d'étude, à la carte, au contrôle de cohérence du phasage (PHA-04) et à la génération (GEN-07). *CA : la resynchronisation (MET-09) alimente correctement le JSON depuis une transaction de test et ses associations.*
- **INT-02** — Les scopes de l'app privée respectent le **moindre privilège** ; les Lots 1 et 2 ne requièrent que des scopes de **lecture** (transactions, contacts, entreprises ; propriétaires, demandé d'avance le 2026-10-19 pour les contacts ETIC de GEN-19), et toute demande d'écriture doit être justifiée. Les scopes devis et lignes de produit ne seront demandés qu'au Lot 3, s'il les utilise. La liste des scopes est documentée dans `INTEGRATIONS.md`. *CA : revue de la liste des scopes ; aucun scope non utilisé, sauf `crm.objects.owners.read` jusqu'à la livraison de GEN-19.*

### 6.2 ETIC Members

**Décision** : ETIC Docs est **client** des contrats ETIC Members — SSO (`docs/etic-members/AUTHENTICATION.md`) et annuaire (`docs/etic-members/DIRECTORY_API.md`) — et n'en duplique aucun détail. *Justification : source de vérité unique, documentation vivante maintenue côté ETIC Members.*

Exigences associées : AUTH-01 et AUTH-02 (SSO), AUTH-07 (annuaire), NFR-06 (indisponibilité).

### 6.3 Google Drive, Docs et Slides

**Décision** : les fichiers sont stockés sur le **Drive partagé Google « ETIC Docs »** (100 To), via l'**API Google Drive** et un **compte de service** ayant accès à ce Drive partagé. La génération utilise en outre les **API Google Docs et Google Slides**. *Justification : volumétrie disponible et formats natifs Google (Docs, Slides) requis par la génération.*

- **INT-03** — Arborescence imposée (amendée par §5.1.1 et le 2026-09-18) :
  - `ETIC Docs/Etudes/<identifiant> - <type>` pour les fichiers d'une étude (documents d'étude, phasage technique) ;
  - `ETIC Docs/Etudes/<identifiant> - <type>/Intervenants/<Prénom Nom>` pour les documents d'un intervenant ;
  - `ETIC Docs/Templates` pour les templates.

  *CA : tout fichier importé ou généré pour l'étude 3732 est déposé dans `ETIC Docs/Etudes/3732 - CE` ; un RM de l'intervenant Jeanne Martin l'est dans `…/3732 - CE/Intervenants/Jeanne Martin` ; les dossiers sont créés automatiquement s'ils n'existent pas.*
- **INT-04** — PostgreSQL stocke les **métadonnées et références** (identifiant Drive, type, étude, intervenant, statut) ; le Drive stocke les fichiers volumineux (PDF, Google Docs, Google Slides…). *CA : le modèle Document ne comporte aucune colonne de contenu binaire ; l'ouverture d'un document passe par son lien Drive.*
- **INT-05** — Le compte de service applique le **moindre privilège** : accès au seul Drive partagé « ETIC Docs » (NFR-03) ; scopes limités au Drive et, pour la génération, aux API Docs et Slides ; ses identifiants sont fournis par variables d'environnement (NFR-02). *CA : la configuration documentée n'accorde aucun autre accès Google.*

### 6.4 LiveConsent — Hors périmètre Lot 2 — contrainte d'extensibilité

**Décision** : la signature électronique (Lot 3) s'appuiera sur le prestataire **LiveConsent**. *Justification : prestataire retenu par l'association.*

- **INT-06** — Le socle définit une **abstraction « fournisseur de signature »** (interface neutre, indépendante du prestataire) et le **suivi de statut** des documents : `brouillon` / `envoyé` / `signé`. Aucun code spécifique LiveConsent n'entre dans les Lots 1 et 2. *CA (Lot 1) : le statut existe sur chaque document et ses transitions sont contrôlées (DATA-03) ; l'interface d'abstraction est définie et testée avec une implémentation factice.*

### 6.5 Pennylane

**Décision** : la comptabilité et la **génération des factures** sont gérées par **Pennylane**, qui dispose de sa propre extension HubSpot. **ETIC Docs ne génère aucune facture** et n'intègre pas l'API Pennylane. *Justification : outil comptable déjà en place ; éviter tout doublon de responsabilité.*

- **INT-07** — ETIC Docs se limite au **référencement et à la visualisation** des documents de trésorerie (FA/FI/FS) associés à une étude, comme tout autre document (import §8.2, affichage §7.2 et §8.1). *CA : aucun endpoint ni écran de génération de facture ; une FA importée apparaît dans la section « Gestion trésorerie » de la carte avec son lien Drive.*

### 6.6 Fournisseur d'IA

**Décision** (2026-09-18) : l'analyse du phasage (§5.6) s'appuie sur **Claude**, via l'**API Anthropic** et son SDK officiel. *Justification : lecture native des PDF et sortie structurée conforme à un schéma, qui rendent l'extraction vérifiable.* **Hors périmètre Lot 2 — contrainte d'extensibilité** : la prise en charge d'**OpenAI** relève du Lot 3.

- **INT-08** — Le backend accède à l'IA à travers une **abstraction « fournisseur d'IA »** neutre (entrée : PDF, schéma attendu, contexte complémentaire éventuel, résultat précédent éventuel ; sortie : résultat conforme au schéma et liste des manques). Le Lot 2 en livre une implémentation, Claude, et une implémentation factice pour les tests. *CA : l'analyse (§5.6) ne dépend que de l'abstraction ; la suite de tests s'exécute avec l'implémentation factice, sans appel réseau.*
- **INT-09** — La **clé API** et le **modèle** utilisés sont réglés dans les paramètres (ADM-04) ; la clé est protégée conformément à NFR-02. Les appels ont un timeout et des retries (NFR-07). Seuls le PDF du phasage, le contexte complémentaire et le résultat précédent sont transmis au fournisseur : aucune donnée issue de HubSpot ni de l'annuaire (NFR-05). *CA : sans clé configurée, l'analyse est refusée avec un message invitant un administrateur à la renseigner ; revue du contenu des requêtes au fournisseur.*
 
## 7. Carte HubSpot (fiche Transaction)

### 7.1 Structure

La carte comporte trois sections : **« Documents d'étude »**, **« Gestion trésorerie »**, **« Gestion intervenants »**. Chaque section dispose d'un **emplacement d'actions** ; le Lot 2 y place ses actions, le Lot 3 y ajoutera les siennes sans refonte.

Les actions de la carte sont des écritures : elles requièrent `eticdocs.write` (AUTH-02), sont masquées aux autres utilisateurs et désactivées tant qu'une incohérence est signalée (§5.1.1).

### 7.2 Périmètre Lot 1

- **HUB-01** — **Documents d'étude** : liste des documents commerciaux, contractuels et autres fichiers associés à la transaction (référencés dans ETIC Docs), avec type, statut et lien d'ouverture (Drive). *CA : pour une transaction liée à une étude comportant N documents référencés, la carte affiche les N entrées avec leur statut exact et des liens fonctionnels.*
- **HUB-02** — **Gestion trésorerie** : liste des documents de trésorerie référencés (FA/FI/FS…), statut et liens d'ouverture. Aucune action de génération (§6.5). *CA : une FS importée via l'admin apparaît dans cette section avec son lien Drive.*
- **HUB-03** — **Gestion intervenants** (amendée le 2026-09-18, §15.2 tranchée) : les intervenants de l'étude issus du JSON d'étude (bloc Personnes), **nommés** (prénom et nom lus dans HubSpot à l'affichage, jamais stockés par ETIC Docs — MET-18, 2026-10-04), avec lien vers leur fiche contact HubSpot, leurs JEH et, **pour chacun, ses documents intervenants** (type, statut, liens). *CA : les intervenants listés correspondent exactement au JSON après resynchronisation ; un RM importé ou généré pour un intervenant apparaît sous cet intervenant.*
- **HUB-04** — Action **« Rafraîchir la synchro »** : déclenche la resynchronisation du JSON d'étude (MET-09) et affiche la fraîcheur (date de la dernière synchronisation, ou « Jamais synchronisée » ; amendée le 2026-10-06). *CA : après le clic, `synchronise_le` est mis à jour et affiché.*
- **HUB-05** — Action **« Ouvrir l'admin »** : lien profond vers l'étude concernée dans `docs.etic-insa.com`, proposé aux seuls titulaires de `eticdocs.manage` (AUTH-08). *CA : le lien ouvre directement la vue de l'étude ; il n'est proposé ni à un utilisateur `read` ni à un utilisateur `write`.*
- **HUB-06** — Si la transaction n'est associée à aucune étude ETIC Docs, la carte affiche un état vide explicite (message, pas d'erreur). *CA : transaction sans étude → message explicite ; aucun appel en échec visible.*

### 7.3 Lot 2 — Actions de la carte

- **HUB-07** — **Phasage technique** (section « Documents d'étude », étude CE ou BC) : l'utilisateur ouvre la page de dépôt (AUTH-09), suit l'état de l'analyse (PHA-03), consulte les manques et les écarts, choisit l'une des issues de l'attente (PHA-05) — dont la saisie de la répartition des JEH et la zone de contexte complémentaire limitée à 1000 caractères —, consulte l'aperçu et confirme l'application (PHA-06). *CA : le parcours complet, du dépôt à l'application, se déroule depuis la carte ; un utilisateur `read` voit l'état de l'analyse sans aucune action.*
- **HUB-08** — **Créer un document d'étude** (section « Documents d'étude ») : choix du type parmi les types actifs dotés d'un template, **aperçu** des données manquantes avant génération (GEN-04), confirmation de régénération (GEN-06), puis génération (GEN-03). *CA : génération d'une CE depuis la carte ; la nouvelle entrée apparaît dans la section au statut `brouillon`.*
- **HUB-09** — **Créer un document intervenant** (section « Gestion intervenants ») : même parcours que HUB-08, pour un intervenant choisi. *CA : génération d'un RM pour un intervenant ; l'entrée apparaît sous cet intervenant.*
- **HUB-10** — **Exporter en PDF** un document généré (GEN-05). *CA : le lien du PDF apparaît à côté du document.*
- **HUB-11** — **Fixer les frais de l'étude** (section « Documents d'étude ») : un compte `write` saisit, pour **chacun** des deux frais, un pourcentage du prix total signé **ou** un montant en euros ; la fenêtre affiche l'équivalent dans l'autre unité pendant la saisie. Les deux frais sont traduits en euros **à l'enregistrement** et figés dans le JSON : un montant fixé ne suit plus le prix de l'étude, survit aux resynchronisations et prime sur la propriété HubSpot (MET-19). L'action est précédée d'une synchronisation (MET-10) et journalisée (NFR-04). *CA : 15 % de frais de gestion et 3 % d'éco-participation sur une étude de 1 000 € sans frais donnent 182,93 € et 36,59 € ; des pourcentages totalisant 100 % ou plus sont refusés, de même qu'un pourcentage quand le prix de l'étude est inconnu ; une resynchronisation conserve les montants fixés ; un utilisateur `read` n'a pas l'action.*
- **HUB-12** — **Fixer les taux de rétribution** (section « Gestion intervenants », ajoutée le 2026-10-19) : la fenêtre « Rétribution » de GEN-08, sur le modèle de HUB-11 — relue à l'ouverture, précédée d'une synchronisation (MET-10), un contrôle par intervenant, seuls les taux modifiés enregistrés, journalisés (NFR-04). Elle respecte CHA-02 : à défaut de curseur dans le SDK, chaque taux est réglé par un champ numérique à pas de 1 %. *CA : la fenêtre liste tous les intervenants de l'étude, pré-remplis ; un taux de 45 % avertit sans bloquer ; un utilisateur `read` n'a pas l'action ; sans intervenant, pas d'action.*

Le changement de statut d'un document n'est pas proposé sur la carte au Lot 2 (DATA-03).

### 7.4 Lot 3 — Hors périmètre Lot 2 — contraintes d'extensibilité

Les Lots 1 et 2 (carte et backend) doivent permettre, sans refonte :

- l'**envoi en signature** LiveConsent au contact de rôle « Signataire » (`signataire_decideur`), via l'abstraction fournisseur de signature (INT-06) et après synchronisation (MET-10) ;
- un **formulaire de demande liée à la trésorerie** s'appuyant sur les **devis HubSpot** existants.

Ces actions de la carte sont des écritures : elles requièrent `eticdocs.write` (AUTH-02). Aucune interface ni workflow de ces fonctionnalités n'est spécifié dans ce cahier.
 
## 8. Interface d'administration (`docs.etic-insa.com`)

L'admin est accessible après SSO (§4.2) et réservée aux titulaires de `eticdocs.manage` (AUTH-08) : ses écrans ne connaissent donc pas de variante lecture seule.

### 8.1 Explorateur de documents

- **ADM-01** — Explorateur de **tous les documents stockés ou référencés**, filtrable par **étude**, **type**, **statut** et **intervenant** (filtres combinables), avec lien d'ouverture Drive. *CA : sur un jeu de données de test, chaque combinaison de filtres retourne exactement les documents attendus.*

### 8.2 Import manuel de documents

- **ADM-02** — Import de documents **non générés par ETIC Docs**, avec **rattachement à une étude** — et à un intervenant pour un document intervenant (MET-16), à un livrable pour un document de livrable (MET-20, à livrer) : le fichier est déposé dans le dossier Drive correspondant (INT-03) et référencé en base (type, statut, étude, intervenant). L'import relève de l'administration : il est réservé à `eticdocs.manage` et n'est pas proposé depuis la carte. *CA : après import, le document apparaît dans l'explorateur, dans la carte HubSpot de la transaction liée et dans le bon dossier Drive.*
- **Tranché** (§15.3, 2026-09-18) — à l'import, l'utilisateur **choisit obligatoirement le statut** du document dans une liste des statuts existants (DATA-03), sans valeur présélectionnée. *CA : un import sans statut est refusé ; le document importé porte le statut choisi.*

### 8.3 Configuration des types de documents

- **ADM-03** — Gestion du référentiel des **types de documents** et de celui des **balises** (amendée le 2026-10-06, §15.15) :
  - **types** : propriétés du type (code, libellé, famille, rôle destinataire par défaut — §5.3 ; code et famille d'un type de référence fixés par sa nature, MET-04 amendée), **template Drive associé**, et éventuellement un template par type de contrat d'étude (MET-04 amendée), choisi parmi les fichiers Google Docs et Google Slides de `ETIC Docs/Templates`, **balises employées**, choisies dans le référentiel des balises — l'écran les confronte aux balises écrites dans le template et ajoute d'un geste celles qui manquent —, et **place parmi les avenants** : le type reçoit des avenants, en est un (et complète alors des types qui en reçoivent), ou ni l'un ni l'autre, réglable depuis l'un comme depuis l'autre type du lien (§5.3) ;
  - **balises** (GEN-02) : clé unique, **source** et **format**. Une donnée préparée par ETIC Docs se choisit dans le catalogue du code ; une propriété HubSpot, dans la liste que le portail sert pour la provenance choisie (transaction, entreprise, client, signataire, payeur, intervenant). La source est vérifiée **à l'enregistrement** : une propriété absente du portail est refusée ; si HubSpot ne répond pas, la balise est enregistrée sur la seule forme du nom. Une balise qui désigne l'intervenant ne s'emploie que sur un type qui a l'intervenant pour cible (MET-04), une balise de livrable que sur un type qui a le livrable pour cible (MET-20, à livrer), et une balise qui lit le document d'origine d'un avenant (son rang, le document qu'il complète) que sur un type d'avenant — refusées dès le rattachement (précision du 2026-10-06). Supprimer une balise la retire des types qui l'emploient, après une confirmation qui les nomme. Aucune balise n'est créée d'office.
  - **génération composée** (§5.7, à livrer) : balises de rendu, conditions de bloc et vérification du template au regard de ses rendus (GEN-09, GEN-14).

  *CA : création, modification, archivage et suppression d'un type — un type archivé n'est plus proposé à la génération ni à l'import mais reste visible et filtrable, un type qu'un document utilise encore ne se supprime pas, ni un type de référence (MET-04 amendée) ; association d'un template choisi dans la liste des templates du Drive ; création, modification et suppression d'une balise, persistées et journalisées ; une clé déjà prise, une source qui ne désigne ni une donnée du catalogue ni une propriété du portail, ou un format que la source n'admet pas, est refusé ; une balise employée par plusieurs types se modifie une fois pour tous ; les balises d'un type se choisissent dans le référentiel ; une balise d'intervenant est refusée sur un type qui n'a pas l'intervenant pour cible, une balise d'avenant sur un type qui n'est pas un avenant ; une balise de livrable est refusée sur un type qui n'a pas le livrable pour cible (MET-20, à livrer).*

### 8.4 Paramètres

- **ADM-04** — Page de **paramètres** applicatifs, extensible au fil du développement. Le Lot 2 y ajoute, avec un libellé et une validation propres :
  - les **pourcentages par défaut** de frais de gestion et d'éco-participation (part du prix total signé, de 0 à moins de 100 %, 15 % et 3 % à défaut de réglage), appliqués quand ni la carte ni la transaction ne fixent le montant (§5.4.4) ;
  - la **clé API Claude**, en **écriture seule** : une fois enregistrée, elle n'est plus jamais renvoyée en clair ; le champ affiche ses **premiers caractères suivis de points** ;
  - le **modèle Claude** utilisé pour l'analyse du phasage.

  La génération composée (§5.7, à livrer) y ajoute la **durée de recette** par défaut (2 semaines, GEN-13) et le **pourcentage d'acompte** par défaut (30 %, GEN-18).

  Une page **Correspondance HubSpot** règle les **noms propres au portail** (décision §15.12) : noms internes des propriétés personnalisées de la transaction et des contacts, valeurs de la propriété type de contrat qui désignent CE, CC et BC, libellés d'association des quatre rôles (§5.2). Sans réglage, les noms du portail d'ETIC s'appliquent. Les codes internes (CE, CC, BC, rôles métier) ne changent pas, et les propriétés standard de HubSpot ne se règlent pas. Un nom modifié est **vérifié sur le portail** avant d'être enregistré ; si l'app privée n'a pas l'accès nécessaire à cette vérification, le nom est enregistré avec un avertissement.

  *CA : la page permet de modifier chaque paramètre, relu après redémarrage de l'application ; un montant négatif est refusé ; après enregistrement de la clé, ni l'API ni l'écran ni le journal d'audit ne la restituent en clair. Une propriété, une valeur ou un libellé absent du portail est refusé sur son champ ; un nom enregistré s'applique aux lectures HubSpot suivantes sans redémarrage, et chaque modification est journalisée.*

### 8.5 JSON d'étude

- **ADM-05** — **Consultation et édition libre** du JSON d'étude (amendée le 2026-09-18) :
  - blocs affichés **sans indication de provenance** (2026-10-04, interface sobre) : la provenance de chaque bloc reste définie au §5.4 ;
  - champs calculés en lecture seule, recalculés (MET-06) ;
  - fraîcheur (MET-08) et état de la dernière analyse de phasage ;
  - édition de tout bloc, enregistrée après une simple confirmation qui annonce les incohérences que la modification créerait (MET-17) ;
  - déclenchement de la resynchronisation (MET-09) ;
  - suppression de l'étude après confirmation (§5.1.1, 2026-10-05).

  *CA : une édition valide est confirmée, persistée, recalculée et journalisée (NFR-04) ; une édition invalide est rejetée avec un message explicite ; la resynchronisation met à jour les blocs issus de HubSpot et la fraîcheur affichée.*

### 8.6 Phasage et génération depuis l'admin

- **ADM-06** — Depuis la vue d'une étude, un utilisateur `eticdocs.manage` dispose des mêmes actions que la carte : dépôt et suivi du phasage (§5.6), génération des documents d'étude et intervenants (§5.5), export PDF. Les frais (HUB-11) et les taux de rétribution (HUB-12) se fixent depuis la carte ; dans l'admin, ils s'affichent et se corrigent par l'édition libre du JSON (MET-17) (amendé le 2026-10-19). *CA : le parcours de recette du Lot 2 (§13.4) peut être exécuté entièrement depuis l'admin, frais et taux saisis dans le JSON d'étude.*
 
## 9. Modèle de données et stockage

### 9.1 Principes

**Décision** : PostgreSQL porte les **métadonnées, les références et le JSON d'étude** ; le Drive partagé porte les **fichiers**. *Justification : recherche et intégrité côté base, volumétrie et formats natifs côté Drive.* Le schéma détaillé (tables, colonnes, types, index, ERD) est tenu à jour dans **`DATABASE.md`** ; cette section fixe les entités et contraintes de niveau métier.

### 9.2 Entités minimales

| Entité | Rôle | Références clés |
|---|---|---|
| Étude | Unité de travail | Identifiant (unique, dérivé du nom de la transaction — MET-13, §5.1.1), type de contrat, identifiant de transaction HubSpot (unique) |
| JSON d'étude | Source de vérité de suivi | JSONB versionné, rattaché à l'étude (§5.4) |
| Document | Référence d'un fichier | Identifiant Drive, identifiant Drive du PDF exporté, type, étude, intervenant (document intervenant), statut, date de signature (présumée, §15.16), origine (importé ou généré) |
| Type de document | Référentiel configurable, avec des types de référence à code fixe (MET-04 amendée) | Code, famille, rôle destinataire par défaut, template Drive, réception d'avenants, balises employées |
| Balise | Champ à remplir à la génération | Référentiel unique (§15.15) : clé unique, source (donnée préparée par ETIC Docs ou propriété du portail HubSpot), format ; employée par un ou plusieurs types de document |
| Analyse de phasage | Extraction du phasage technique | Étude, PDF source (identifiant Drive et nom), état (PHA-03), résultat, manques, écarts, contextes complémentaires, auteur |
| Paramètre | Réglage applicatif | Clé, valeur ; valeur chiffrée pour un secret (NFR-02) |
| Liaison de compte | Identité de la carte | `hubspot_user_id` ↔ membre ETIC Members (§4.3) |
| Événement d'audit | Traçabilité | Horodatage, acteur, action, cible (NFR-04) |

- **DATA-01** — Le JSON d'étude est stocké en **JSONB** et validé à l'écriture par le schéma Pydantic versionné (MET-07). *CA : aucune écriture ne peut contourner la validation via l'API.*
- **DATA-02** — Des **index** couvrent les champs de recherche : numéro d'étude, dates, intervenants, intervenant d'un document. *CA : les index figurent dans les migrations Alembic ; les filtres de la **liste des études** (période de signature, période de fin, intervenant) et le filtre par intervenant de l'explorateur (ADM-01) s'appuient dessus.*
- **DATA-03** — Statuts de document : `brouillon`, `envoyé`, `signé` (INT-06), extensibles ; les transitions sont contrôlées par une machine à états. Aux Lots 1 et 2, le changement de statut est **manuel**, depuis l'admin, et réservé à `eticdocs.manage` ; un document généré naît `brouillon` (GEN-03). Un document `signé` porte sa **date de signature**, présumée aux Lots 1 et 2 (§15.16). L'automatisation des transitions relève du **Lot 3** (§3.4), qui donnera aussi la date réelle de signature. *CA : toute transition invalide est rejetée ; un document passé à `signé`, ou importé signé, est daté du jour.*

### 9.3 Stockage Drive

Arborescence et répartition fichiers/métadonnées : INT-03 à INT-05 (§6.3).

### 9.4 Rétention

**Décision** (§15.9 tranchée, 2026-09-18) : les études, leurs JSON et leurs documents sont **conservés sans limite de durée** ; aucune purge ni aucun archivage automatique. Seule la suppression d'une étude par un administrateur (§5.1.1, 2026-10-05) retire une étude, son JSON et les références de ses documents ; son dossier Drive reste, ou part à la corbeille si l'administrateur le demande. Les analyses de phasage abandonnées ou appliquées sont conservées pour la traçabilité (PHA-07). *Justification : volumétrie du Drive sans contrainte ; la question sera rouverte au Lot 3 si le besoin apparaît.* L'effacement des données personnelles sur demande reste possible (NFR-05).
 
## 10. Stack technique et déploiement

### 10.1 Décisions de stack

| Domaine | **Décision** | Justification |
|---|---|---|
| Backend | Python 3.12+, **FastAPI**, Pydantic v2, SQLAlchemy 2 + Alembic, pytest | Conventions identiques à ETIC Members : les agents IA travaillent avec les mêmes règles sur les deux projets |
| Conventions | Mêmes conventions de couches et de qualité qu'ETIC Members (référence : `ARCHITECTURE.md`) | Cohérence inter-projets, revue simplifiée |
| Base de données | **PostgreSQL** sur le **même VPS qu'ETIC Members** : base dédiée **`eticdocs`** sur **ETIC Data**, l'instance mutualisée de l'association (`docs/etic-data/README.md`) | Mutualisation de l'infrastructure et des sauvegardes |
| Frontend admin | **React + TypeScript + Vite**, Tailwind CSS, TanStack Query ; servi derrière le reverse proxy existant du VPS sur `docs.etic-insa.com` | Cohérence avec l'admin ETIC Members |
| IA | **API Anthropic** via le SDK Python officiel `anthropic` (§6.6) | Sortie structurée garantie, lecture native des PDF |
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
- **NFR-02** — Les **secrets d'infrastructure** (HubSpot, Google, ETIC Members, base de données, clé de chiffrement) sont fournis par **variables d'environnement**, documentées dans `.env.example` (commenté), jamais commités. **Amendement** (2026-09-18) : les **secrets d'intégration réglés par un administrateur** (clé API Claude, ADM-04) sont stockés en base **chiffrés au repos** avec la **clé de chiffrement dédiée** — distincte du secret de session, comme dans ETIC Members (2026-10-04) —, en **écriture seule** : ni l'API, ni l'admin, ni les logs, ni le journal d'audit ne les restituent en clair — seuls leurs premiers caractères sont affichés. *CA : aucun secret dans l'historique Git ; l'application refuse de démarrer si un secret d'infrastructure requis manque, avec un message explicite ; la valeur stockée en base d'un secret d'intégration n'est pas lisible en clair ; aucune réponse d'API ne la contient.*
- **NFR-03** — **Principe du moindre privilège** : compte de service Google limité au Drive partagé (INT-05), scopes HubSpot limités (INT-02), droits applicatifs à trois niveaux (AUTH-02).
- **NFR-09** — **Anti-rejeu des actions de la carte** : une requête signée de la carte ne peut être rejouée pour déclencher une action non idempotente (génération, dépôt ou application d'un phasage, confirmation de la rétribution). *CA : la même requête signée présentée deux fois → la seconde est rejetée (401) sans effet.*

### 11.2 Journal d'audit

- **NFR-04** — Les **actions sensibles** sont journalisées : import de document, génération et export PDF d'un document, régénération (avec le choix fait), dépôt, analyse, complément, revérification et application d'un phasage, confirmation des taux de rétribution, édition du JSON d'étude, resynchronisation, modification du référentiel des types, modification d'un paramètre (sans la valeur d'un secret), liage de compte, changement de statut d'un document. Chaque entrée comporte : horodatage, acteur, action, cible. Le journal est consultable par un utilisateur `manage` et n'est pas modifiable via l'API. *CA : chaque action listée produit une entrée exacte ; toute tentative de modification d'une entrée est rejetée.*

### 11.3 RGPD

- **NFR-05** — **Minimisation des données personnelles** : ETIC Docs conserve les identifiants de contacts HubSpot et les seuls champs requis par le JSON d'étude et l'acheminement des documents ; pas de réplication massive du CRM. Les **données personnelles des intervenants** (adresse, date de naissance, nationalité, numéro de sécurité sociale) sont lues dans HubSpot au moment de la génération et ne sont **jamais persistées** par ETIC Docs ; elles ne figurent que dans les documents générés, sur le Drive. Aucune donnée issue de HubSpot ni de l'annuaire n'est transmise au fournisseur d'IA (INT-09). La suppression ou la rectification des données personnelles d'un contact sur demande est possible et documentée. *CA : procédure d'effacement documentée et exécutable ; revue des champs personnels stockés consignée dans `DATABASE.md` ; aucune donnée personnelle d'intervenant en base après une génération.*

### 11.4 Résilience et gestion des erreurs

- **NFR-06** — L'indisponibilité de HubSpot, du Drive, d'ETIC Members ou du fournisseur d'IA ne corrompt aucune donnée et produit des **erreurs explicites** ; la carte et l'admin affichent un **état dégradé lisible** (message clair, pas d'écran vide). Une génération interrompue ne laisse ni fichier orphelin ni référence partielle ; une analyse interrompue passe à l'état `echouee`, relançable. *CA : tests simulant l'indisponibilité de chaque service externe ; aucune écriture partielle non signalée.*
- **NFR-07** — Tous les appels externes ont des **timeouts** et des **retries** raisonnables ; les modalités précises relèvent de `ARCHITECTURE.md` et `INTEGRATIONS.md`. *CA : aucun appel externe sans timeout (vérifiable par revue de la couche d'intégration).*

### 11.5 Observabilité

- **NFR-08** — **Logs structurés** (format JSON, niveau configurable) avec identifiant de corrélation par requête ; les erreurs d'intégration sont identifiables par service externe. *CA : une requête peut être suivie de bout en bout dans les logs via son identifiant.*

### 11.6 Performance

**Décision** (§15.10 tranchée, 2026-09-18) : seuils simples, mesurés hors lenteur des services externes :

- **NFR-10** — La carte s'affiche en **moins de 3 s** ; une génération aboutit en **moins de 60 s** ; une analyse de phasage courante aboutit en **moins de 120 s**, la carte n'étant jamais bloquée pendant l'analyse (PHA-03). *CA : mesures consignées lors de la recette du Lot 2 sur une étude de test.*
 
## 12. Charte graphique

- **CHA-01** — Les interfaces (admin web, page de dépôt et carte HubSpot) sont **claires (thème clair)**, modernes et sobres. Couleur d'accent : **orange HubSpot `#FF7A59`**. *CA : revue visuelle ; la couleur d'accent est définie en un point unique (configuration Tailwind pour l'admin et la page de dépôt).*
- **CHA-02** — La carte HubSpot respecte les **composants et contraintes du SDK UI Extensions** ; la charte s'applique dans les limites permises par le SDK. *CA : la carte n'utilise que des composants du SDK UI Extensions.*
 
## 13. Critères d'acceptation

### 13.1 Récapitulatif par domaine — Lot 1

Le Lot 1 est accepté quand : (1) chaque exigence du Lot 1 satisfait son critère d'acceptation ; (2) le scénario de recette bout-en-bout (§13.2) passe sur un environnement de recette.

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

### 13.2 Scénario de recette bout-en-bout — Lot 1

1. Un membre ETIC ouvre la carte sur une transaction de test : son compte HubSpot est rapproché automatiquement par `hubspot_id` (AUTH-04) ou lié via la popup SSO (AUTH-05).
2. Il déclenche « Rafraîchir la synchro » : le JSON d'étude est resynchronisé depuis HubSpot et la fraîcheur affichée est à jour (HUB-04, MET-08, MET-09).
3. Dans l'admin, un utilisateur `manage` importe un PDF et le rattache à l'étude : le fichier apparaît dans le dossier de l'étude nommé selon §5.1.1 (ex. `ETIC Docs/Etudes/0421 - CE`), dans l'explorateur et dans la section adéquate de la carte, avec un lien Drive fonctionnel (ADM-02, INT-03, HUB-01/HUB-02).
4. Un utilisateur `write` crée une étude depuis l'état vide de la carte d'une autre transaction de test et la resynchronise ; la carte ne lui propose pas « Ouvrir l'admin ». Connecté à l'admin, il ne voit que sa page de profil, et tout appel à une route de données de l'admin lui répond 403 (AUTH-02, AUTH-06, AUTH-08, HUB-05).
5. Un utilisateur `read` consulte l'étude depuis la carte sans pouvoir la créer ni la resynchroniser ; connecté à l'admin, il ne voit que sa page de profil, et tout appel à une route de données de l'admin lui répond 403 (AUTH-02, AUTH-06, AUTH-08).
6. Le journal d'audit contient les entrées de liage, de resynchronisation et d'import (NFR-04).
7. HubSpot est rendu indisponible (simulation) : la carte et l'admin affichent un état dégradé explicite, sans corruption de données (NFR-06).

### 13.3 Récapitulatif par domaine — Lot 2

Le Lot 2 est accepté quand : (1) chaque exigence nouvelle ou amendée au Lot 2 satisfait son critère d'acceptation, sans régression des exigences du Lot 1 ; (2) le scénario de recette du Lot 2 (§13.4) passe sur un environnement de recette, avec le vrai portail HubSpot, le vrai Drive et l'API Anthropic.

| Domaine | Exigences nouvelles | Exigences amendées | Sections |
|---|---|---|---|
| Authentification et droits | AUTH-09 | AUTH-01, AUTH-02, AUTH-06, AUTH-08 | §4 |
| Documents et JSON d'étude | MET-16, MET-17, MET-18, MET-19, MET-20 (à livrer) | MET-04 à MET-10, MET-12 | §5.3, §5.4 |
| Génération | GEN-02 à GEN-08 | — | §5.5 |
| Génération composée (2026-10-19, à livrer) | GEN-09 à GEN-19 | MET-04 (types de référence), MET-20, GEN-02, GEN-04, PHA-02, PHA-06, ADM-03, ADM-04 | §5.7 |
| Analyse du phasage | PHA-01 à PHA-07 | PHA-02, PHA-04 à PHA-06 (2026-10-05 : complément hors du PDF) | §5.6 |
| Intégrations externes | INT-08, INT-09 | INT-01 à INT-05 | §6 |
| Carte HubSpot | HUB-07 à HUB-12 | HUB-01, HUB-03 | §7 |
| Interface d'administration | ADM-06 | ADM-01 à ADM-05 | §8 |
| Données | — | DATA-02, DATA-03 | §9 |
| Transverses | NFR-09, NFR-10 | NFR-02, NFR-04 à NFR-06 | §11 |

### 13.4 Scénario de recette bout-en-bout — Lot 2

1. Dans l'admin, un utilisateur `manage` règle les pourcentages de frais par défaut et la clé API Claude ; l'écran n'affiche ensuite que les premiers caractères de la clé (ADM-04, NFR-02).
2. Sur une transaction CE de test **sans intervenant associé**, un utilisateur `write` ouvre la page de dépôt depuis la carte et dépose un phasage planifié en semaines, sans noms ni prix du JEH : l'analyse passe en attente, faute d'intervenant (AUTH-09, PHA-01 à PHA-04).
3. Il associe deux contacts « Intervenant.e » dans HubSpot puis « revérifie » : l'analyse attend la répartition, sans nouvel appel à l'IA ; il saisit la répartition des JEH de chaque phase, l'analyse passe à « prête » (PHA-05).
4. Il consulte l'aperçu et confirme : le JSON porte les phases avec leurs semaines et le prix du JEH de la transaction, les livrables, objectifs, limites et JEH par intervenant ; « Rafraîchir la synchro » ne les modifie pas (PHA-06, MET-09).
5. Il fixe les frais depuis la carte — 15 % de frais de gestion, 200 € d'éco-participation — et retrouve ces montants dans le JSON après « Rafraîchir la synchro » (HUB-11, MET-19). Dans « Gestion intervenants », il ouvre la fenêtre « Rétribution » : un taux de 45 % affiche un avertissement ; il enregistre 55 % pour chaque intervenant (GEN-08, HUB-12). Il génère la proposition commerciale : aucun taux n'est demandé.
6. Il génère la CE puis le RM de l'intervenant : les documents apparaissent au statut `brouillon` dans le dossier de l'étude et dans `Intervenants/<Prénom Nom>`, dans la carte et dans l'explorateur ; il exporte le RM en PDF. Une balise de la CE désigne une propriété du portail HubSpot choisie dans l'admin : le document porte sa valeur, et le libellé de l'option pour une liste de choix (GEN-02, GEN-03, GEN-05, GEN-07, INT-03, HUB-08 à HUB-10).
7. Un template contenant une balise que son type n'emploie pas → génération refusée avec la liste des données manquantes (GEN-04).
8. Dans l'admin, la CE passe à `signé` ; sa régénération depuis la carte demande une confirmation suggérant un avenant ; après confirmation, la CE signée est conservée et une nouvelle CE est créée (DATA-03, GEN-06).
9. Un utilisateur `manage` importe un document en choisissant son statut (ADM-02), puis corrige un livrable dans le JSON : l'enregistrement demande une confirmation, et la correction est journalisée (MET-17, ADM-05).
10. Aucune donnée personnelle d'intervenant n'est présente en base ; le journal d'audit retrace l'ensemble du scénario (NFR-04, NFR-05).
11. Le fournisseur d'IA puis HubSpot sont rendus indisponibles (simulation) : l'analyse passe à `echouee`, la génération est refusée, sans corruption de données (NFR-06, MET-10).
12. **Génération composée** (§5.7, à jouer une fois livrée), sur une étude de 12 phases dont une offerte et une optionnelle, des livrables rattachés à leurs phases et aucun élément à fournir par le client :
    - la PC générée porte ses cartes sur deux diapositives, un échéancier paginé avec ses recettes et ses jalons, et un budget « OFFERT » sur la phase offerte, l'optionnelle hors total ;
    - la diapositive « Livrables clients » est supprimée, et le sommaire et le nombre de pages sont exacts ;
    - la CE, générée avec un acompte de 30 % et un livrable renommé dans la fenêtre de correction, porte l'acompte et le solde en chiffres et en lettres, ainsi que les contacts ETIC. Le JSON est mis à jour ;
    - le PVF porte les livrables validés ;
    - chaque document se retouche dans Slides ou Docs (GEN-09 à GEN-19).
 
## 14. Risques et points de vigilance

| # | Risque | Impact | Mitigation |
|---|---|---|---|
| 14.2 | **Emails HubSpot ↔ ETIC Members** non concordants pour certains membres | Rapprochement automatique impossible | Liage de compte unique par popup SSO (AUTH-05) ; suivi des comptes non liés |
| 14.3 | **Quotas API Google** (Drive, Docs, Slides) | Lenteurs ou erreurs lors des imports, listages et générations | Métadonnées servies depuis PostgreSQL (INT-04), appels minimisés, retries avec backoff (NFR-07) |
| 14.4 | **Dépendance à la fraîcheur du JSON** d'étude | Documents générés sur des données périmées | Synchronisation à l'action (MET-10), resynchronisation exposée (MET-09), fraîcheur visible (HUB-04, ADM-05) |
| 14.5 | VPS **mutualisé** avec ETIC Members | Incidents de ressources croisés entre applications | Limites de ressources dans Docker Compose ; supervision existante du VPS |
| 14.6 | Capacités de l'**API LiveConsent** non validées à ce stade | Remise en cause du choix ou du modèle d'intégration au Lot 3 | Abstraction « fournisseur de signature » (INT-06) : aucun couplage dans les Lots 1 et 2 |
| 14.7 | **Convention de nommage des transactions HubSpot** non respectée (nom ne commençant pas par les 4 chiffres) ou transaction renommée | Numéro d'étude indérivable, création refusée, ou divergence entre le numéro en base et le nom de la transaction | Rejet explicite et message d'invitation à corriger le nom (MET-14) ; pas de renumérotation automatique et signalement de l'écart (MET-15) ; convention de nommage rappelée aux membres |
| 14.8 | **Hallucination de l'IA** : valeur inventée dans les phases, JEH ou livrables | Documents contractuels faux | Sortie conforme à un schéma, manques déclarés plutôt qu'inférés (PHA-02), contrôle de cohérence bloquant (PHA-04), aperçu et confirmation humaine (PHA-06) |
| 14.9 | **Phasages hétérogènes** (structure, niveau de détail) selon les intervenants | Analyses incomplètes fréquentes | Contexte complémentaire (PHA-05) ; modèle de phasage recommandé aux intervenants ; jeu de phasages de test (PHA-02) |
| 14.10 | **Fuite de la clé API** du fournisseur d'IA | Consommation frauduleuse, coûts | Chiffrement au repos, écriture seule, jamais journalisée (NFR-02) ; rotation depuis les paramètres |
| 14.11 | **Transmission du phasage** à un fournisseur d'IA externe | Exposition d'informations confidentielles du client | Seul le phasage est transmis, sans données HubSpot ni annuaire (INT-09) ; conditions de traitement des données du fournisseur à vérifier et consigner dans `INTEGRATIONS.md` |
| 14.12 | **Coût des appels** à l'IA | Dépenses non maîtrisées | Revérification sans appel (PHA-05), une seule analyse ouverte par étude (PHA-03), consommation journalisée (PHA-07) |
| 14.13 | **Mise en page calculée sans rendu** (§5.7) : les API Google ne mesurent pas la place qu'occupe un texte ou un tableau une fois affiché | Débordement d'un cadre, tableau qui sort de sa zone, échéancier mal proportionné | Capacités et plages bornées portées par le template (GEN-10 à GEN-13) ; texte jamais tronqué et diapositive à reprendre nommée (GEN-12) ; recette sur des études de 2 à 15 phases et de 3 à 25 semaines |
| 14.14 | **Template modifié par un membre** qui casse une convention de rendu (ligne modèle, variante, légende des jalons supprimée) (§5.7) | Génération refusée ou document mal composé | Vérification du template à son association au type, qui nomme ce qui manque (GEN-09) ; refus de générer plutôt qu'un document à trous (GEN-04) |
| 14.15 | **Composition en plusieurs requêtes** (§5.7) : la génération ne tient plus en un seul lot de remplacement | Document à moitié composé après un échec, durée accrue | Compensation inchangée, la copie mise à la corbeille sans ligne en base (NFR-06) ; seuil de 60 s maintenu (NFR-10) |
| 14.16 | **Contacts ETIC incomplets** (§5.7) : membre non rattaché à son utilisateur HubSpot, sans téléphone ni photo ; photo à insérer depuis une adresse que Google doit pouvoir atteindre | Génération de la PC ou de la CE refusée ; photo impossible à insérer | Refus qui nomme le membre et l'endroit où corriger (GEN-19) ; mode d'accès de Google à la photo à établir à l'implémentation et à consigner dans `INTEGRATIONS.md` |
 
## 15. Questions « À trancher »

Toutes les questions ouvertes à ce jour sont tranchées ; les décisions figurent dans les sections citées.

| # | Question | Décision |
|---|---|---|
| 15.1 | ~~Source d'attribution du **numéro d'étude** (MET-01)~~ — **tranchée** | Les **4 premiers caractères du nom de la transaction HubSpot** (`dealname`) — voir §5.1, MET-13 à MET-15. Ni séquence interne, ni saisie manuelle. |
| 15.2 | ~~Contenu des sections « Gestion trésorerie » et « Gestion intervenants » au-delà de l'affichage minimal (HUB-02, HUB-03)~~ — **tranchée** (2026-09-18) | « Gestion intervenants » porte les intervenants, leurs JEH, leurs documents et la génération des documents intervenants (HUB-03, HUB-09). « Gestion trésorerie » reste un affichage ; ses actions relèvent du Lot 3 (§7.4). |
| 15.3 | ~~**Statut des documents importés** manuellement (ADM-02, DATA-03)~~ — **tranchée** (2026-09-18) | Choisi **obligatoirement** par l'utilisateur à l'import, dans la liste des statuts, sans valeur présélectionnée (§8.2). |
| 15.4 | ~~Comportement de la carte pour un utilisateur HubSpot **sans compte ETIC Members** (liage refusé ou échoué) (§4.3)~~ — **tranchée** (2026-09-18) | Carte bloquée : message explicite et bouton pour relancer le liage ; aucune donnée affichée. |
| 15.5 | ~~**Répartition champ par champ** du JSON d'étude entre données synchronisées depuis HubSpot et données saisies dans ETIC Docs (§5.4.4)~~ — **tranchée** (2026-09-18) | Aucune saisie manuelle dans le flux courant, édition libre par un administrateur (MET-17). HubSpot, qui fait foi et se corrige à la source : bloc Personnes, identité de l'étude, montants et dates. Carte : frais de gestion et éco-participation fixés (HUB-11, MET-19). Phasage technique analysé par IA : synthèse, phases et leurs intervenants, livrables, éléments client. Génération de la PC : taux de rétribution — amendé le 2026-10-19 : fenêtre « Rétribution » de la carte, comme les frais (GEN-08, HUB-12). Voir §5.4. |
| 15.6 | ~~Procédure de **création d'une étude** et de rattachement à sa transaction (§5.1)~~ — **tranchée** (2026-09-13) | Création depuis la carte par un `write` et depuis l'admin par un `manage` ; trois types de contrat (CE, CC, BC) lus dans `type_de_contrat` ; identifiant à 5 chiffres ou plus pour un BC ; création automatique de la CC d'un BC ; incohérences listées et signalées, corrigées uniquement dans HubSpot. Création automatique : Lot 3. Voir §5.1.1. |
| 15.7 | ~~**Resynchronisation automatique** périodique du JSON, en complément de l'action manuelle (§5.4.4)~~ — **tranchée** (2026-09-18) | Aucune au Lot 2 : synchronisation à l'action (MET-10) et manuelle. Synchronisation automatique étudiée au Lot 3. |
| 15.8 | ~~Valeurs par défaut des frais de gestion et de l'éco-participation et leur lieu de configuration~~ — **tranchée** | Pourcentages du prix total signé réglés dans la page Paramètres (ADM-04) ; le JSON porte des montants, et un montant fixé depuis la carte ou porté par la transaction prime (MET-19, HUB-11). |
| 15.9 | ~~Politique de **rétention et d'archivage** des études clôturées et de leurs documents~~ — **tranchée** (2026-09-18) | Conservation illimitée, sans archivage (§9.4). |
| 15.10 | ~~Objectifs de **performance** chiffrés~~ — **tranchée** (2026-09-18) | Seuils simples : carte < 3 s, génération < 60 s, analyse de phasage < 120 s (NFR-10). |
| 15.11 | ~~Le **phasage technique** est-il un document d'étude ?~~ — **tranchée** (2026-10-05) | Non. Les intervenants l'écrivent et le donnent à ETIC Docs pour compléter les informations de l'étude ; ETIC Docs ne le génère jamais. Il n'a ni type au référentiel (§5.3, MET-04), ni place parmi les documents de l'étude : le PDF déposé est rangé dans le dossier Drive de l'étude et désigné par son analyse, qui en donne le lien (PHA-01). |
| 15.12 | ~~**Noms internes HubSpot propres au portail** : propriétés personnalisées, valeurs du type de contrat et libellés d'association, pour un déploiement dans une autre Junior-Entreprise~~ — **tranchée** (2026-10-05) | Paramétrables dans une page « Correspondance HubSpot » de l'admin (ADM-04), stockés dans les paramètres ; les noms du portail d'ETIC valent par défaut. Codes internes (CE, CC, BC, rôles métier) et propriétés standard de HubSpot inchangés. Vérification sur le portail à l'enregistrement. |
| 15.13 | ~~**Référentiel des types** : seed, archivage, suppression (MET-04, ADM-03)~~ — **tranchée** (2026-10-05) | Aucun type créé d'office : le référentiel est entièrement administré, et aucun traitement n'attend un type particulier (les types de contrat CE, CC, BC d'une étude n'en sont pas). Un type s'**archive** (plus proposé à la génération ni à l'import, toujours visible et filtrable) et se **supprime**, sauf si un document l'utilise encore ; suppression journalisée, balises emportées, template laissé sur le Drive. **Révisée le 2026-10-19** : la base démarre avec des **types de référence**, les natures légales des documents de Junior-Entreprise, à code fixe et insupprimables, auxquelles le code attache leurs comportements propres (fenêtres et vérifications de la PC, de la CE, du BC, du PVF, du PVFR, du RM) ; les types libres restent entièrement administrés. Liste des natures, seed et remise à zéro de la production : §15.19. *Justification : ces besoins propres se multiplient, et ils découlent d'un cadre légal stable depuis des décennies et commun aux Junior-Entreprises ; les rendre configurables coûterait un écran et des erreurs de configuration sans rien rapporter. La mise en page, elle, reste générique (§5.7).* Voir MET-04. |
| 15.14 | ~~**Rattachement des avenants** au document qu'ils complètent~~ — **tranchée** (2026-10-05) | Un avenant se rattache toujours au document d'origine, jamais à un autre avenant, et se numérote parmi ceux du même document (AV1, AV2…). Seul un document signé en reçoit un, si un type d'avenant est lié à son type ; liens configurables, de départ AV → CE, CC, BC et ARM → RM. Avenant importé rattaché comme un avenant généré. Sur un document signé : « + » puis « Faire un avenant ». Voir §5.3, GEN-06. |
| 15.15 | ~~**Balises** : définies par type ou une fois pour tous les types ? Quelles données une balise peut-elle afficher ? (GEN-02, ADM-03)~~ — **tranchée** (2026-10-06) | Un **référentiel unique** de balises, à clé unique, géré dans une page « Balises » de l'admin ; chaque type choisit celles qu'il emploie, et une balise modifiée l'est pour tous ses types. La source est toujours renseignée : donnée préparée par ETIC Docs (JSON d'étude, phasage, annuaire, document d'origine d'un avenant, noms assemblés) ou **propriété du portail HubSpot** de la transaction, de son entreprise, du client, du signataire, du payeur ou de l'intervenant, choisie dans la liste du portail et vérifiée à l'enregistrement (acceptée sur sa forme si HubSpot ne répond pas). Ces propriétés sont lues à la génération sous leur nom du portail, seulement celles que les balises du type désignent, et ne sont ni conservées ni journalisées (MET-18, NFR-05). **Aucune balise n'est créée d'office** : chaque Junior-Entreprise paramètre les siennes ; les balises existantes ne sont pas reprises (la production n'était pas en service). Un type **reçoit des avenants** ou non, dit dès sa création — un avenant naît lié aux types qu'il complète — et réglable ensuite depuis l'avenant comme depuis le type complété (§5.3). Supprimer un type retire ses rattachements, pas les balises. Voir GEN-02, ADM-03. |
| 15.16 | ~~**Date de signature** d'un document signé, à citer dans ses avenants~~ — **tranchée** (2026-10-19) | Tout document **signé** porte sa date de signature, que ses avenants peuvent citer. Tant que la signature passe hors d'ETIC Docs (Lots 1 et 2), cette date est **présumée** : celle du jour où le document passe à `signé`, ou est importé déjà signé ; pour les documents déjà signés, celle de leur passage à `signé` dans le journal, à défaut de leur référencement. Elle n'est ni saisie ni corrigée dans l'interface, qui ne signale pas qu'elle est présumée : elle peut différer de la date réelle, et un avenant qui la cite se relit. *Justification : la date de signature des documents légaux est nécessaire aux avenants ; une date approximative est acceptable jusqu'au Lot 3, où la signature électronique (§6.4) donnera la date réelle.* Voir DATA-03, §5.3. |
| 15.17 | ~~**Phases offertes et optionnelles** : comptent-elles dans les totaux et dans la cohérence avec la transaction ? (§5.7)~~ — **tranchée** (2026-10-19) | Deux notions. Une phase **offerte** est comptée dans les JEH, les JEH par intervenant et la rétribution, mais facturée 0 €, et s'affiche « OFFERT » au budget. Une phase **optionnelle** n'entre dans aucun total et se présente à part. La cohérence avec HubSpot ne porte que sur les phases facturées. Voir GEN-16. |
| 15.18 | ~~**Recettes et jalons** : quelles phases se terminent par un livrable, quelle durée de recette ? (§5.7)~~ — **tranchée** (2026-10-19) | Chaque livrable est **rattaché à la phase** qui le produit, extrait du phasage et corrigeable. Une recette suit chaque phase qui livre, de 2 semaines par défaut (paramètre), et la durée de l'étude l'inclut. Voir GEN-13, GEN-16. |
| 15.19 | ~~**Types de référence** : lesquels semer, avec quoi, et que deviennent les données de production ? (MET-04)~~ — **tranchée** (2026-10-19) | **Quinze natures** sont semées (table de MET-04) : PC, NDA, CE, CC, BC, AVCE, AVCC, AVBC, CER, BCR, PVFR, PVF, RM, ARM et RMR. **Un avenant par document d'origine**, parce que chaque document a son propre template d'avenant ; les ruptures sont des natures à part, avenants de leur document d'origine. Elles sont semées avec leurs liens d'avenant de départ, **sans template ni balise**, que l'admin associe ensuite. Un type peut porter un **template propre au type de contrat** de l'étude, retenu à la génération (le RM et ses avenants sous BC). Les factures (FA, FI, FS) restent des types libres. Un **PVFR désigne un livrable** (MET-20) par un identifiant stable que porte chaque livrable du JSON. **Remise à zéro de la production** au déploiement des types de référence : sont effacés les documents, types, balises, études, JSON, analyses de phasage, incohérences, le journal d'audit, les liaisons de comptes, les sessions et les jetons ; seuls les **paramètres** sont gardés, et les fichiers du Drive ne sont pas touchés. Vider le journal d'audit est une **exception unique** à NFR-04 : elle est faite par la migration, sous le rôle propriétaire de la base, et le rôle de l'application garde son absence de droit de suppression sur le journal. Chacun se reconnecte à l'admin et refait la liaison de la carte, et les études se recréent à l'ouverture de la carte. *Justification : rien en production n'était encore réellement utilisé ni paramétré ; repartir d'une base vide évite de convertir des types d'essai en types de référence.* Voir MET-04, MET-20. |
 
## 16. Glossaire

| Terme | Définition |
|---|---|
| Junior-Entreprise | Association étudiante réalisant des études rémunérées pour des clients |
| Étude | Prestation réalisée par ETIC pour un client ; correspond à une transaction HubSpot ; identifiée par un identifiant dérivé du nom de la transaction (MET-13, §5.1.1) |
| JEH | Journée Étude Homme : unité de valorisation des études (prix de phase = nb JEH × prix unitaire du JEH) |
| PC | Proposition commerciale — document commercial, destinataire « Client » |
| NDA | Accord de confidentialité entre ETIC et le client, engageant ETIC et tous ses membres — document contractuel, destinataire « Signataire » |
| CE | Convention d'étude — document contractuel, destinataire « Signataire » |
| CC | Convention cadre — document contractuel, destinataire « Signataire » |
| BC | Bon de commande — document contractuel, destinataire « Signataire » |
| AV | Avenant à une convention d'étude ou à un bon de commande — document contractuel, destinataire « Signataire » ; remplacé le 2026-10-19 par AVCE, AVCC et AVBC (MET-04 amendée) |
| AVCE, AVCC, AVBC | Avenant à la convention d'étude, à la convention cadre, au bon de commande — un template par document d'origine |
| CER, BCR, RMR | Ruptures : avenant de rupture de la CE, bon de commande de rupture, avenant de rupture du RM — avenants de leur document d'origine |
| RM | Récapitulatif de mission — document intervenant : phases, JEH et rétribution d'un intervenant |
| ARM | Avenant au récapitulatif de mission — document intervenant |
| FA / FI / FS | Factures d'acompte / intermédiaire / de solde — destinataire « payeur » ; générées par Pennylane, seulement référencées par ETIC Docs |
| Document intervenant | Document rattaché à une étude et à l'un de ses intervenants (MET-16) |
| Phasage technique | Document rédigé par l'intervenant, qui n'est pas un document d'étude (§15.11), décrivant les phases (JEH, semaines), les livrables, les objectifs et les limites ; source du contenu technique du JSON (§5.6) |
| Analyse de phasage | Extraction, par l'IA, du contenu structuré d'un phasage technique, suivie d'un contrôle de cohérence et d'une confirmation humaine (§5.6) |
| Manque | Information attendue que l'IA déclare absente du phasage au lieu de l'inventer (PHA-02) |
| Contexte complémentaire | Texte d'au plus 1000 caractères fourni par l'utilisateur pour lever un manque ou corriger une information d'une analyse (PHA-05) |
| Page de dépôt | Page de `docs.etic-insa.com`, ouverte depuis la carte par un lien signé à usage unique, pour déposer un phasage (AUTH-09) |
| Taux de rétribution | Pourcentage du prix du JEH facturé au client reversé à un intervenant, fixé dans la fenêtre « Rétribution » de la carte (GEN-08, HUB-12) et imprimé par le RM et l'ARM |
| Transaction | Objet HubSpot représentant une affaire ; support de la carte ETIC Docs ; une transaction ↔ une étude |
| Libellé d'association | Étiquette HubSpot qualifiant le rôle d'un contact vis-à-vis d'une transaction (§5.2) |
| Carte HubSpot / UI Extension | Composant React affiché sur la fiche Transaction, communiquant avec le backend via `hubspot.fetch()` |
| `hubspot.fetch()` | Mécanisme d'appel HTTP des UI Extensions : requêtes signées par HubSpot, signature vérifiée par le backend ; limité à 1 Mo par requête |
| App privée HubSpot | Application interne au portail HubSpot, porteuse des scopes d'accès à l'API |
| JSON d'étude | Document structuré (JSONB, schéma Pydantic versionné) servant de source de vérité de suivi d'une étude (§5.4) |
| Balise | Champ `{{cle}}` d'un template, rempli à la génération depuis sa source (GEN-02) |
| Rendu | Composition générique du catalogue (tableau à lignes répétées, grille de cartes, diapositive répétée, échéancier, bloc conditionnel) qu'une balise applique à une liste, quel que soit le type de document (GEN-09) |
| Bloc conditionnel | Partie d'un template gardée ou supprimée selon une condition, comme une liste vide ou un client particulier (GEN-14) |
| Type de référence | Type de document d'une nature légale (PC, CE, RM…), créé d'office, à code fixe et insupprimable, porteur des comportements propres à cette nature (MET-04 amendée) |
| Nature | L'une des quinze natures de document d'étude que le code connaît (PC, NDA, CE, CC, BC, AVCE, AVCC, AVBC, CER, BCR, PVFR, PVF, RM, ARM, RMR) ; elle fixe le code, la famille et la cible de son type de référence (MET-04 amendée) |
| Cible | Ce qu'un document désigne en plus de son étude : rien, un intervenant (MET-16) ou un livrable (MET-20) ; fixée par la nature, ou par la famille pour un type libre |
| Document de livrable | Document rattaché à une étude et à l'un de ses livrables, par l'identifiant du livrable : le PVFR (MET-20) |
| Phase offerte | Phase réalisée et comptée dans les JEH, mais facturée 0 € (GEN-16) |
| Ligne modèle | Ligne d'un tableau de template, porteuse de balises d'élément, reproduite pour chaque élément d'une liste (GEN-10) |
| Variante | Version d'une diapositive de template prévue pour une capacité donnée (par exemple 4 ou 10 cartes), parmi lesquelles la génération choisit (GEN-11) |
| Échéancier | Tableau des phases et des recettes d'une étude dans le temps, avec les jalons de livrable (GEN-13) |
| Phase optionnelle | Phase proposée au client en plus de la prestation de base, hors de tout total, présentée avec le style « option » (GEN-16) |
| Recette (d'un livrable) | À ne pas confondre avec la recette du logiciel (§13). Période de validation et de correctifs d'un livrable par le client, qui suit la phase qui le produit (GEN-13) |
| PVF | Procès-verbal de fin d'étude — liste les livrables validés par le client |
| PVFR | Procès-verbal de fin de recette — valide un livrable à la fin de sa recette ; pièce de validation citée par le PVF |
| Template | Modèle Google Docs/Slides stocké dans `ETIC Docs/Templates` |
| Drive partagé | Espace Google Drive « ETIC Docs » (100 To) détenu par l'organisation, accessible au compte de service |
| Compte de service | Identité technique Google utilisée par le backend pour accéder au Drive partagé |
| ETIC Members | Application de gestion des membres et des droits ; fournit le SSO (`docs/etic-members/AUTHENTICATION.md`) et l'API annuaire (`docs/etic-members/DIRECTORY_API.md`) |
| SSO | Authentification unique portée par ETIC Members |
| JSONB | Type PostgreSQL de stockage JSON binaire, indexable |
| Socle | Lot 1 : fondations techniques et fonctionnelles d'ETIC Docs |
| Lot 2 | Documents d'étude, documents intervenants et leur génération, dont la génération composée, analyse du phasage technique (§3.2) |
| Lot 3 | Signature, trésorerie, automatisations, recherche vectorielle, choix du fournisseur d'IA (§3.4) |
| Claude | Modèle d'IA d'Anthropic, utilisé pour l'analyse du phasage technique (§6.6) |
| LiveConsent | Prestataire de signature électronique retenu pour le Lot 3 |
| Pennylane | Outil de comptabilité et de facturation ; génère les factures, hors ETIC Docs |
