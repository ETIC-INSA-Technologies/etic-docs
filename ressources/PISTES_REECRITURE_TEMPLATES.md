# Pistes de réécriture des templates

Idées de réécriture des passages commerciaux et de présentation des templates, issues de l'audit
de contenu du 2026-10-20 (21 templates et 8 documents réels d'ETIC). **Rien n'est appliqué** :
L'utilisateur tranche avant toute reprise dans les templates (`ETIC Docs APP/Templates`).

Conventions : ⟦…⟧ marque un passage à compléter par le rédacteur (surligné en jaune dans le
template) ; `{{…}}` est une balise d'ETIC Docs (`docs/templates/GUIDE_MARQUEURS.md`) ; les
guillemets sont droits ; les références suivent la nomenclature `<étude>/<document>/<modification>`
(`3732/CE`, `3985/BC1`, `3732/CE/AV1`).

Les guides de rédaction destinés aux commerciaux (contexte et objectifs, cahier des charges et
démarche, diapositive « Nos références », grille de contrôle avant envoi) vont dans les fiches
Notion du pôle commercial, pas ici.

## 1. Présentation d'ETIC (PC, CE, BC, CC, BC RE)

### 1.1 « Les Junior-Entreprises »

> **Les Junior-Entreprises**
> - Des associations loi 1901 à but non lucratif et à vocation pédagogique
> - Des études réalisées par des étudiants, qui mettent en pratique les compétences acquises en
>   formation
> - Des intervenants épaulés par des enseignants et des chercheurs
> - Un audit annuel de la Confédération Nationale des Junior-Entreprises (CNJE), qui contrôle la
>   qualité des études et la gestion de chaque structure
>
> Chiffres : ⟦200⟧ Junior-Entreprises en France · ⟦12 M€⟧ de chiffre d'affaires cumulé en
> ⟦année⟧ · 1er mouvement étudiant de France

Chiffres à sourcer auprès de la CNJE et à dater.

### 1.2 « La Junior-Entreprise de l'INSA Lyon »

> - 1re école d'ingénieurs post-bac de France *(à sourcer)*
> - ⟦450 k€⟧ de chiffre d'affaires en ⟦année⟧
> - ⟦120⟧ études réalisées chaque année
> - 9 départements de spécialité : Biosciences · Génie civil et urbanisme · Génie électrique ·
>   Génie énergétique et environnement · Génie industriel · Génie mécanique · Informatique ·
>   Science et génie des matériaux · Télécommunications

Les templates divergent aujourd'hui (« 450 k€ / 120 études » dans la plupart, « 500 k€ /
100 projets » dans la CE) : une seule valeur, datée, à fixer.

### 1.3 Expérience et palmarès

> **Plus de 40 ans d'études en ingénierie**
> ⟦Palmarès confirmé par le bureau : prix, année⟧

« Plus de 40 ans » ne vieillit pas, contrairement à « 43 », « 44 » ou « 45 ans », qui
coexistent. Le palmarès diverge entre le template et la PC réelle 3973 : à confirmer avant de
le figer.

### 1.4 « Vos contacts »

> **{{contacts.responsable_suivi.nom_complet}}** — {{contacts.responsable_suivi.poste}}
> Garant de la qualité de votre étude : il relit et vous adresse les documents contractuels.
>
> **{{contacts.chef_projet.nom_complet}}** — {{contacts.chef_projet.poste}}
> Votre interlocuteur au quotidien : il rédige les documents et coordonne l'intervenant.
>
> **{{president.nom_complet}}** — {{president.poste}}
> Représentant légal d'ETIC INSA Technologies : il signe les contrats.

## 2. Nouvelles diapositives de la PC

### 2.1 « Votre intervenant » (après « Vos contacts »)

> **Votre intervenant**
> **⟦Prénom NOM⟧** — étudiant(e) en ⟦département⟧, ⟦année⟧ année, INSA Lyon
> - ⟦Expérience ou projet en lien avec l'étude⟧
> - ⟦Deuxième expérience ou compétence clé⟧
>
> Pourquoi ⟦Prénom⟧ : ⟦une phrase qui relie ses compétences à votre besoin⟧.

### 2.2 « Prochaines étapes » (dernière diapositive)

> **Prochaines étapes**
> 1. Vos retours sur cette proposition, valable jusqu'au {{etude.date_validite_proposition}}.
> 2. Signature de la convention d'étude.
> 3. Réunion de lancement avec votre intervenant.
>
> Merci pour votre attention. · +33 (0)4 78 94 02 27 · contact@etic-insa.com · www.etic-insa.com

### 2.3 « Nos engagements » (facultative)

