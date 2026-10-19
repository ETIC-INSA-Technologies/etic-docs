# Recette de bout en bout — Lot 2

> Écrit pour celui qui joue la recette sur le portail, le Drive et l'API réels.

Fiche de passage du scénario `CAHIER_DES_CHARGES.md` §13.4, à jouer **sur l'environnement de
recette avec le vrai portail HubSpot, le vrai Drive partagé et l'API Anthropic**. Les onze étapes
sont celles du cahier, dans son ordre ; ce document leur ajoute ce qu'il faut préparer, ce qu'on
doit voir exactement, et où le vérifier.

Le Lot 2 est accepté quand les onze étapes passent sans régression du Lot 1 (§13.3). Une étape qui
échoue se consigne dans sa colonne **Constaté** : la fiche sert de trace, pas de formalité.

## 0. À préparer avant de commencer

Rien de tout ceci n'est dans le dépôt — sans l'un de ces points, la recette s'arrête à l'étape 1
ou 2, et pas toujours avec un message qui désigne la bonne cause.

| # | À faire | Où | Pourquoi, et ce qu'on voit si c'est oublié |
|---|---|---|---|
| 0.1 | Activer l'**API Google Docs** et l'**API Google Slides** | Console Google Cloud, projet du compte de service, « API et services activés » | Ce n'est **pas** une affaire de scope : sans activation, l'appel répond `403 accessNotConfigured` alors que les droits sont corrects. ETIC Docs le remonte en « Google Drive indisponible » — un message qui envoie chercher au mauvais endroit. L'API Drive, déjà active pour le Lot 1, ne suffit pas |
| 0.2 | Vérifier que le compte de service est **« Gestionnaire de contenu »** du Drive partagé | Partage du Drive partagé | Copier, modifier et mettre à la corbeille lui suffisent. **Ne pas** le passer « Gestionnaire » : ce rôle n'est exigé que par `files.delete`, qu'ETIC Docs n'appelle jamais (GEN-06 met à la corbeille, donc reste récupérable) |
| 0.3 | Déposer au moins un **template** dans `Templates` du Drive partagé | Drive partagé, sous le dossier racine | Un Google Doc ou un Google Slides : le rattachement refuse tout autre type de fichier. Pour l'étape 7, prévoir en plus un template qui porte une balise `{{…}}` que son type n'emploie **pas** (une clé absente du référentiel, ou présente mais non choisie dans l'onglet Balises du type) |
| 0.4 | Enregistrer une **clé API Claude** dans les paramètres de l'admin | Admin → Paramètres | La suite de tests tourne sur l'implémentation factice, sans réseau : aucun appel réel n'a encore eu lieu. Sans clé, l'analyse est refusée avec un message invitant à la renseigner — c'est le comportement attendu, pas la recette |
| 0.5 | Choisir une **transaction CE de test** et une **transaction de type différent**. La CE porte son nombre de JEH et son montant (total signé sans frais, ou montant, frais de gestion et éco-participation), **aucun contact « Intervenant.e »** au départ, et deux contacts intervenants prêts à être associés | Portail HubSpot 8632125 | L'étape 2 attend l'écart « aucun intervenant » ; l'étape 3 associe les deux contacts, ce qui exige la saisie de la répartition. Sans nombre de JEH ni montant, le prix du JEH ne se déduit pas : écart « Prix du JEH » |
| 0.6 | Préparer un **PDF de phasage technique** rédigé sur le modèle de l'association : phases planifiées en semaines (`Start_week`, `Last_week`), JEH par phase, livrables — **sans** noms d'intervenants ni prix du JEH, comme un vrai phasage | — | C'est ce que l'analyse doit savoir lire depuis l'amendement du 2026-10-05 : ce qu'un phasage n'écrit pas est repris de la transaction |
| 0.7 | Créer les **types de documents** (PC, CE, RM et AV au moins) ; sur la page de la CE, onglet Avenants, indiquer qu'elle **reçoit des avenants** et choisir AV (ou, depuis AV, choisir la CE) — sans ce lien, l'étape 8 ne suggère aucun avenant. Puis les **balises** de leurs templates : Admin → Balises pour les définir, puis, sur la page de chaque type, onglet Balises, « Comparer au template » et ajouter celles qui manquent. Parmi elles, une balise de la CE sur une **propriété du portail HubSpot** hors catalogue — de préférence une **liste de choix** de la transaction ou de l'entreprise, renseignée sur la transaction de test, et **pas** `type_de_contrat` ni une propriété que la resynchronisation lit (l'étape 6 la vide) —, choisie dans la liste que l'écran propose. Le RM compte une balise de source `intervenant.taux_retribution` : c'est elle qui fait attendre au RM le taux fixé à l'étape 5 | Admin → Types de documents, Admin → Balises | Aucune balise n'est créée d'office (cahier §15.15) : sans elles, la génération des étapes 5 et 6 est refusée, chaque clé du template étant une balise que le type n'emploie pas. Si la liste des propriétés d'**entreprise** ne s'affiche pas alors que celles de la transaction s'affichent, c'est le point 14 de `INTEGRATIONS.md` §7 |

