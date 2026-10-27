# Recette de bout en bout — Lot 2

> Écrit pour celui qui joue la recette sur le portail, le Drive et l'API réels.

Fiche de passage du scénario `CAHIER_DES_CHARGES.md` §13.4, à jouer **sur l'environnement de
recette avec le vrai portail HubSpot, le vrai Drive partagé et l'API Anthropic**. Les douze étapes
sont celles du cahier, dans son ordre ; ce document leur ajoute ce qu'il faut préparer, ce qu'on
doit voir exactement, et où le vérifier.

Le Lot 2 est accepté quand les douze étapes passent sans régression du Lot 1 (§13.3). Une étape qui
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
| 0.7 | Les **types de documents** de référence (PC, CE, RM, CEAV…) et leurs liens d'avenant sont créés au démarrage (seed, cahier §15.19) : leur associer un **template** chacun — un par type de contrat pour ceux qui en ont plusieurs (MET-04). Puis les **balises** de leurs templates : les **importer** (`python scripts/importer_balises.py --simulation`, puis sans l'option, dans le terminal du conteneur `api` de Dokploy — `README.md` § « Importer les balises de référence »), puis, sur la page de chaque type, onglet Balises, « Comparer au template » et définir dans Admin → Balises celles qui manqueraient encore. Parmi elles, une balise de la CE sur une **propriété du portail HubSpot** hors catalogue — de préférence une **liste de choix** de la transaction ou de l'entreprise, renseignée sur la transaction de test, et **pas** `type_de_contrat` ni une propriété que la resynchronisation lit (l'étape 6 la vide) —, choisie dans la liste que l'écran propose. Le RM compte une balise de source `intervenant.taux_retribution` : c'est elle qui fait attendre au RM le taux fixé à l'étape 5 | Terminal du conteneur `api`, Admin → Types de documents, Admin → Balises | Le seed ne crée aucune balise (cahier §15.15), l'import seulement : sans elles, la génération des étapes 5 et 6 est refusée, chaque clé du template étant une balise que le type n'emploie pas. Si la liste des propriétés d'**entreprise** ne s'affiche pas alors que celles de la transaction s'affichent, c'est le point 14 de `INTEGRATIONS.md` §7 |
| 0.8 | Déployer la carte HubSpot qui déclare le scope **`crm.objects.owners.read`**, et faire **réapprouver** l'installation de l'app si le portail le demande | Portail HubSpot 8632125, `hubspot-card/README.md` ; `INTEGRATIONS.md` §1.2 et §7 n° 16 | GEN-19 convertit l'identifiant de propriétaire du chef de projet et du responsable suivi d'étude en identifiant d'utilisateur. Sans le scope, `403` : toute génération qui imprime un contact ETIC est refusée, avec une donnée manquante qui renvoie à un administrateur |
| 0.9 | Rattacher le scope **`eticmembers.directory.contact`** à l'application `eticdocs` | ETIC Members, admin, Applications ; `INTEGRATIONS.md` §2.4 | L'annuaire sert alors l'e-mail et le téléphone des contacts ETIC et du président. Sans lui, `403` de l'annuaire : la même génération est refusée |

Aucune nouvelle variable d'environnement : `GOOGLE_*`, `HUBSPOT_*` et le reste sont ceux du
Lot 1. Deux scopes OAuth s'ajoutent (0.8 et 0.9).

## 1 à 12 — Le scénario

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
d'étude** : il n'apparaît ni dans l'onglet « Documents » de la carte d'étude, ni dans l'aperçu des
documents, ni dans l'explorateur de l'admin (aucun `document.import`) ; il s'ouvre par le lien
que portent l'onglet « Phasage » de la carte et l'écran phasage de l'étude dans l'admin.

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

**Faire** — Dans l'onglet « Trésorerie » de la carte d'étude, saisir les frais : 15 % de frais
de gestion, 200 € d'éco-participation, enregistrer. « Rafraîchir la synchro », puis relire les
frais.

**Attendu** — Pendant la saisie, chaque frais affiche son équivalent dans l'autre unité. Après
enregistrement et resynchronisation, les deux montants en euros sont inchangés, et le JSON
d'étude (admin) les porte dans `transaction` et `frais_saisis`. L'audit porte `frais.fixation`.