Reprend des clauses existantes de la CE ; ne crée aucune promesse nouvelle.

> **Nos engagements**
> - Confidentialité : toutes vos informations restent confidentielles ; un accord de
>   confidentialité peut être signé dès les premiers échanges.
> - Propriété : les résultats de l'étude vous appartiennent dès son paiement complet.
> - Garantie : toute non-conformité au cahier des charges est corrigée sans frais pendant
>   {{hubspot.transaction.garantie}} mois.
> - Qualité : chaque étude suit le plan qualité d'ETIC INSA Technologies, audité chaque année par
>   la CNJE.

## 3. Contexte et contenu de l'étude

### 3.1 Phrase d'origine des échanges (« Contexte & objectifs »)

Remplace la mention interne « Sa rédaction a été contrôlée par… ».

> La présente ⟦proposition / convention / ce présent bon de commande⟧ fait suite aux échanges
> entre {{signataire.civilite}} {{signataire.prenom}} {{signataire.nom}} ({{entreprise.nom}}) et
> {{contacts.chef_projet.nom_complet}} (ETIC INSA Technologies).

Si une mention de relecture doit rester, tournée vers le client :

> Ce document a été relu par {{contacts.responsable_suivi.nom_complet}},
> {{contacts.responsable_suivi.poste}}, garant de la qualité de l'étude.

### 3.2 Contexte d'un BC

> Dans le cadre de la convention-cadre {{etude.reference_cc}}, conclue avec ETIC INSA Technologies
> pour ⟦objet de la convention-cadre⟧, la société {{entreprise.nom}} commande, par le présent bon
> de commande, l'étude "{{etude.titre}}".

### 3.3 « Déroulé de la convention-cadre » (CC)

> - Un contrat unique fixe les conditions de notre collaboration pour ⟦deux ans⟧.
> - Chaque nouveau besoin fait l'objet d'un bon de commande, sans renégocier les conditions
>   générales.
> - Chaque bon de commande a son cahier des charges, sa méthodologie, son budget et son planning.
> - Vous gardez la maîtrise de votre budget, besoin par besoin.

### 3.4 « Suivi d'étude » (CE, BC, CC, BC RE ; à ajouter à la PC)

> **Suivi d'étude**
> Votre étude est suivie de bout en bout par un chef de projet et un responsable qualité d'ETIC
> INSA Technologies :
> - analyse de votre besoin et contact régulier avec vous et l'intervenant ;
> - rédaction des documents contractuels (convention d'étude, récapitulatifs de mission,
>   procès-verbaux) ;
> - organisation des réunions de suivi et participation à celles-ci ;
> - accompagnement de l'intervenant pendant toute l'étude ;
> - suivi de l'avancement et des délais ;
> - suivi qualité de l'étude, conformément à notre plan qualité.
>
> Des réunions ponctuelles peuvent réunir l'intervenant et vous, ou l'intervenant et la
> Junior-Entreprise, pour que l'intervenant dispose de toutes les informations utiles. Leur date
> est fixée d'un commun accord.

Variante CC : « (convention-cadre, bons de commande, récapitulatifs de mission,
procès-verbaux) ».

### 3.5 « Cadre pédagogique » (CE, BC, CC, BC RE)

> **Cadre pédagogique**
> Chaque intervenant bénéficie d'un cadre pédagogique adapté à sa mission. ETIC INSA Technologies
> met à sa disposition les outils nécessaires à la réalisation de l'étude et à la remise d'un
> livrable de qualité. Selon les besoins de l'étude, il peut aussi s'appuyer sur ⟦les conseils
> d'enseignants-chercheurs de l'INSA Lyon⟧ et sur ⟦les laboratoires et le FabLab de l'école⟧.

Ne garder que ce qu'ETIC peut effectivement mobiliser.

Note : balise à déclarer sur la PC avant d'appliquer — `hubspot.transaction.garantie` n'est déclarée
que pour CE, BC, BC RE, PVF et RM.

### 3.6 « Recette et garantie » (PC, CE, BC, BC RE)

> **Recette et garantie**
> - Chaque livrable fait l'objet d'une période de recette (tests puis corrections), conformément
>   au cahier des charges.
> - Livrable final remis ⟦X⟧ semaines après la signature de ⟦la convention d'étude / du bon de
>   commande⟧.
> - Fin de l'étude {{etude.duree_semaines}} semaines après la
>   signature de ⟦la convention d'étude / du bon de commande⟧.
> - Garantie de conformité de {{hubspot.transaction.garantie}} mois après la signature du
>   procès-verbal de fin d'étude : toute non-conformité au cahier des charges est corrigée sans
>   frais.
> - Tout besoin nouveau fait l'objet d'une nouvelle prestation, avec son propre cahier des
>   charges.

