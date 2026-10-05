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
| 0.3 | Déposer au moins un **template** dans `Templates` du Drive partagé | Drive partagé, sous le dossier racine | Un Google Doc ou un Google Slides : le rattachement refuse tout autre type de fichier. Pour l'étape 7, prévoir en plus un type de document dont le référentiel déclare une balise **sans source** — la faute est dans le référentiel, pas dans le fichier |
| 0.4 | Enregistrer une **clé API Claude** dans les paramètres de l'admin | Admin → Paramètres | La suite de tests tourne sur l'implémentation factice, sans réseau : aucun appel réel n'a encore eu lieu. Sans clé, l'analyse est refusée avec un message invitant à la renseigner — c'est le comportement attendu, pas la recette |
| 0.5 | Choisir une **transaction CE de test** et une **transaction de type différent**, avec un contact intervenant à associer en cours de route | Portail HubSpot 8632125 | L'étape 2 exige un phasage qui cite un intervenant **non encore associé** ; l'étape 3 l'associe |
| 0.6 | Préparer un **PDF de phasage technique réel** citant plusieurs phases, leurs livrables et des intervenants nommés | — | C'est le seul moyen d'éprouver la règle de rapprochement des noms sur autre chose qu'un jeu de test |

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
phasage », déposer dans la fenêtre le PDF de phasage (0.6) qui cite un intervenant non associé,
puis fermer la fenêtre. Ajouter éventuellement un contexte complémentaire (1000 caractères au
plus).

**Attendu** — La page de dépôt (`/phasage/depot`) s'affiche **dans une fenêtre HubSpot**, **sans
passer par l'authentification de l'admin** ; une fenêtre blanche signale un refus d'iframe
(`frame-ancestors` de `frontend/nginx.conf`, `permittedUrls.iframe` de la carte). À la fermeture,
la carte relit l'état sans autre clic. L'analyse passe par « Analyse en cours », puis s'arrête sur
**« En attente de correction »** avec l'écart **nommé** : le ou les intervenants cités que la
transaction n'associe pas. L'audit porte `phasage.depot` puis `phasage.analyse` (et
`phasage.contexte` si un contexte a été saisi).

**À noter au passage** — la durée de l'appel (NFR-10 borne à 120 s), la consommation rendue, et si
le résultat déclare des **manques**.

**Constaté** —

### 3. Revérification sans nouvel appel — PHA-05

**Faire** — Associer le contact manquant à la transaction dans HubSpot, puis « Revérifier » depuis
la carte.

**Attendu** — L'analyse passe à **« Prête à appliquer »**. Aucun appel à l'IA : la durée est
immédiate et la consommation journalisée n'augmente pas. L'audit porte
`phasage.reverification`.

**Constaté** —

### 4. Aperçu, application, et résistance à la resynchronisation — PHA-06, MET-09

**Faire** — Consulter l'aperçu, confirmer l'application. Puis déclencher « Rafraîchir la synchro ».

**Attendu** — Le JSON de l'étude porte les phases, les livrables, les objectifs, les limites et
les **JEH par intervenant**. La resynchronisation **ne les modifie pas** : elle n'écrit que
l'identité de l'étude, le bloc Personnes, `transaction` et `dates`. L'audit porte
`phasage.application` puis `json.resynchronisation`.

**Constaté** —

### 5. Frais de l'étude, puis fenêtre de rétribution — HUB-11, MET-19, GEN-08

**Faire** — Dans « Documents d'étude », ouvrir « Frais » : 15 % de frais de gestion, 200 €
d'éco-participation, enregistrer. « Rafraîchir la synchro », puis rouvrir « Frais ».

**Attendu** — Pendant la saisie, chaque frais affiche son équivalent dans l'autre unité. Après
enregistrement et resynchronisation, les deux montants en euros sont inchangés, et le JSON
d'étude (admin) les porte dans `transaction` et `frais_saisis`. L'audit porte `frais.fixation`.

**Faire** — Générer la proposition commerciale. Dans la fenêtre de rétribution, descendre à 45 %,
lire l'avertissement, remonter à 55 % et confirmer.

**Attendu** — Le pas est de **1 %**. Hors de la fourchette **50–60 %**, un avertissement s'affiche
sans bloquer. À 55 %, aucun avertissement. L'audit porte `retribution.confirmation` puis
`document.generation`.

**Constaté** —

### 6. CE, récapitulatif de mission et export PDF — GEN-03, GEN-05, GEN-07, INT-03, HUB-08 à HUB-10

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

**Constaté** —

### 7. Refus sur données manquantes — GEN-04

**Faire** — Sur le type de document préparé en 0.3 (une balise déclarée **sans source**), tenter
la génération.

**Attendu** — Génération **refusée**, avec la **liste des données manquantes** : pour chacune, ce
qui manque et où le corriger. **Rien n'a été créé sur le Drive** : le refus précède la copie du
template, il n'y a donc rien à chercher dans la corbeille. La compensation NFR-06 couvre l'autre
moitié du parcours — un échec **après** la copie (remplissage, référencement, export) met la copie
à la corbeille et annule la transaction.

Deux fautes symétriques, à ne pas confondre : une balise **sans source** refuse le document (ici) ;
une balise **avec source mais absente du template** ne refuse rien **si sa donnée est
présente**, et se journalise (étape 6) — une balise déclarée est résolue même absente du
template, donc refuse le document si sa donnée manque.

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

**À vérifier aussi** — `analyses_phasage` **conserve les prénoms et noms lus dans le PDF** (pas
ceux du CRM), sans limite de durée : c'est la contrepartie de « revérifier sans nouvel appel à
l'IA » (étape 3). C'est la première table du projet dans ce cas. La revue en fait état et donne la
procédure d'effacement d'une personne, étape 5 *bis* incluse (`DATABASE.md` §10) : reste à décider
si la conservation sans limite tient.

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

Quatre points que seuls les services réels peuvent dire. Ils n'entrent pas dans l'acceptation,
mais leur réponse peut changer du code.

| # | Point | Où on le voit |
|---|---|---|
| 1 | **Réflexion adaptative avec sortie structurée** dans un même appel : le SDK les accepte tous deux, rien n'a prouvé qu'ils cohabitent | Étape 2. Un refus arriverait en `400` |
| 2 | **Plafond de jetons de sortie** face à un long phasage : `max_tokens` est à 16 000. La troncature **est** détectée (`stop_reason == "max_tokens"` → résultat marqué tronqué) — reste à savoir si elle survient | Étape 2, sur le PDF le plus fourni |
| 3 | **Règle de rapprochement des noms** : « J. Dupont » dans le PDF face à « Jean Dupont » dans HubSpot | Étapes 2 et 3. Un rapprochement trop strict multiplie les écarts à corriger à la main ; trop lâche, il désigne le mauvais contact |
| 4 | **Balise coupée par la mise en forme** : `replaceAllText` ne remplace que ce qui est contigu, et la génération refuse plutôt que de livrer un document à trous. Reste à voir si de vrais templates déclenchent ce refus | Étape 6 |

## Limites connues, à ne pas confondre avec un échec

- **Deux générations simultanées** du même document sur la même étude créent **deux brouillons** :
  ni verrou ni contrainte d'unicité ne les départage (`DATABASE.md` §4.5). Non fermé, sans
  corruption. Si la recette le rencontre, c'est cette limite, pas un défaut nouveau.
- **Aucune route ne supprime un document** : la corbeille du Drive et le statut en tiennent lieu.
- **Conditions de traitement des données par Anthropic** : dues avant la mise en service
  (`INTEGRATIONS.md` §7, point 11), indépendantes de cette recette.