**Faire** — Avant tout taux, générer le RM d'un intervenant depuis sa ligne : la génération doit
être refusée. Puis, dans le tableau de l'onglet « Intervenants », descendre un taux à 45 %, lire
l'avertissement, le remonter à 55 %, fixer 55 % pour chaque intervenant, enregistrer les taux.
Recharger la fiche.

**Attendu** — Le RM sans taux est refusé, la donnée manquante renvoyant à l'onglet
« Intervenants ». Le tableau propose un taux pour les deux intervenants. Le pas est de **1 %**.
Hors de la fourchette **50–60 %**, un avertissement s'affiche sans bloquer. Après rechargement,
les taux sont pré-remplis. L'audit porte `retribution.confirmation`.

**Faire** — Générer la proposition commerciale.

**Attendu** — Aucun taux n'est demandé : la PC affiche le prix, pas la part de chaque JEH qui
revient à l'intervenant (GEN-08, amendé le 2026-10-19). La PC ouvre la **fenêtre d'acompte**
(GEN-18, §15.25) : la laisser sur son choix par défaut ici, elle se joue à l'étape 12.1. L'audit
porte `document.generation`.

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

### 12. Génération composée — GEN-09 à GEN-19

Treize sous-étapes, à jouer dans l'ordre : chacune prépare la suivante (l'acompte fixé à la PC
pré-remplit la CE, la CE signée sert au RM, etc.). Cocher ce qui est vu ; consigner l'écart dans
**Constaté**.

**Préparer** — Les templates PC, CE, BC et leurs avenants (Google Slides), PVF, PVFR, RM et leurs
avenants (Google Docs), préparés selon `docs/templates/GUIDE_MARQUEURS.md` (syntaxe **anglaise**
des marqueurs, §15.30) et associés à leur type : l'onglet du type ne signale aucun marqueur
manquant ni mal formé (ligne modèle, variantes, zone, légende des jalons). Une étude de
**12 phases** dont une **offerte** et une **optionnelle**, des phases à 0, 1 et 2 livrables,
chaque livrable rattaché à sa phase, **aucun élément à fournir par le client** ; une transaction
sans entreprise associée (client particulier) et une avec entreprise ; les propriétés « chef de
projet » et « responsable suivi d'étude » renseignées, et leurs utilisateurs rattachés à un
membre ETIC Members qui a un téléphone et une civilité. Les contacts HubSpot portent la liste de
choix « Civilité contact ».

#### 12.1 Proposition commerciale — GEN-10 à GEN-13, GEN-18

**Faire** — Générer la PC de l'étude avec entreprise. Dans la fenêtre d'acompte, activer 30 %,
enregistrer, puis générer.

**Attendu** —
- [ ] La fenêtre d'acompte s'ouvre **avant** la génération de la PC (§15.25) ; l'audit porte le
  choix.
- [ ] Les cartes des phases tiennent sur deux diapositives (variante retenue selon le nombre) ;
  une diapositive par phase ; l'échéancier est paginé, avec ses recettes et ses jalons.
- [ ] La phase optionnelle garde sa place, au style « option », sa recette aussi ; elle reste
  hors total.
- [ ] Les modalités de paiement disent « 2 factures » et le pourcentage du solde (70 %) ; sans
  acompte (à vérifier en le désactivant), « 1 facture » et 100 %. Aucune facture intermédiaire.
- [ ] La diapositive des éléments à fournir par le Client est **supprimée** (aucun élément) ; le
  sommaire et le nombre de pages sont exacts.
- [ ] La référence imprimée est `<étude>/PC` (`3732/PC`, `3985/BC1/PC` sur l'étude d'un BC), la
  date de validité est la date du jour plus 30 jours, le fichier du Drive s'appelle
  `3732 - PC - …`.

#### 12.2 Type de client — GEN-14, §15.24

**Faire** — Dans la fenêtre de génération, relever le type de client proposé, puis générer la PC
d'abord avec **particulier**, ensuite avec **entreprise**, sur l'étude avec entreprise.

**Attendu** —
- [ ] Le choix est pré-rempli à **particulier** sans entreprise associée, à **entreprise**
  sinon ; il s'enregistre dans le JSON d'étude.