Le point de départ de la garantie est à aligner sur la décision juridique correspondante
(`ressources/POINTS_JURIDIQUES.md`).

Pour la PC : balise à déclarer sur la PC avant d'appliquer (`hubspot.transaction.garantie` n'est
déclarée que pour CE, BC, BC RE, PVF et RM).

### 3.7 Notes du budget (PC, CE, BC, BC RE)

> Frais de gestion : suivi de l'étude, contrôle qualité et gestion administrative par ETIC INSA
> Technologies.
> Éco-participation : contribution reversée aux actions RSE d'ETIC INSA Technologies.
> TVA acquittée sur les encaissements ; taux de 20 % donné à titre indicatif.
> Les frais annexes non prévus au budget (achat de matériel, déplacements…) restent à la charge du
> Client : ils sont refacturés au réel, après son accord préalable et sur justificatifs.

## 4. Avenants

### 4.1 Article 1 (CE AV ; à adapter pour CC AV et BC AV)

> **ARTICLE 1 : OBJET DE L'AVENANT**
> L'étude référencée ci-dessus, réalisée par ETIC INSA Technologies pour la société
> {{entreprise.nom}} conformément à la convention d'étude {{avenant.reference_origine}}, a pour
> objectif ⟦objectif de l'étude⟧. Elle nécessite aujourd'hui ⟦d'ajouter des développements /
> d'allonger les délais / de modifier le prix⟧.
> Le présent avenant fait suite à la réunion du ⟦JJ/MM/AAAA⟧ entre {{signataire.civilite}}
> {{signataire.prenom}} {{signataire.nom}} pour {{entreprise.nom}}, ⟦M./Mme Prénom NOM,
> intervenant(e)⟧ et {{contacts.chef_projet.civilite}} {{contacts.chef_projet.nom_complet}} pour
> ETIC INSA Technologies. Au cours de cette réunion, les parties ont constaté que ⟦motif précis⟧
> et ont convenu de ⟦décision⟧.

Pour une rupture (CE RU, BC RU), la dernière phrase devient :

> Au cours de cette réunion, les parties ont décidé de mettre fin ⟦à la convention d'étude / au
> bon de commande⟧, en raison de ⟦motif précis⟧.

### 4.2 Introduction de la « démarche préconisée » (annexes CE AV, BC AV)

> Les phases ci-dessous remplacent celles de ⟦la convention d'étude / du bon de commande⟧.
> Chacune précise son objectif, les travaux réalisés et, le cas échéant, le livrable remis.

### 4.3 Article 1 d'une rupture de RM (RM RU)

> **ARTICLE 1 : OBJET DE L'AVENANT**
> Par le présent avenant, les parties mettent fin d'un commun accord au récapitulatif de mission
> {{intervenant.reference_rm}} à compter de sa signature, en raison de ⟦motif⟧.

## 5. Questions ouvertes

Questions de contenu sur les templates Drive, sans réponse à ce jour. « PC », « CE », « BC » :
templates Slides ; les autres noms sont ceux des templates Docs.

- **Garantie de la PC** : elle écrit « 1 mois pour un rapport, 3 mois pour tout autre livrable ».
  La remplacer par `{{hubspot.transaction.garantie}}` comme la CE (§2.3, §3.6) ?