Aucun scope OAuth supplémentaire, aucune nouvelle variable d'environnement : `GOOGLE_*`,
`HUBSPOT_*` et le reste sont ceux du Lot 1.

## 1 à 11 — Le scénario

### 1. Paramètres et clé API — ADM-04, NFR-02

**Faire** — En `manage`, dans Admin → Paramètres : vérifier les pourcentages de frais par
défaut (15 % et 3 %), enregistrer la clé API Claude, laisser le modèle sur sa valeur par défaut.

**Attendu** — Les frais par défaut se règlent **en pourcentage du prix total signé** ; 100 % ou
plus est refusé avant envoi. Après enregistrement, l'écran n'affiche plus la clé mais ses **six premiers
caractères suivis de `…`** ; recharger la page ne la fait pas réapparaître. Le journal d'audit
porte `parametre.modification` **sans la valeur de la clé**.

**Constaté** —

### 2. Dépôt d'un phasage et écart nommé — AUTH-09, PHA-01 à PHA-04

**Faire** — Sur la transaction CE de test, ouvrir la carte en `write`, cliquer « Déposer le
phasage », déposer dans la fenêtre le PDF de phasage (0.6), la transaction n'ayant encore aucun
intervenant, puis fermer la fenêtre. Ajouter éventuellement un contexte complémentaire (1000
caractères au plus).

**Attendu** — La page de dépôt (`/phasage/depot`) s'affiche **dans une fenêtre HubSpot**, **sans
passer par l'authentification de l'admin** ; une fenêtre blanche signale un refus d'iframe
(`frame-ancestors` de `frontend/nginx.conf`, `permittedUrls.iframe` de la carte). À la fermeture,
la carte relit l'état sans autre clic. L'analyse passe par « Analyse en cours », puis s'arrête sur
**« En attente de correction »** avec l'écart **nommé** : aucun contact « Intervenant.e » sur la
transaction. Ni le prix du JEH ni les noms absents du phasage ne sont signalés comme manques. Si
l'analyse s'arrête d'abord sur **« Informations manquantes »** (par exemple des limites de l'étude
qu'un phasage réel n'écrit que par livrable), ce n'est pas un échec : les manques passent avant
le contrôle avec HubSpot ; un contexte complémentaire les lève, et l'écart « aucun intervenant »
apparaît ensuite.
L'audit porte `phasage.depot` puis `phasage.analyse` (et `phasage.contexte` si un contexte a été
saisi). Le PDF est rangé dans le dossier Drive de l'étude mais **n'est pas un document
d'étude** : il n'apparaît pas dans la liste « Documents d'étude » de la carte ni dans
l'explorateur de l'admin (aucun `document.import`) ; il s'ouvre par le lien que portent la
section phasage de la carte et l'écran phasage de l'étude dans l'admin.