- [ ] Particulier : la ligne du tableau réservée aux entreprises (SIRET) **disparaît**, et la
  génération n'est pas refusée faute de SIRET. Entreprise : la ligne est là, SIRET imprimé.
- [ ] La ligne retirée ne laisse ni ligne vide ni marqueur `{{…}}` visible.

#### 12.3 Phase offerte — GEN-12, GEN-16, §15.26

**Faire** — Sur la PC (ou la CE), repérer la phase offerte sur sa diapositive et au budget.

**Attendu** —
- [ ] La diapositive porte « OFFERT » pour estimation, à la place de « N JEH », puis sa durée
  (« 1 semaine » ou « 2 semaines »).
- [ ] Au budget, les cases du coût et du nombre de JEH de cette phase sont **vides** (voulu, pas
  un refus) et son montant porte « OFFERT ». Le total n'en tient pas compte.

#### 12.4 Phrase de recette par phase — GEN-14, §15.28

**Faire** — Sur la même PC, relire les diapositives d'une phase sans livrable, d'une phase à un
livrable et d'une phase à deux livrables ou plus.

**Attendu** —
- [ ] Sans livrable : **aucune** phrase de recette, ni blanc à sa place.
- [ ] Un livrable : phrase au singulier (le livrable "…", nommé par la suite "Livrable L1").
- [ ] Plusieurs : phrase au pluriel (les livrables "A" et "B", nommés par la suite "Livrable L2"
  et "Livrable L3" respectivement).
- [ ] Tous les guillemets écrits par la génération sont **droits** ("…"), aucun « » ; même
  chose dans les noms de livrables et dans la ligne de tableau d'un Docs.

#### 12.5 Convention d'étude, acompte et solde — GEN-18, GEN-19, GEN-13

**Faire** — Générer la CE. La fenêtre d'acompte doit être **pré-remplie** par le choix de la PC
(30 %). La passer à 40 %, renommer un livrable dans la fenêtre de correction, enregistrer, puis
générer. Rouvrir ensuite la fenêtre de la PC.

**Attendu** —
- [ ] L'acompte et le solde en chiffres et en lettres (40 % du total hors taxe, frais compris),
  le solde rémunérant les **JEH facturés** (phases ni offertes ni optionnelles).
- [ ] La fenêtre de la PC est pré-remplie à 40 % : les deux natures lisent le même bloc.
- [ ] Les contacts ETIC (nom, civilité, poste, e-mail, téléphone, sans photo) ; le livrable
  renommé ; le JSON porte l'acompte et le nouveau nom ; l'enregistrement est au journal.
- [ ] Les **deux durées de recette** : 2 semaines pour le livrable final (rattaché à la dernière
  phase non optionnelle), 1 semaine pour un livrable intermédiaire, au tableau et dans
  l'échéancier.
- [ ] Une CE sans acompte (désactivé) porte le solde égal au total, sans le paragraphe d'acompte.

#### 12.6 Livrables, PVF et PVFR — GEN-14, MET-20, §15.29

**Faire** — Générer le PVF, puis le PVFR d'un livrable intermédiaire depuis les livrables de
l'onglet « Documents » de la carte d'étude.

**Attendu** —
- [ ] Le PVF porte un tableau des livrables, une ligne par livrable ; sa référence est
  `3732/PVF`, le fichier `3732 - PVF - …`.
- [ ] Le PVFR est **par livrable** : référence `3732/PVFR2` (livrable L2), fichier
  `3732 - PVFR L2 - …`, sous un BC `3985/BC1/PVFR1`.
- [ ] Un livrable final n'a pas de PVFR propre : sa pièce de validation est le PVF.
- [ ] Supprimer un livrable du JSON alors que son PVFR existe : l'incohérence
  « livrables à rattacher » est signalée, seule la régénération de ce PVFR est refusée.

#### 12.7 Livrable sans phase — GEN-16, §15.23