- **Gabarits facultatifs de la PC** (« Votre intervenant », « Démarche RSE », « Nos références »,
  « Suivi d'étude ») : les garder dans le template sans condition ? Ajouter « Votre intervenant »
  à la CE et au BC (§2.1 ne couvre que la PC) ?
- **Titre de contexte** : « Contexte : {{entreprise.nom}} » au lieu de « Contexte de … » ?
- **Style des Slides** : photos des contacts (deux photos du président empilées dans la PC) ; noms
  tels que saisis dans HubSpot plutôt qu'en « Prénom NOM » ; `{{entreprise.nom}}` surligné en
  couverture de la PC ; diapositive `{{#repeat intervenants}}` à la place de l'ancien pointeur
  « Intervenant ».
- **Exemples d'alinéas de RM AV et CE AV** : les garder remplis, avec le premier avenant pris
  comme cas général (sans « annule et remplace l'avenant précédent ») ?
- **Annexe « Modalités de paiement » de CE AV et BC AV** : réduite à un échéancier surligné ;
  reprendre le texte acompte / solde de la CE ? Garder la ligne « Avenant {{document.reference}} à
  … » sous le cartouche ?
- **Ville de l'intervenant** : lue dans la propriété standard `city` du contact
  (`hubspot.intervenant.city`), alors que son adresse et son code postal viennent des propriétés
  ETIC `adresse` et `code_postal`. Existe-t-il une propriété ETIC de ville ? Pour un client
  particulier, identité, civilité et adresse sont prises sur le contact signataire : est-ce le bon
  contact, avec les bonnes propriétés ?
- **NDA** : « Représenté » sans « (e) » ; sous-titre de bande réduit à « ENTRE LA JUNIOR-ENTREPRISE
  ET LE CLIENT » (sans le nom du client, resté au cartouche) : rétablir les variantes avec le nom ?
  « Ce document comporte 4 pages » : le « 4 » est en dur.
- **Garantie du PVF et du RM sous un BC** : faut-il la durée de la CC (surlignée) ou
  `hubspot.transaction.garantie` de la transaction du BC ? Le RM (BC) imprime aujourd'hui 1 ou
  3 mois selon le type de livrable.
- **« Chargé d'affaires »** : rendu par `contacts.chef_projet` (désigné par `charge_de_qualite`)
  dans BC RU, CE AV et CE RU : convient-il ?
- **Civilité du signataire** : en toutes lettres (« Monsieur ») dans l'identification des parties,
  abrégée (« M. ») pour le président et dans les phrases : harmoniser ? Textes « Particulier »
  proposés par l'agent (« Et le client / Résidant au », « Ci-après dénommé(e) « le client »
  », « acceptés par celui-ci ») : à relire.
- **Ordre des parties** : la Junior-Entreprise d'abord partout, CE RU et BC RU compris ?
- **PVFR** : phrase fusionnée (« Par la signature… le Client valide la bonne réalisation de la
  phase … et le livrable L… », une phrase, sans variantes Entreprise / Particulier) à relire.
- **Numéro dans le RM** : `{{document.reference}}` (contient `RM2`) remplace `{NUMINTER}` ; le
  guide (§1.7) propose `{{intervenant.numero}}` ou `{{intervenant.reference_rm}}` : lequel garder ?
- **RM RU (BC)** : ajouter la phrase « rétribution subordonnée au paiement effectif » de la version
  CE ?
- **Ruptures** : annexes « champs / démarche / planning » sans objet gardées ; titre de bande sur
  deux lignes (« AVENANT DE RUPTURE / DU BON DE COMMANDE »).
- **CC AV** : article 6 réécrit (« signés » / « renvoyés signés ») non aligné sur la CC ; titre
  « Contexte de l'étude » à garder pour une convention-cadre ?

Les questions de droit (garantie et PV, pénalités, données personnelles, cession des droits,
juridiction, rupture de BC, variante de rupture « à l'initiative de la Junior » retirée de CE RU et
BC RU) sont dans `ressources/POINTS_JURIDIQUES.md`.

## 6. Gestes manuels en attente

Ce que l'API Google Docs ou Slides ne permet pas de poser et qui reste à faire à la main dans les
templates du dossier Drive `ETIC Docs APP/Templates`, s'il ne l'est pas déjà :

- **PC (Slides), diapositives 16 et 17** : poser le texte alternatif `option` sur les groupes
  `pc27_option` et `pc16_option` (l'API refuse le texte alternatif d'un groupe).
- **Photos de « Vos contacts »** : la génération pose la photo ETIC Members de chaque membre à la
  place de l'image dont le texte alternatif porte sa balise (`docs/templates/GUIDE_MARQUEURS.md`
  §3.7). Préférer une image neutre aux photos de démonstration, qui restent quand un membre n'a
  pas de photo.
- **Styles nommés des templates Docs** : sur un paragraphe de corps, Format › Styles de paragraphe
  › Texte normal › « Mettre à jour Texte normal pour qu'il corresponde » ; de même pour Titre 1 sur
  un titre d'article.
- **« / N » au pied des Docs** : « Page n » est posé ; ajouter « / » puis Insertion › Numéros de
  page › Nombre de pages (le RM, le RM AV (BC), le RM RU et le CC AV ont déjà leur champ).
- **CE RU** : la bande « ANNEXES » a été perdue ; elle est remplacée par un titre « ANNEXES » centré.
  La recopier depuis le BC RU, qui est identique.
- **CE AV et BC AV** : liseré blanc d'environ 8 pt au-dessus de la vague « ANNEXES » (Options de
  l'image › Position, décalage −9 à −19 pt) ; bande d'en-tête du RM AV (BC) plus courte que les
  autres.
- **Copies brutes à archiver** dans le dossier : « PVF - Procès verbal de fin d'étude », « RM -
  Récapitulatif de mission », « PC - Proposition commerciale », « CE - Convention d'étude »
  (vérifier d'abord qu'aucun type n'y est rattaché).