**À noter au passage** — la durée de l'appel (NFR-10 borne à 120 s), la consommation rendue, si
le résultat déclare des **manques**, et si les **semaines** de chaque phase ont été lues (elles
apparaîtront dans l'aperçu, étape 4).

**Constaté** —

### 3. Revérification et répartition, sans nouvel appel — PHA-05

**Faire** — Associer les deux contacts à la transaction dans HubSpot avec le libellé
« Intervenant.e », puis « Revérifier » depuis la carte. Saisir ensuite la répartition des JEH :
d'abord avec une phase dont la somme est fausse, puis juste.

**Attendu** — Après revérification, l'analyse reste **« En attente de correction »**, écart
« Répartition des JEH entre les intervenants », et la carte propose la saisie : une ligne par
phase avec ses JEH, un champ par intervenant, nommé. Une somme fausse est refusée **en nommant la
phase** ; une répartition juste fait passer l'analyse à **« Prête à appliquer »**. Aucun appel à
l'IA dans les deux cas : la durée est immédiate et la consommation journalisée n'augmente pas.
L'audit porte `phasage.reverification` puis `phasage.repartition`. *Variante* : avec un seul
intervenant associé, la revérification suffit — il reçoit tous les JEH, sans saisie.

**Constaté** —

### 4. Aperçu, application, et résistance à la resynchronisation — PHA-06, MET-09

**Faire** — Consulter l'aperçu, confirmer l'application. Puis déclencher « Rafraîchir la synchro ».

**Attendu** — Le JSON de l'étude porte les phases avec leurs **semaines** et le **prix du JEH de
la transaction**, les livrables, les objectifs, les limites et les **JEH par intervenant** saisis
à l'étape 3. Les dates des phases sont **vides tant que la transaction n'a pas de date de
signature** ; renseignée, la semaine 1 commence le lundi qui suit la signature et chaque phase
finit le vendredi de sa dernière semaine. La resynchronisation **ne modifie pas** les blocs du
phasage : elle n'écrit que l'identité de l'étude, le bloc Personnes, `transaction` et `dates` —
et, si elle apporte la date de signature, les dates calculées des phases. L'audit porte
`phasage.application` puis `json.resynchronisation`.

**Constaté** —

### 5. Frais de l'étude, rétribution des intervenants, proposition commerciale — HUB-11, HUB-12, MET-19, GEN-08

**Faire** — Dans « Documents d'étude », ouvrir « Frais » : 15 % de frais de gestion, 200 €
d'éco-participation, enregistrer. « Rafraîchir la synchro », puis rouvrir « Frais ».

**Attendu** — Pendant la saisie, chaque frais affiche son équivalent dans l'autre unité. Après
enregistrement et resynchronisation, les deux montants en euros sont inchangés, et le JSON
d'étude (admin) les porte dans `transaction` et `frais_saisis`. L'audit porte `frais.fixation`.

**Faire** — Avant tout taux, générer le RM d'un intervenant depuis sa ligne : la génération doit
être refusée. Puis, dans « Gestion intervenants », ouvrir « Rétribution » : descendre un taux à
45 %, lire l'avertissement, le remonter à 55 %, fixer 55 % pour chaque intervenant, enregistrer.
Rouvrir la fenêtre.

**Attendu** — Le RM sans taux est refusé, la donnée manquante renvoyant à la fenêtre
« Rétribution ». La fenêtre liste les deux intervenants. Le pas est de **1 %**. Hors de la
fourchette **50–60 %**, un avertissement s'affiche sans bloquer. À la réouverture, les taux sont
pré-remplis. L'audit porte `retribution.confirmation`.

**Faire** — Générer la proposition commerciale.

**Attendu** — Aucun taux n'est demandé : la PC affiche le prix, pas la part de chaque JEH qui
revient à l'intervenant (GEN-08, amendé le 2026-10-19). L'audit porte `document.generation`.

**Constaté** —

### 6. CE, récapitulatif de mission et export PDF — GEN-02, GEN-03, GEN-05, GEN-07, INT-03, HUB-08 à HUB-10

**Faire** — Générer la CE, puis le RM de l'intervenant. Exporter le RM en PDF.

**Attendu** — Les deux documents sont au statut **`brouillon`**. La CE est dans
`Etudes/<identifiant> - CE`, le RM dans `Etudes/<identifiant> - CE/Intervenants/<Prénom Nom>`.
Les deux apparaissent dans l'explorateur de l'admin **et** dans la carte, le RM sous son
intervenant. Le PDF apparaît **à côté** du RM, lien fonctionnel. Le RM porte l'identité de
l'intervenant — civilité, adresse, date de naissance, nationalité, numéro de sécurité sociale —
alors qu'**aucune de ces données n'entre en base** (vérifié à l'étape 10).

**À noter au passage** — deux façons d'écrire une balise de travers, toutes deux traitées :
une balise **espacée** (`{{ numero_etude }}`) est remplacée comme la forme serrée ; une balise
**coupée en deux** par un changement de mise en forme (une moitié en gras) ne peut pas être
remplacée, et la génération est alors **refusée** en la nommant, la copie partant à la corbeille
— que la balise soit écrite serrée (`{{numero_etude}}`) ou espacée. Si ce refus tombe, la
correction est dans le template : réécrire la balise d'un seul trait. Seule limite : une balise
coupée à un endroit **et** intacte à un autre du même document n'est pas détectée (Google
remplace l'occurrence intacte) — relire le document produit si le template répète ses balises.

**À faire aussi — balise sur une propriété du portail** (GEN-02, cahier §15.15) — Dans la CE,
retrouver la balise créée en 0.7 sur une propriété HubSpot. **Attendu** : elle porte la valeur de
la transaction de test telle que HubSpot l'affiche — pour une liste de choix, le **libellé** de
l'option (« Madame »), jamais sa valeur interne (« mme ») ; une date en français, un montant en
euros si c'est le format choisi. Puis vider la propriété dans HubSpot et régénérer : la génération
est **refusée**, la propriété nommée parmi les données manquantes. La remettre avant l'étape 8.

**Constaté** —

### 7. Refus sur données manquantes — GEN-04

**Faire** — Sur le type de document préparé en 0.3 (un template qui porte une balise que le type
n'emploie pas), tenter la génération.

**Attendu** — Génération **refusée**, avec la **liste des données manquantes** : pour chacune, ce
qui manque et où le corriger. **Rien n'a été créé sur le Drive** : le refus précède la copie du
template, il n'y a donc rien à chercher dans la corbeille. La compensation NFR-06 couvre l'autre
moitié du parcours — un échec **après** la copie (remplissage, référencement, export) met la copie
à la corbeille et annule la transaction.

La donnée manquante nomme la balise et dit de l'**ajouter aux balises du type**, ou de la retirer
du template. Une balise a toujours une source depuis le 2026-10-06 (cahier §15.15) : la faute
« balise sans source » n'existe plus.

Deux fautes symétriques, à ne pas confondre : une clé du template **que le type n'emploie pas**
refuse le document (ici) ; une balise **employée par le type mais absente du template** ne refuse
rien **si sa donnée est présente**, et se journalise (étape 6) — une balise employée est résolue
même absente du template, donc refuse le document si sa donnée manque. L'onglet Balises du type
montre les deux à l'avance (« Comparer au template »).

**Constaté** —

### 8. Régénération d'un document signé — DATA-03, GEN-06

**Faire** — Dans l'admin, passer la CE au statut `envoyé`, puis `signé` (le passage direct est
refusé). Depuis la carte, demander sa régénération, lire la confirmation, confirmer.

**Attendu** — La confirmation **suggère un avenant** plutôt qu'une régénération. Après
confirmation, la CE signée est **conservée** (elle n'est ni écrasée ni mise à la corbeille) et une
**nouvelle** CE est créée au statut `brouillon`. À comparer : régénérer un `brouillon` le remplace
sans confirmation, et l'ancien part à la corbeille — donc reste récupérable.

**Constaté** —

### 9. Import avec statut, puis correction du JSON — ADM-02, MET-17, ADM-05

**Faire** — En `manage`, importer un document en **choisissant son statut** (le statut est
obligatoire, il n'a plus de valeur par défaut). Puis corriger un livrable dans l'éditeur de JSON
de l'étude et enregistrer.

**Attendu** — L'enregistrement demande une **confirmation légère**, qui annonce les incohérences
que la correction créerait s'il y en a — écart avec HubSpot, ou contrôle de cohérence du phasage
en échec. On peut confirmer malgré tout : l'incohérence rejoint alors la liste, et une
resynchronisation ultérieure la lève. L'audit porte `document.import` puis `json.edition`.

**Constaté** —

### 10. Aucune donnée personnelle en base, audit complet — NFR-04, NFR-05

**Faire** — Après l'étape 6, interroger la base : chercher dans `documents`, `etudes_json` et
`evenements_audit` l'adresse, la date de naissance, la nationalité et le numéro de sécurité
sociale de l'intervenant. Puis relire le journal d'audit du scénario.

**Attendu** — **Aucune** de ces données n'est présente : le JSON ne garde de l'intervenant que son
identifiant de contact et son taux de rétribution (MET-18). Elles ne figurent que dans les
documents générés, sur le Drive. Le journal retrace l'ensemble du scénario avec un identifiant de
corrélation par requête.

**À vérifier aussi** — `analyses_phasage` ne porte **aucun nom de personne** : son `resultat` ne
cite aucun intervenant, `complement` et `repartition` ne gardent que des identifiants de contact
(amendement du 2026-10-05, migration `0019`). Seul un contexte complémentaire rédigé par un
membre pourrait en citer un (`DATABASE.md` §10, étape 5 *bis*).

Et la valeur de la propriété HubSpot que porte la balise de l'étape 6 n'est **nulle part** en base
ni dans le journal : seul son nom figure, dans `balises.source` (cahier §15.15, `DATABASE.md` §10).

**Constaté** —

### 11. Indisponibilités — NFR-06, MET-10

**Faire** — Rendre l'IA indisponible (clé révoquée, ou réseau coupé vers l'API), déposer un
phasage. Puis rendre HubSpot indisponible et tenter une génération, un import et une
resynchronisation.

**Attendu** — L'analyse passe à **« Échouée »**, avec un message qui dit que le fournisseur d'IA
est injoignable. HubSpot injoignable, **toute action est refusée** en le disant — génération,
import, rétribution : l'import ne fait plus exception (§5.1.1 amendée le 2026-09-24). La
consultation, elle, reste possible. Aucune donnée corrompue, aucun document à moitié créé.

**Constaté** —

## Ce que la recette doit constater, sans que ce soit un verdict

Cinq points que seuls les services réels peuvent dire. Ils n'entrent pas dans l'acceptation,
mais leur réponse peut changer du code.

| # | Point | Où on le voit |
|---|---|---|
| 1 | **Réflexion adaptative avec sortie structurée** dans un même appel : le SDK les accepte tous deux, rien n'a prouvé qu'ils cohabitent | Étape 2. Un refus arriverait en `400` |
| 2 | **Plafond de jetons de sortie** face à un long phasage : `max_tokens` est à 16 000. La troncature **est** détectée (`stop_reason == "max_tokens"` → résultat marqué tronqué) — reste à savoir si elle survient | Étape 2, sur le PDF le plus fourni |
| 3 | **Lecture de la planification** d'un vrai phasage : les colonnes `Start_week` / `Last_week` du récapitulatif deviennent-elles les semaines de chaque phase, sans conversion en dates ni manque déclaré ? | Étapes 2 et 4. Des semaines manquées laissent la phase « Informations manquantes » ; à corriger par un contexte complémentaire, puis dans le prompt si cela se répète |
| 4 | **Balise coupée par la mise en forme** : `replaceAllText` ne remplace que ce qui est contigu, et la génération refuse plutôt que de livrer un document à trous. Reste à voir si de vrais templates déclenchent ce refus | Étape 6 |
| 5 | **Propriétés du portail sous les scopes accordés** : définitions et lecture groupée des **entreprises** sous le seul `crm.objects.companies.read`, et comportement d'une propriété **sensible** choisie pour une balise (absente de la liste, ou vide à la lecture) — `INTEGRATIONS.md` §7, point 14 | Préparation 0.7 et étape 6 |

## Limites connues, à ne pas confondre avec un échec

- **Deux générations simultanées** du même document sur la même étude créent **deux brouillons** :
  ni verrou ni contrainte d'unicité ne les départage (`DATABASE.md` §4.5). Non fermé, sans
  corruption. Si la recette le rencontre, c'est cette limite, pas un défaut nouveau.
- **Aucune route ne supprime un document** : la corbeille du Drive et le statut en tiennent lieu.
- **Conditions de traitement des données par Anthropic** : dues avant la mise en service
  (`INTEGRATIONS.md` §7, point 11), indépendantes de cette recette.