**Faire** — Dans la fenêtre de correction, détacher un livrable de sa phase (ou le rattacher à une
phase qui n'existe pas), puis tenter de générer la PC.

**Attendu** —
- [ ] **Toute** génération est refusée avec l'incohérence de phasage, l'aperçu restant ouvert.
- [ ] Rattacher le livrable dans la même fenêtre rend la génération possible.

#### 12.8 Récapitulatif de mission et numéro d'intervenant — GEN-07, §15.29

**Faire** — Générer le RM du deuxième intervenant (taux fixé à l'étape 5), puis celui du premier,
puis régénérer le premier.

**Attendu** —
- [ ] Le numéro est le **rang du premier RM** de l'intervenant : le premier qui en reçoit un est
  le n° 1. Le RM du deuxième intervenant devenu premier est `3732/RM1`, l'autre `3732/RM2`.
- [ ] Régénérer un RM, ou ajouter ou retirer un intervenant, ne change aucun numéro.
- [ ] Le fichier est rangé sous `Intervenants/<nom>/` et s'appelle `3732 - RM2 - …`.
- [ ] Les phases de l'intervenant, ses JEH et sa rétribution brute par phase et au total sont
  composés ; un RM sans taux reste refusé.

#### 12.9 Avenants, nomenclature et noms du Drive — MET-04, §15.29

**Faire** — Passer la CE à `signé`, puis générer un avenant à la convention d'étude. Passer
l'avenant à `signé` et régénérer un RM.

**Attendu** —
- [ ] La référence de l'avenant est `3732/CE/AV1`, son fichier `3732 - CE AV1 - Avenant à la
  convention d'étude` ; le type s'affiche « CE AV » (code compact `CEAV`) dans l'admin et la
  carte.
- [ ] Un second avenant est `3732/CE/AV2`. Un avenant de RM est `3732/RM2/AV1`
  (`3732 - RM2 AV1 - …`) : le contrat n'apparaît pas.
- [ ] Le RM généré ensuite cite la CE **modifiée par l'avenant** `3732/CE/AV1`.
- [ ] Un document déjà produit garde son nom et sa référence.

#### 12.10 Bon de commande, rectificatif et rupture — MET-04, GEN-18, §15.27, §15.29

**Faire** — Sur l'étude d'un **BC** (identifiant à cinq chiffres, `39851`) : générer le BC avec
sa fenêtre d'acompte, le passer à `signé`, générer un **BC rectificatif**, le passer à `signé`,
puis générer un avenant au BC antérieur, puis le RM d'un intervenant.

**Attendu** —
- [ ] Le BC porte la référence `3985/BC1` (CC 3985, BC n° 1) et le nom `39851 - BC - …` ; la
  convention-cadre est `3985/CC` (`etude.reference_cc`), imprimée dans le BC.
- [ ] L'acompte du BC reprend le choix de la PC ; le BC rectificatif en demande un aussi, et la
  correction des phases, des livrables et des éléments à fournir (exigences du BC).
- [ ] Le rectificatif est `3985/BC1/RE1`, fichier `39851 - BC RE1 - Bon de commande
  rectificatif`.
- [ ] Après le rectificatif signé, le RM cite `3985/BC1/RE1` **à la place** du BC ; un avenant
  créé avant ce rectificatif n'est plus cité.
- [ ] Un avenant au BC **ajouté** après lui est cité en plus : « modifié par l'avenant
  `3985/BC1/AV1` ».
- [ ] Le RM sous BC est `3985/BC1/RM1`, et son PVFR `3985/BC1/PVFR1`.

#### 12.11 Rupture unique — MET-04, GEN-06, §15.29

**Faire** — Générer l'avenant de rupture de la CE (ou du BC), le passer à `envoyé`. Tenter d'en
générer une seconde, puis d'en importer une. Régénérer le brouillon de la première, dans un autre
essai, avant son envoi.

**Attendu** —
- [ ] La rupture n'a **pas de numéro** : `3732/CE/RU`, fichier `3732 - CE RU - Avenant de rupture
  de la convention d'étude` (`3985/BC1/RU` pour un BC).
- [ ] La seconde, générée ou importée, est refusée (`409`) tant que la première est envoyée ou
  signée ; la régénération du brouillon reste permise.
- [ ] Une rupture ne compte ni comme avenant ni comme rectificatif dans la citation du contrat.

#### 12.12 Civilité et syntaxe des marqueurs — §15.21, §15.30

**Faire** — Lire les civilités des documents générés. Retirer la civilité d'un contact HubSpot
(ou d'un membre ETIC Members), puis générer. Associer ensuite à un type un template resté en
syntaxe française (`{{#si …}}`, `vaut`).

**Attendu** —
- [ ] « M. » / « Mme » et « Monsieur » / « Madame » suivent la personne (client, signataire,
  payeur, intervenants, dirigeants, deux contacts ETIC).
- [ ] Une civilité vide refuse la génération en disant **où** la renseigner (liste « Civilité
  contact » de HubSpot, ou fiche ETIC Members).
- [ ] Le template en ancienne syntaxe est signalé à l'association, avec la forme anglaise à
  écrire (`{{#if …}}`, `is`, `{{#repeat …}}`) ; la génération est refusée tant qu'il reste.

#### 12.13 Variante, retouche et durée — GEN-09, GEN-17, NFR-10

**Faire** — Passer une phase à 5 JEH dans la fenêtre de correction, générer ; la corriger dans la
même fenêtre. Retoucher à la main une carte, une ligne de l'échéancier et une cellule de la CE.

**Attendu** —
- [ ] La correction est enregistrée, l'incohérence annoncée, la génération **refusée** tant que le
  JSON et la transaction ne concordent pas ; la corriger dans la même fenêtre rend la génération
  possible.
- [ ] Chaque élément composé est un objet natif, modifiable dans Slides ou Docs.
- [ ] Une génération ne dépasse pas 60 s (NFR-10).

**Constaté** —

## Ce que la recette doit constater, sans que ce soit un verdict

Six points que seuls les services réels peuvent dire. Ils n'entrent pas dans l'acceptation,
mais leur réponse peut changer du code.

| # | Point | Où on le voit |
|---|---|---|
| 1 | **Réflexion adaptative avec sortie structurée** dans un même appel : le SDK les accepte tous deux, rien n'a prouvé qu'ils cohabitent | Étape 2. Un refus arriverait en `400` |
| 2 | **Plafond de jetons de sortie** face à un long phasage : `max_tokens` est à 16 000. La troncature **est** détectée (`stop_reason == "max_tokens"` → résultat marqué tronqué) — reste à savoir si elle survient | Étape 2, sur le PDF le plus fourni |
| 3 | **Lecture de la planification** d'un vrai phasage : les colonnes `Start_week` / `Last_week` du récapitulatif deviennent-elles les semaines de chaque phase, sans conversion en dates ni manque déclaré ? | Étapes 2 et 4. Des semaines manquées laissent la phase « Informations manquantes » ; à corriger par un contexte complémentaire, puis dans le prompt si cela se répète |
| 4 | **Balise coupée par la mise en forme** : `replaceAllText` ne remplace que ce qui est contigu, et la génération refuse plutôt que de livrer un document à trous. Reste à voir si de vrais templates déclenchent ce refus | Étape 6 |
| 5 | **Propriétés du portail sous les scopes accordés** : définitions et lecture groupée des **entreprises** sous le seul `crm.objects.companies.read`, et comportement d'une propriété **sensible** choisie pour une balise (absente de la liste, ou vide à la lecture) — `INTEGRATIONS.md` §7, point 14 | Préparation 0.7 et étape 6 |
| 6 | **Composition d'un Google Slides** : identifiants imposés aux copies, hauteur rendue des lignes, style du texte et des colonnes insérés, marges, largeur minimale d'une colonne, ordre des jalons — la liste complète est `INTEGRATIONS.md` §7, point 20 | Étape 12, première PC et première CE composées |

## Limites connues, à ne pas confondre avec un échec

- **Deux générations simultanées** du même document sur la même étude créent **deux brouillons** :
  ni verrou ni contrainte d'unicité ne les départage (`DATABASE.md` §4.5). Non fermé, sans
  corruption. Si la recette le rencontre, c'est cette limite, pas un défaut nouveau.
- **Aucune route ne supprime un document** : la corbeille du Drive et le statut en tiennent lieu.
- **Conditions de traitement des données par Anthropic** : dues avant la mise en service
  (`INTEGRATIONS.md` §7, point 11), indépendantes de cette recette.
