# Guide des marqueurs de template

À l'usage de qui prépare un template Google Docs ou Google Slides pour ETIC Docs.

Un template porte deux sortes de marques :

- des **balises ordinaires**, `{{numero_etude}}`, remplacées par une valeur — elles se
  définissent dans le référentiel des balises de l'admin, et chaque type de document choisit
  les siennes ;
- des **marqueurs de rendu**, décrits ici, qui disent à la génération quelle structure
  **composer** : un tableau qui s'allonge avec la liste des livrables, une diapositive par
  phase, un paragraphe gardé ou retiré selon le client.

Le principe : **le template porte le style, le code porte la géométrie.** Couleurs, polices,
bordures, la forme d'une ligne de tableau ou d'une carte se dessinent dans le template ; le
nombre de lignes, de cartes et de diapositives, la variante retenue, l'échelle de temps se
calculent à la génération. Tout ce qui est produit reste un objet natif, retouchable à la main
dans Docs ou Slides.

> **État** : tout ce que décrit ce guide est appliqué par la génération — en **Google Docs**, le
> tableau à lignes répétées, le bloc et la ligne de tableau conditionnels ; en **Google
> Slides**, la diapositive répétée (§3.1), la grille de cartes (§3.2), le tableau dans une zone
> (§3.3), l'échéancier (§3.4), la diapositive, le groupe et la ligne de tableau conditionnels
> (§3.5), les sections et la pagination (§3.6), la photo d'un membre (§3.7).

---

## 1. Règles communes

### 1.1 Écrire une marque

- Une marque s'écrit entre doubles accolades, **d'un seul trait** : si une lettre change de mise
  en forme au milieu (une lettre en gras, une correction acceptée), Google la coupe en deux
  morceaux que la génération ne retrouve plus. En cas de doute, retaper la marque entière.
- Les espaces juste à l'intérieur des accolades sont tolérés : `{{ phase.titre }}`.
- Majuscules et minuscules comptent : `{{Phase.titre}}` n'est pas `{{phase.titre}}`.
- Une marque qui commence par `#` ou `/` est une **directive** : elle ne s'imprime jamais et
  n'appartient pas au référentiel des balises. Les clés commençant par `#` ou `/` sont
  réservées.
- Les **mots-clés** de la syntaxe s'écrivent en anglais : directives (`#if`, `#repeat`…), mots
  des conditions (`is`, `empty`, `count`…), textes alternatifs des formes nommées (`zone`,
  `acceptance`…). Les clés de balise et les valeurs restent en français :
  `{{#if type_client is Particulier}}`, `{{phase.livrables_noms}}`.
- Tout texte que la génération écrit dans le document emploie des guillemets droits ("…"),
  jamais « … » : ceux que tape un commercial qui retouche le document.

### 1.2 Listes et balises d'élément

Un rendu reproduit un **modèle** (une ligne de tableau, une carte, une diapositive) pour chaque
élément d'une **liste**, dans l'ordre de la liste. Dans le modèle, une **balise d'élément**
s'écrit `{{<élément>.<champ>}}`, l'élément au singulier :

| Liste | Élément | Champs |
|---|---|---|
| `phases` | `phase` | `numero`, `titre`, `description`, `nb_jeh`, `prix_jeh`, `prix_phase`, `estimation`, `nb_jeh_budget`, `prix_jeh_budget`, `prix_phase_budget`, `semaine_debut`, `semaine_fin`, `duree_semaines`, `duree`, `date_debut`, `date_fin`, `livrables`, `livrables_noms`, `livrables_reperes`, `livrables_reperes_courts` |
| `livrables` | `livrable` | `numero`, `repere`, `nom`, `fonctionnalites`, `utilisation`, `ressources`, `format`, `limites`, `phase`, `semaine_livraison`, `duree_recette`, `piece_validation` |
| `elements_client` | `element_client` | `nom`, `fonctionnalites`, `utilisation`, `ressources`, `format`, `date_livraison`, `semaine_livraison`, `premiere_phase` |
| `intervenants` | `intervenant` | `prenom`, `nom`, `nom_complet`, `email`, `telephone`, `civilite`, `civilite_longue`, `nb_jeh` |
| `intervenant.phases` | `phase_intervenant` | ceux d'une `phase`, plus `jeh_intervenant` et `retribution` |

La liste des champs est tenue par le code ; l'écran des types de documents signale un champ
inconnu. Chaque valeur s'imprime dans le format de sa donnée : un montant en euros, une date en
toutes lettres. Le `prix_phase` d'une phase **offerte** s'imprime « OFFERT », en chiffres comme
en lettres ; une phase optionnelle garde son prix.

**Budget et phase offerte** :

- sur la diapositive d'une phase, le cadre « Estimation » s'écrit `{{phase.estimation}}` puis,
  à la ligne, `{{phase.duree}}` : « 3 JEH » et « 2 semaines » pour une phase payante,
  « OFFERT » et « 1 semaine » pour une phase offerte ;
- dans la ligne modèle du budget, le coût par JEH s'écrit `{{phase.prix_jeh_budget}}`
  (« 370 € »), le nombre de JEH `{{phase.nb_jeh_budget}}` (« 12 JEH », l'unité comprise) et le
  montant `{{phase.prix_phase_budget}}` (« 3 000 € ») : sans centimes, sauf montant non entier
  (« 1 234,50 € »). Pour une phase offerte, les trois cases portent « OFFERTE », sans refuser la
  génération ;
- `phase.nb_jeh`, `phase.prix_jeh` et `phase.prix_phase` gardent les valeurs de la phase, au
  centime : un RM les imprime, et `phase.prix_phase` porte « OFFERT » pour une phase offerte.
  Une phase payante à 0 JEH ou sans prix du JEH refuse la génération, que la case soit celle du
  budget ou l'estimation ;
- les lignes fixes du budget prennent des balises du référentiel au format « Montant sans
  centimes nuls » : la même source qu'une balise au centime du texte, sous une autre clé (dans
  la liste de référence, `etude.montant_ht_budget` à côté de `etude.montant_ht`, de même pour
  la TVA, le TTC, le prix total et les frais), et `{{totaux.nb_jeh_total_budget}}`
  (« 12 JEH »).

Quelques champs se calculent :

- `phase.duree_semaines` : semaine de fin − semaine de début + 1, le nombre seul ;
  `phase.duree` le porte avec son unité accordée (« 1 semaine », « 2 semaines ») : un template
  n'écrit plus « semaine(s) » ;
- `phase.livrables` : les livrables rattachés à la phase, un par ligne (« Nom (format) ») ; vide
  pour une phase sans livrable — la plupart —, qui ne refuse rien. Ce qui dépend des livrables
  d'une phase s'écrit dans un bloc `{{#if phase.livrables not empty}}` (§1.3, conditions par
  élément) ;
- `phase.livrables_noms` : les noms de ses livrables entre guillemets droits, en une phrase
  (« "Code" et "Guide" ») ; `phase.livrables_reperes` : leurs repères, le numéro de chacun
  dans la liste des livrables de l'étude (« "Livrable L2" et "Livrable L3" »). Pour la
  phrase de recette (§1.3) ; une phase sans livrable refuse la génération si le modèle les
  imprime hors du bloc qui la garde ;
- `phase.livrables_reperes_courts` : les mêmes repères, courts et joints par une virgule
  (« L3, L4 »), pour une case de tableau ; vide pour une phase sans livrable, qui ne refuse
  rien. `livrable.repere` : le repère d'un livrable (« L3 ») ;
- `livrable.limites` : ce qui n'est pas assuré pour ce livrable, une limite par ligne ;
  vide pour un livrable qui n'en a pas — la plupart —, qui ne refuse rien. La puce « Limites »
  s'écrit dans un bloc `{{#if livrable.limites not empty}}` (§1.3, conditions par élément),
  qui la retire d'un livrable sans limites. Dans un document qui désigne un livrable (PVFR),
  `{{livrable.limites}}` s'imprime pour lui, vide s'il n'en a pas ; la condition, elle, ne se
  pose que dans le modèle d'un rendu des livrables ;
- `livrable.semaine_livraison` : la semaine de fin de sa phase ;
- `livrable.duree_recette` : en semaines, celle du **livrable final** — rattaché à la dernière
  phase non optionnelle — ou celle d'un livrable intermédiaire (page Paramètres) ;
- `livrable.piece_validation` : la référence de son PVFR s'il en a un envoyé en signature ou
  signé (`3732/PVFR2` ; sous un BC, `3985/BC1/PVFR2`), celle du PVF sinon (`3732/PVF`), quelle
  que soit sa phase. Dans un PVFR, le livrable qu'il désigne a ce PVFR pour pièce (§1.7) ;
- `element_client.date_livraison` : un élément à fournir par le client est rattaché aux phases
  pendant lesquelles il est nécessaire ; sa date de livraison est la date de début de la
  première de ces phases, dans l'ordre des phases, connue une fois la date de signature connue ;
- `element_client.semaine_livraison` : avant la signature, la semaine de début de cette même
  phase, comptée depuis la signature ; `element_client.premiere_phase` : son numéro (« 2 jours
  avant le début de la phase `{{element_client.premiere_phase}}` ») ;
- `intervenant.phases` (RM, RMAV) : les phases où figure l'intervenant du document, sans les
  phases optionnelles. `phase_intervenant.nb_jeh` est celui de la phase, tous intervenants ;
  **ses** JEH sont `phase_intervenant.jeh_intervenant`, sa rétribution brute sur la phase
  `phase_intervenant.retribution` (taux × prix du JEH × ses JEH, au centime). La ligne modèle
  du tableau des phases d'un RM s'écrit donc `{{phase_intervenant.titre}}` |
  `{{phase_intervenant.description}}` | `{{phase_intervenant.jeh_intervenant}}` |
  `{{phase_intervenant.date_fin}}`.

**Une balise d'élément n'en est une que dans un modèle.** Ailleurs — dans un paragraphe, un
en-tête —, `{{phase.titre}}` ou `{{intervenant.nom}}` est une balise ordinaire du référentiel.
À l'inverse, une telle balise écrite dans une ligne de tableau fait de cette ligne une ligne
modèle, répétée pour chaque élément de sa liste — même si son champ est mal écrit : le contrôle
nomme alors le champ inconnu.

**Document qui désigne un intervenant ou un livrable.** Un récapitulatif de mission (et ses
avenants) vise **un** intervenant, un procès-verbal de fin de recette **un** livrable. Dans ces
documents, `{{intervenant.…}}` (resp. `{{livrable.…}}`) désigne **toujours** cette personne (ce
livrable), tableaux compris :

- une ligne de tableau qui ne porte que ces balises n'est **pas** une ligne modèle : elle reste
  telle quelle, remplie pour la personne désignée ;
- elles peuvent figurer dans la ligne modèle d'une autre liste — `{{phase.titre}}
  ({{intervenant.prenom}})` dans le tableau des phases d'un RM — sans la rendre ambiguë ;
- la liste correspondante (`intervenants`, resp. `livrables`) ne peut donc pas être répétée dans
  un tel document.

**Valeur manquante.** Un élément sans valeur pour un champ que le modèle imprime refuse la
génération, en nommant l'élément et l'endroit où le compléter. Une liste vide la refuse aussi,
sauf si un bloc conditionnel l'encadre (§1.3).

### 1.3 Conditions

Un **bloc conditionnel** est gardé ou retiré selon une condition, choisie dans ce catalogue :

| Condition | Écriture | Exemple |
|---|---|---|
| La liste est vide | `<liste> empty` | `{{#if elements_client empty}}` |
| La liste n'est pas vide | `<liste> not empty` | `{{#if livrables not empty}}` |
| La liste compte exactement | `<liste> count <n>` | `{{#if livrables count 1}}` |
| La liste compte au moins | `<liste> count at least <n>` | `{{#if phases count at least 2}}` |
| La donnée vaut | `<balise> is <texte>` | `{{#if type_client is Particulier}}` |

- `<liste>` : l'une des listes du §1.2, au pluriel.
- `<balise>` : une balise **ordinaire** du type de document ; la comparaison porte sur sa valeur
  imprimée (le libellé d'une option de liste de choix, tel que le document l'afficherait), à la
  lettre près. Des guillemets délimitent une valeur à espaces : `is « Grande entreprise »`.
  Cette balise doit être employée par le type, comme une balise du texte ; l'écran des types la
  propose à l'ajout.
- Une donnée interrogée qui n'a pas de valeur refuse la génération : elle ne rend pas la
  condition fausse. **Sauf dans un bloc déjà retiré** : une condition posée dans un bloc,
  une ligne, une diapositive ou un groupe que sa propre condition retire n'est pas lue, et sa
  donnée n'est pas exigée — la forme juridique d'un client particulier, sous
  `{{#if type_client is Entreprise}}`, n'est pas demandée.
- Le **type de client** est la donnée « Particulier / Entreprise » de source
  `etude.type_client` : une balise de cette source (par exemple `type_client`), employée par le
  type, s'interroge par `{{#if type_client is Particulier}}` ou `is Entreprise`. Elle ne
  manque jamais. La fenêtre de génération demande le type de client dès qu'une condition du
  template interroge cette balise, pré-rempli à « entreprise » si une entreprise est associée à
  la transaction, à « particulier » sinon.
- Les cas binaires s'écrivent par une donnée « Oui / Non » :
  `{{#if acompte.actif is Oui}}` (paragraphes de l'acompte d'une CE ; dans une PC Slides, la
  diapositive des modalités de paiement avec acompte, conditionnée par `{{#if acompte.actif is Oui}}`
  dans ses notes, et sa jumelle sous `is Non`, §3.5),
  `{{#if etude.avenant_signe is Oui}}` et `{{#if etude.rectificatif_signe is Oui}}` (citer
  le contrat modifié, §1.6),
  `{{#if etude.recettes_echeancier is Oui}}` (légende des recettes de l'échéancier, §3.4),
  `{{#if avenant.a_un_precedent is Oui}}` (« annule et remplace l'avenant
  {{avenant.reference_precedente}} » → « … l'avenant 3985/BC1/AV1 », le précédent **de la même
  nature** : le BC AV1 pour le BC AV2, jamais un rectificatif ni une rupture).
  `etude.dernier_avenant.*`, `etude.dernier_rectificatif.*`, `avenant.numero_precedent` et
  `avenant.reference_precedente` s'impriment **vides** quand ils sont sans objet : ne les écrire
  que dans le bloc de leur condition.

**Liste facultative.** Une liste dont un rendu (un tableau…) est **dans** un bloc conditionnel
devient facultative : vide, elle retire ce bloc entier au lieu de refuser la génération. C'est
la manière d'écrire « tableau des éléments à fournir, s'il y en a ».

**Balise d'un bloc retiré.** Une balise que **seuls** des blocs retirés portent (blocs, lignes,
diapositives ou groupes conditionnels) n'est pas exigée : sans valeur, elle ne refuse pas la
génération, dès la vérification. C'est le SIRET d'un client particulier, posé dans une ligne
`{{#if type_client is Entreprise}}`. Une balise qui figure aussi hors de ces blocs reste
exigée. Il en va de même de la donnée d'une condition imbriquée dans un bloc retiré.

**Conditions par élément.** Dans un **modèle** — une diapositive répétée (§3.1), la ligne
modèle d'un tableau (§2.1, §3.3) —, une condition peut interroger **l'élément** que le modèle
reproduit. Elle est alors décidée **pour chaque élément** : chaque copie, chaque ligne a la
sienne.

| Condition | Écriture | Exemple |
|---|---|---|
| Sa liste est vide, non vide | `<élément>.<liste> empty`, `not empty` | `{{#if phase.livrables not empty}}` |
| Sa liste compte | `<élément>.<liste> count <n>`, `count at least <n>` | `{{#if phase.livrables count 1}}` |
| Son champ vaut | `<élément>.<champ> is <texte>` | `{{#if phase.estimation is OFFERT}}` |

- `<élément>.<liste>` : un champ d'élément qui est une liste — aujourd'hui `phase.livrables`
  (et `phase_intervenant.livrables`) et `livrable.limites` ;
- où elle se pose : sur une diapositive répétée, dans le titre d'un **groupe** (§3.5), en tête
  d'une **ligne de tableau** (§3.5), ou en **bloc du texte** d'une forme ; dans la ligne modèle
  d'un tableau, en bloc du texte d'une cellule (§2.1). Ailleurs, le contrôle la refuse : hors
  de son modèle, `phase.livrables` ne désigne aucune phase. Dans les notes d'une diapositive
  répétée, elle retirerait une copie entière : elle y est refusée aussi ;
- **bloc du texte** : `{{#if …}}` et `{{/if}}` dans le même texte (la même forme, la même
  cellule), autour de quelques mots, d'une phrase ou de plusieurs paragraphes. Gardé, le bloc
  perd ses deux marques ; retiré, il part entier. Une ligne qui ne portait que des blocs retirés
  ou des marques disparaît avec eux : pas de ligne vide. Les blocs s'imbriquent. Une condition
  sur toute l'étude (`type_client is Entreprise`) s'y écrit aussi ;
- une balise posée dans un bloc retiré **pour cet élément** n'est ni lue ni exigée pour lui : la
  phrase de recette d'une phase sans livrable ne refuse rien. Une balise ordinaire du bloc n'est
  dispensée, dès la vérification, que si le bloc est retiré de **chaque** élément.

Exemple — la **phrase de recette** de la diapositive d'une phase (notes `{{#repeat phases}}`),
écrite à la suite de la description, dans la même forme :

```
{{phase.description}}
{{#if phase.livrables count 1}}À l'issue de la phase {{phase.numero}}, démarrera une phase de recette destinée à valider le livrable {{phase.livrables_noms}}, nommé par la suite {{phase.livrables_reperes}}. Cette phase de recette se déroulera selon les modalités prévues dans la convention d'étude.{{/if}}{{#if phase.livrables count at least 2}}À l'issue de la phase {{phase.numero}}, démarrera une phase de recette destinée à valider les livrables {{phase.livrables_noms}}, nommés par la suite {{phase.livrables_reperes}} respectivement. Cette phase de recette se déroulera selon les modalités prévues dans la convention d'étude.{{/if}}
```

Une phase sans livrable garde sa seule description ; une phase à un livrable lit « …valider le
livrable "Spécifications", nommé par la suite "Livrable L1". … » ; une phase à deux,
« …valider les livrables "Code" et "Guide", nommés par la suite "Livrable L2" et
"Livrable L3" respectivement. … ». Les guillemets sont droits ("…"), ceux que tape un rédacteur
qui retouche le document. Chaque marque s'écrit d'un seul trait (§1.1).

### 1.4 Contrôle du template

À l'association d'un template à un type, et à chaque comparaison avec ses balises, l'écran des
types de documents lit les marqueurs et **nomme ce qui ne va pas** : bloc non fermé, fermeture
sans ouverture, condition ou liste inconnue, champ inconnu, marque mal placée, ligne modèle
ambiguë, zone absente ou trop petite, légende absente, variantes de même capacité, renvoi à une
section qu'aucune diapositive n'ouvre. Le template s'associe quand même, mais sa génération est
refusée — avant toute copie — tant que ces marqueurs restent mal formés.

**Balises exigées, template par template.** Les balises d'un type valent pour tous ses
templates (un par type de contrat, et celui du type) ; la génération n'exige que celles que
porte **le template retenu** pour l'étude, données des conditions comprises. Une balise déclarée
pour le template BC d'un PVF ne refuse pas le PVF d'une étude CE. Une balise écrite seulement
dans les **notes du présentateur** d'un Slides, que la vérification ne lit pas, est remplie si
elle a une valeur, mais n'est jamais exigée.

**Vérification complète.** L'aperçu rejoue la composition sur le template, sans rien copier :
un livrable sans format, une liste obligatoire vide, une semaine de phase manquante ou une étude
trop longue pour son échéancier sont annoncés avant la génération, qui les refuse sans créer de
fichier. Il les annonce un par un : une fois le premier corrigé, l'aperçu suivant dit le
prochain.

**Valeurs à accolades.** Une donnée qui contient elle-même `{{…}}` — un livrable nommé
« Rapport {{numero}} » — est imprimée telle quelle : un séparateur invisible est glissé entre
ses accolades, si bien qu'elle n'est ni remplacée comme une balise, ni laissée comme une balise
inconnue.

**Ancienne syntaxe française.** Un template écrit avant le 2026-10-20 peut porter les anciens
mots-clés français. Ils ne sont plus interprétés : le contrôle nomme chacun, avec la forme à
écrire (« « {{#si livrables vide}} » est de l'ancienne syntaxe : « #si » n'existe plus,
écrivez « {{#if livrables empty}} » »), et la génération est refusée jusqu'à leur remplacement.

| Ancienne forme | Forme à écrire |
|---|---|
| `{{#si …}}` … `{{/si}}` | `{{#if …}}` … `{{/if}}` |
| `{{#repeter <liste>}}` | `{{#repeat <liste>}}` |
| `{{#grille <liste>}}` | `{{#grid <liste>}}` |
| `{{#echeancier}}` | `{{#timeline}}` |
| `{{#annexe}}` | `{{#appendix}}` |
| `{{#pages_annexe}}` | `{{#appendix_pages}}` |
| `{{#suite}}` | `{{#continued}}` |
| `<balise> vaut <texte>` | `<balise> is <texte>` |
| `<liste> vide`, `<liste> non vide` | `<liste> empty`, `<liste> not empty` |
| `<liste> compte <n>`, `<liste> compte au moins <n>` | `<liste> count <n>`, `<liste> count at least <n>` |
| texte alternatif `recette` | `acceptance` |
| texte alternatif `jalon envoye`, `jalon valide` | `milestone sent`, `milestone validated` |

`{{#section …}}`, `{{#page …}}`, `{{#pages}}` et les textes alternatifs `zone`, `option` et
`phase` ne changent pas.

### 1.5 Civilité des personnes

N'écrivez pas « M. » ou « Monsieur » en dur devant un nom, celui du président compris : la
personne peut être une femme. Écrivez une balise de civilité, qui suit la personne. Chaque
personne en a deux, dont la clé reprend le chemin de la source (comme toute balise) :

| Personne | Abrégée (« M. », « Mme ») | En toutes lettres (« Monsieur », « Madame ») |
|---|---|---|
| Client | `{{client.civilite}}` | `{{client.civilite_longue}}` |
| Signataire | `{{signataire.civilite}}` | `{{signataire.civilite_longue}}` |
| Payeur | `{{payeur.civilite}}` | `{{payeur.civilite_longue}}` |
| Intervenant du document (RM, RMAV) | `{{intervenant.civilite}}` | `{{intervenant.civilite_longue}}` |
| Président | `{{president.civilite}}` | `{{president.civilite_longue}}` |
| Secrétaire général | `{{secretaire_general.civilite}}` | `{{secretaire_general.civilite_longue}}` |
| Trésorier | `{{tresorier.civilite}}` | `{{tresorier.civilite_longue}}` |
| Chef de projet | `{{contacts.chef_projet.civilite}}` | `{{contacts.chef_projet.civilite_longue}}` |
| Responsable suivi d'étude | `{{contacts.responsable_suivi.civilite}}` | `{{contacts.responsable_suivi.civilite_longue}}` |

Dans la ligne modèle d'un tableau des intervenants, `{{intervenant.civilite}}` et
`{{intervenant.civilite_longue}}` donnent la civilité de chaque intervenant (§1.2).

Exemple : `{{president.civilite}} {{president.nom_complet}}` → « Mme Noa PETIT ».

Devant un nom, employez la forme abrégée, pour toutes les personnes d'un même document. La forme
en toutes lettres ne s'emploie que sans nom après elle (« Madame, », en formule d'appel).

**Noms de famille.** Le nom de famille d'une personne s'imprime en majuscules, accents compris :
`<personne>.nom` → « BÉRARD », `<personne>.nom_complet` → « Élodie BÉRARD », quelle que soit
la saisie dans HubSpot ou ETIC Members. Le prénom garde la sienne. Un membre d'ETIC dont la
fiche n'a pas prénom et nom garde son nom affiché, tel quel.

**D'où vient la civilité.** Pour un contact HubSpot (client, signataire, payeur, intervenant) :
sa propriété « Civilité contact » (`M.` ou `Mme.`). Pour un membre d'ETIC (dirigeants, contacts
ETIC) : le champ « Civilité » de sa fiche ETIC Members. Si elle n'est pas renseignée, ou si elle
vaut autre chose, la génération est refusée et le message dit sur quelle fiche la compléter.

**Accords en genre.** Aucun mot écrit en dur ne s'accorde avec une personne : tournez la phrase,
ou employez une balise qui suit la civilité.

- Le titre d'un dirigeant : `{{president.titre}}` (« Président », « Présidente »),
  `{{secretaire_general.titre}}`, `{{tresorier.titre}}`. Posé après le nom, sans article ni
  possessif : `{{president.civilite}} {{president.nom_complet}}, {{president.titre}}` → « Mme
  Noa PETIT, Présidente » ; dans un bloc de signature, seul sur sa ligne.
- Les intervenants de l'étude en une phrase, chacun avec sa civilité :
  `{{intervenants_civilite_nom}}` → « M. Paul ROY et Mme Léa MARTIN ». Un intervenant sans
  civilité refuse la génération, comme les autres balises de civilité.
- La fonction d'un contact HubSpot n'a pas de balise accordée : pas d'article devant, posez-la
  après le nom, `{{signataire.civilite}} {{signataire.prenom}} {{signataire.nom}},
  {{signataire.fonction}}` → « Mme Léa MARTIN, Cheffe d'entreprise », et dans un bloc de
  signature, seule sur sa ligne. Elle s'imprime telle que HubSpot la tient, majuscule comprise.

### 1.6 Citer le contrat modifié

Un document généré après une modification du contrat (RM, RMAV, PVF, PVFR…) le cite tel qu'il
est en vigueur. Deux sortes de modification comptent, lues sur le document du contrat de l'étude
(la CE, la CC ou le BC) ; les **ruptures** (CERU, BCRU) ne comptent jamais.

| Source | Valeur | Exemple |
|---|---|---|
| `etude.avenant_signe` | « Oui » si un avenant (CEAV, CCAV, BCAV) est signé | `Oui` |
| `etude.dernier_avenant.numero` | Son numéro parmi les avenants de sa nature | `2` |
| `etude.dernier_avenant.reference` | Sa référence (§1.7) | `3732/CE/AV1`, `3985/BC1/AV2` |
| `etude.rectificatif_signe` | « Oui » si un bon de commande rectificatif est signé | `Oui` |
| `etude.dernier_rectificatif.numero` | Son numéro parmi les rectificatifs | `1` |
| `etude.dernier_rectificatif.reference` | Sa référence | `3985/BC1/RE1` |
| `etude.contrat_en_vigueur.reference` | Le dernier rectificatif signé, sinon le contrat de l'étude | `3985/BC1/RE1`, `3985/BC1`, `3732/CE` |
| `etude.contrat_en_vigueur.designation` | La même, précédée de ce qu'elle désigne | « bon de commande rectificatif 3985/BC1/RE1 », « bon de commande 3985/BC1 », « convention d'étude 3732/CE », « convention-cadre 3985/CC » |

- **Après un bon de commande rectificatif signé**, il est cité **à la place** du BC, qu'il
  réécrit en entier : « telles que décrites dans le {{etude.contrat_en_vigueur.designation}} » →
  « telles que décrites dans le bon de commande rectificatif 3985/BC1/RE1 » (sans rectificatif :
  « … dans le bon de commande 3985/BC1 »). Pour une liste de références, un paragraphe
  `{{#if etude.rectificatif_signe is Oui}}` : « Nos réf. : {{etude.reference}},
  {{etude.dernier_rectificatif.reference}} » → « Nos réf. : 3985/BC1, 3985/BC1/RE1 ».
- **Après un avenant signé**, sa mention **s'ajoute**, dans un paragraphe
  `{{#if etude.avenant_signe is Oui}}` : « {{etude.contrat_en_vigueur.reference}} modifiée par
  l'avenant {{etude.dernier_avenant.reference}} » → « 3732/CE modifiée par l'avenant
  3732/CE/AV1 » ; sous un BC, « 3985/BC1 modifié par l'avenant 3985/BC1/AV1 ». Un avenant créé
  **avant** le dernier rectificatif signé n'est plus cité : le rectificatif l'a remplacé.

Chaque nature d'avenant se numérote à part au même document : BC AV1, BC AV2… ; BC RE1… ;
CE AV1… pour une CE. La rupture, unique, n'a pas de numéro.

### 1.7 Références et numéro d'intervenant

Une référence se lit `<étude>/<document>/<modification>` : chaque « / » descend d'un cran. Le
contrat n'apparaît que pour lui-même et pour ses modifications ; un RM ou un PV s'exécute dans
son cadre sans le modifier. Sous une CC, l'étude d'un BC est `3985/BC1` (le BC n° 1 de la CC
3985, identifiant `39851`), et le BC est cette étude même. Toutes ces références sont calculées
à la génération : ne plus écrire « D1/33/… », « C64/CC/… », « AV/… », « BCR… » ni « PV/… » dans
un template.

| Source | Ce qu'elle rend | Sous une CE (3732) | Sous un BC (39851) |
|---|---|---|---|
| `etude.reference` | La référence du contrat de l'étude | `3732/CE` | `3985/BC1` |
| `etude.reference_cc` | La référence de la convention-cadre : à citer dans un template de BC (« associé à la convention-cadre {{etude.reference_cc}} »). Déclarée sur un type qui a un template CE et un template BC, elle n'est exigée que du template qui la porte (§1.4) ; écrite dans un template retenu pour une CE, elle refuse la génération | manquante | `3985/CC` |
| `document.reference` | La référence du document généré, pour son en-tête | `3732/CE/AV1`, `3732/RM2`, `3732/PVF` | `3985/BC1/RE1`, `3985/BC1/RM1/AV1` |
| `avenant.reference_origine` | La référence du document que l'avenant complète | `3732/CE`, `3732/RM2` | `3985/BC1`, `3985/BC1/RM1` |
| `avenant.reference_precedente` | La référence de l'avenant précédent de sa nature, vide pour le premier et pour une rupture | `3732/CE/AV1` | `3985/BC1/AV1` |
| `intervenant.numero` | Le numéro de l'intervenant du document : le rang de son premier RM dans l'étude | `2` | `1` |
| `intervenant.reference_rm` | La référence du RM de l'intervenant du document | `3732/RM2` | `3985/BC1/RM1` |
| `livrable.piece_validation` | La pièce qui valide le livrable : son PVFR envoyé ou signé, le PVF sinon | `3732/PVFR2`, `3732/PVF` | `3985/BC1/PVFR1`, `3985/BC1/PVF` |

Formes des documents : `3732/PC`, `3732/NDA`, `3732/CE`, `3732/CE/AV1`, `3732/CE/RU`,
`3732/RM2`, `3732/RM2/AV1`, `3732/RM2/RU`, `3732/PVFR2`, `3732/PVF` ; sous une CC, `3985/CC`,
`3985/CC/AV1` ; sous un BC, `3985/BC1`, `3985/BC1/AV1`, `3985/BC1/RE1`, `3985/BC1/RU`,
`3985/BC1/RM1`, `3985/BC1/PVFR1`, `3985/BC1/PVF`, `3985/BC1/PC`, `3985/BC1/NDA`. Un type libre :
`3732/CR` ; un type libre déclaré avenant d'une CE : `3732/CE/XY1`.

Exemples de phrases :

- en-tête de tout document : « Réf. : {{document.reference}} » → « Réf. : 3732/RM2/AV1 » ;
- titre d'un avenant : « Avenant {{document.reference}} à la convention d'étude
  {{avenant.reference_origine}} » → « Avenant 3732/CE/AV1 à la convention d'étude 3732/CE » ;
- avenant suivant, dans `{{#if avenant.a_un_precedent is Oui}}` : « Il annule et remplace
  l'avenant {{avenant.reference_precedente}} » → « … l'avenant 3732/CE/AV1 » ;
- rupture : « Avenant de rupture {{document.reference}} de la convention d'étude
  {{avenant.reference_origine}} » → « Avenant de rupture 3732/CE/RU de la convention d'étude
  3732/CE » ;
- RM, à la place de `{NUMINTER}` : « Récapitulatif de mission n° {{intervenant.numero}} »
  → « … n° 2 », ou « Réf. : {{intervenant.reference_rm}} » → « Réf. : 3732/RM2 » ;
- RMAV : « Avenant {{document.reference}} au récapitulatif de mission
  {{avenant.reference_origine}} » → « Avenant 3732/RM2/AV1 au récapitulatif de mission
  3732/RM2 » ;
- PVFR : « Procès-verbal de fin de recette {{livrable.piece_validation}} » → « … 3732/PVFR2 » ;
  PVF, liste des pièces : `{{livrable.piece_validation}}` dans la ligne modèle des livrables ;
- contrat cité par un RM sous un BC : « dans le cadre du {{etude.contrat_en_vigueur.designation}}
  » → « dans le cadre du bon de commande 3985/BC1 ».

Le **numéro d'intervenant** est le rang du premier RM de l'intervenant dans l'étude : le premier
intervenant qui reçoit un RM, généré ou importé, est le n° 1. Il ne bouge plus ensuite, ni quand
un RM est régénéré, ni quand un intervenant est ajouté ou retiré. Il manque tant que
l'intervenant n'a pas de RM, et ne s'emploie que sur un document intervenant (RM, RMAV, RMRU).

### 1.8 Emplacements de signature

Un document envoyé en **signature électronique** dit où chaque signataire signe par une
directive posée dans son template, à l'endroit exact de la signature :

| Directive | Signataire |
|---|---|
| `{{#signature president}}` | le président d'ETIC, qui signe le premier |
| `{{#signature recipient}}` | la contrepartie : le contact « Signataire » du client, ou l'intervenant d'un RM |

- **Où la poser** : dans le texte du document — un paragraphe du corps ou une cellule de
  tableau en Docs, une forme ou une cellule de tableau en Slides —, à l'endroit où la signature
  doit apparaître. Seule dans son paragraphe ou sa cellule, elle est placée exactement ; précédée
  de texte sur la même ligne (« Pour ETIC : {{#signature president}} »), sa position est estimée.
- **En texte blanc** : la directive reste dans le document généré et dans son PDF, où elle sert
  de repère ; écrite en blanc, elle ne se voit pas. Ce n'est pas une balise : rien ne la
  remplace, et la génération ne la signale jamais comme une balise restée en clair.
- **Une seule fois chacune**, dans le document généré : ni dans un en-tête ou un pied de page
  (répétés sur chaque page), ni dans les notes du présentateur ou le texte alternatif d'une
  forme (absents du PDF), ni sur une diapositive répétée — le contrôle du template signale ces
  places (« directive mal placée »). Ni non plus dans la ligne modèle d'un tableau à lignes
  répétées, que le contrôle ne voit pas : la directive serait copiée sur chaque ligne. Dans un
  bloc conditionnel, elle part avec le bloc retiré.
- **Syntaxe anglaise seule** : `president` et `recipient`, sans accent ni majuscule ; tout autre
  mot (« président », « client ») est signalé au contrôle.

Un type de document signable dont le template ne porte pas les deux directives reçoit un
**avertissement** au contrôle du template : la génération n'est pas refusée, mais l'envoi en
signature le sera tant que la directive manque au PDF, comme quand elle y figure deux fois.

---

## 2. Google Docs

### 2.1 Tableau à lignes répétées

Un tableau se reconnaît à sa **ligne modèle** : la ligne qui porte des balises d'élément.

- les lignes **au-dessus** forment l'**en-tête**. La génération l'épingle : il se répète en haut
  de chaque page quand le tableau en occupe plusieurs ;
- la ligne modèle est reproduite **une fois par élément**, dans l'ordre de la liste ;
- les lignes **au-dessous** sont des **lignes fixes** (un total, une mention) : elles restent
  après les lignes répétées, avec leurs balises ordinaires.

Exemple — le tableau des livrables d'un procès-verbal de fin d'étude :

| Livrable | Description | Pièce de validation |
|---|---|---|
| `{{livrable.nom}}` (`{{livrable.format}}`) | `{{livrable.fonctionnalites}}` | `Recette du {{date_recette}}` |
| Nombre de livrables | | `{{nb_livrables}}` |

Avec trois livrables, le document porte l'en-tête, trois lignes remplies, puis la ligne
« Nombre de livrables ». Une cellule peut mêler texte, balises d'élément et balises ordinaires ;
une valeur sur plusieurs lignes y crée plusieurs paragraphes. Une cellule de la ligne modèle peut
aussi porter des **blocs du texte**, décidés pour chaque ligne (§1.3, conditions par élément) :
`{{#if phase.livrables empty}}—{{/if}}{{#if phase.livrables not empty}}{{phase.livrables_reperes}}{{/if}}`.

Règles :

- **une** ligne modèle par tableau, et **une** liste par ligne modèle ;
- pas de cellule fusionnée ni de tableau imbriqué dans la ligne modèle ;
- le tableau est dans le **corps** du document, pas dans un en-tête ni dans un autre tableau ;
- le style d'une ligne produite est celui que Docs donne à une ligne insérée sous la ligne
  modèle : celui de la ligne modèle (à vérifier sur chaque nouveau template : voir §4).

### 2.2 Bloc conditionnel

Un bloc s'encadre de deux balises, **chacune seule dans son paragraphe**, dans le corps du
document :

```
{{#if type_client is Entreprise}}
Le présent procès-verbal est signé par le représentant légal de l'entreprise.
{{/if}}
```

- gardé, le bloc perd ses deux paragraphes de balise ; retiré, tout part, de `{{#if}}` à
  `{{/if}}` compris ;
- un bloc encadre des paragraphes **et des tableaux entiers** ; un tableau à lignes répétées
  placé dans un bloc rend sa liste facultative (§1.3) :

  ```
  {{#if elements_client not empty}}
  Éléments à fournir par le client :
  [tableau dont la ligne modèle porte {{element_client.nom}}]
  {{/if}}
  ```

- les blocs s'imbriquent ; un bloc retiré emporte ceux qu'il contient ;
- **paragraphe vide résiduel** : Docs interdit de supprimer le retour à la ligne qui précède un
  tableau (ou un sommaire, un saut de section), comme le dernier du document. Une balise de bloc
  placée juste avant un tableau, ou en toute fin de document, perd son texte mais laisse un
  paragraphe vide. Pour l'éviter, laisser un paragraphe de texte entre la balise et le tableau ;
- pas de balise de bloc dans un tableau (sauf la ligne conditionnelle, §2.3, et les blocs du
  texte d'une ligne modèle, §2.1), un en-tête ou un pied de page.

**Bloc dans un paragraphe.** Un bloc peut aussi entourer **une partie d'un paragraphe** — une
incise, une phrase —, ses deux balises dans ce même paragraphe. Deux paragraphes qui ne
diffèrent que de quelques mots s'écrivent ainsi une seule fois :

```
Le Client valide le livrable conformément à la convention d'étude {{etude.reference}}, signée le {{dates.signature}}{{#if etude.avenant_signe is Oui}}, modifiée par l'avenant {{etude.dernier_avenant.reference}}{{/if}} et relative à l'étude "{{etude.titre}}".
```

- gardé, le bloc perd ses deux balises ; retiré, il part entier, de `{{#if` à `/if}}` : les
  espaces et la ponctuation qui ne valent que pour lui s'écrivent **dans** le bloc (ici la
  virgule et l'espace qui précèdent « modifiée ») ;
- un paragraphe que ses blocs retirés vident disparaît : `{{#if …}}Une clause.{{/if}}` écrit
  dans un seul paragraphe vaut le bloc de trois paragraphes. Comme pour une balise de bloc, un
  tel paragraphe placé juste avant un tableau, ou en toute fin de document, laisse un
  paragraphe vide (ci-dessus, « paragraphe vide résiduel ») ;
- plusieurs blocs, et des blocs imbriqués, se posent dans le même paragraphe ; un bloc dans un
  paragraphe se pose aussi dans un bloc de paragraphes ;
- une balise posée dans un bloc retiré n'est pas exigée (§1.3) ;
- les deux balises restent dans le même paragraphe : un bloc qui s'étend sur plusieurs
  paragraphes s'écrit avec ses balises seules dans leur paragraphe, comme ci-dessus. Une
  balise de bloc qui partage un paragraphe sans y être fermée est refusée au contrôle ;
- une condition par élément (`phase.livrables count 1`) ne s'y pose pas : le corps n'est le
  modèle d'aucune liste (§1.3).

### 2.3 Ligne de tableau conditionnelle

Une ligne d'un tableau est gardée ou retirée selon une condition du §1.3, écrite **en tête du
texte de sa première cellule**, sans `{{/if}}` :

| Coordonnées | |
|---|---|
| Étude | `{{numero}}` |
| `{{#if type_client is Entreprise}}`SIRET | `{{siret}}` |

- gardée, la ligne perd sa balise `{{#if …}}` et rien d'autre : écrire le texte de la cellule
  juste après elle (`{{#if type_client is Entreprise}}SIRET`), sans espace à garder ;
- retirée, la ligne part entière, ses balises avec elle : un SIRET vide ne refuse alors rien
  (§1.3, « balise d'un bloc retiré ») ;
- un tableau qui porte des lignes conditionnelles n'est pas un tableau à lignes répétées (§2.1),
  et garde au moins une ligne sans condition ; sinon, encadrer le tableau d'un bloc (§2.2) ;
- une balise de bloc ailleurs dans le tableau reste mal placée.

---

## 3. Google Slides

Ce qui vise une **diapositive entière** s'écrit dans ses **notes du présentateur**, sous forme
de directive. Les notes ne s'impriment pas, et la génération retire les directives — la ligne
entière quand la directive l'occupe seule. Une directive par ligne ; d'autres notes peuvent les
entourer, et restent. Une directive n'a pas sa place dans le texte d'une diapositive : seules
les balises de pagination (§3.6) s'y écrivent, et les blocs du texte d'une forme d'une
diapositive répétée ou d'une cellule d'une ligne modèle (§1.3, conditions par élément). Une
diapositive porte **un** rendu au plus :
`{{#repeat}}`, `{{#grid}}` ou `{{#timeline}}`.

Les **formes nommées** (zone, légende, style « option ») se désignent par leur **texte
alternatif** : clic droit → *Texte alternatif* → champ *Titre*. La casse et les accents n'y
comptent pas (« Milestone Sent » vaut « milestone sent »).

### 3.1 Diapositive répétée

Notes : `{{#repeat phases}}`. La diapositive est reproduite une fois par phase, dans l'ordre,
ses balises d'élément remplies pour chacune :

```
Phase {{phase.numero}} — {{phase.titre}}
{{phase.description}}
```

Le texte doit tenir dans son cadre : la génération réduit sa taille si besoin, entre la taille
du modèle et un minimum lisible (10 pt). Un texte qui déborde encore n'est jamais coupé : la
génération aboutit et nomme la diapositive à reprendre (« Diapositive 7 (phase 3) : … »), dans
la fenêtre de génération de l'admin comme dans la carte.

- la place se calcule sur le texte **final**, balises remplacées ; c'est une estimation (la
  largeur moyenne d'un caractère), pas une mesure : vérifier les cas limites (§4) ;
- seul un cadre dont la taille de police est **posée** (menu *Taille de police*) est ajusté : un
  texte qui hérite sa taille du thème garde celle-ci, et n'est pas signalé ;
- un texte qui tient sur une seule ligne à la taille du modèle garde cette taille et n'est pas
  signalé, même dans un cadre bas (une pastille « Phase 3 ») : le template montre qu'il tient ;
- un cadre aux tailles mêlées (un titre en 24 pt, un texte en 14 pt) est réduit au prorata : le
  titre reste plus grand que le texte ;
- les balises d'une liste qui n'est pas celle de la diapositive y sont des balises ordinaires
  (§1.2) ; un tableau à lignes répétées n'a pas sa place sur une diapositive répétée ;
- ce qui ne vaut que pour certains éléments — la phrase de recette d'une phase qui livre — s'écrit
  en bloc du texte, dans un groupe ou une ligne conditionnels, décidés copie par copie (§1.3,
  conditions par élément). La taille du texte se choisit sur le texte que la copie garde.

Exemple — la diapositive d'un livrable (notes `{{#repeat livrables}}`), dont la puce « Limites »
ne paraît que sur un livrable qui en a — une ligne par limite :

```
{{livrable.nom}}
{{livrable.fonctionnalites}}
{{#if livrable.limites not empty}}Limites :
{{livrable.limites}}{{/if}}
```

### 3.2 Grille de cartes à variantes

Le template donne plusieurs **variantes** d'une même diapositive, une par capacité (4 cartes sur
une ligne, 10 sur deux…), chacune avec la directive `{{#grid phases}}` dans ses notes.

- une **carte** est un **groupe** de formes qui porte des balises d'élément (le groupe le plus
  extérieur, s'ils sont imbriqués) ; la capacité d'une variante est son nombre de cartes, et deux
  variantes n'ont pas la même ;
- les cartes se remplissent dans le **sens de lecture** : rangée par rangée, de haut en bas, et
  dans chaque rangée de gauche à droite. Deux cartes sont de la même rangée quand leurs hauts
  diffèrent de moins de la moitié de la hauteur d'une carte ;
- la génération retient la plus petite variante qui contient toute la liste, supprime ses cartes
  en trop et les autres variantes ; au-delà de la plus grande capacité, elle pagine sur autant
  de copies de la plus petite variante qui le permet, cartes réparties également (14 phases, au
  plus 10 par diapositive → deux diapositives de 7) ;
- une balise est remplacée **en place**, dans le style de la balise elle-même : mettre en forme
  la balise (gras, taille), pas le texte qui l'entoure ;
- **style « option »** : une carte supplémentaire au texte alternatif `option`, posée sur la
  variante au même niveau que les autres (pas dans un groupe qu'elles n'ont pas), donne le style
  des cartes des phases optionnelles. La carte d'une phase optionnelle est remplacée par une
  copie de la carte « option », déplacée à sa place : les deux doivent donc avoir la même
  disposition. Elle ne compte pas dans la capacité et disparaît du document. Sans elle, une
  phase optionnelle garde le style des autres cartes, et la génération le signale ;
- une carte n'est pas un groupe conditionnel (§3.5) ; un groupe conditionnel peut être **dans**
  une carte ;
- une seule grille par liste : toutes les diapositives `{{#grid phases}}` sont les variantes
  de la même grille. `{{#section …}}` (§3.6) s'écrit dans les notes de **chaque** variante : seule
  la variante retenue reste.

### 3.3 Tableau dans une zone

Un tableau Slides se reconnaît, comme en Docs, à sa **ligne modèle** (§2.1) : en-tête au-dessus,
lignes fixes au-dessous. Il occupe une **zone** : une forme sans remplissage au texte
alternatif `zone`, posée sur la diapositive, qui borne sa hauteur.

- le tableau garde sa place : il s'étend de son bord haut jusqu'au **bas de la zone** au plus.
  La zone doit tenir l'en-tête, les lignes fixes et une ligne ; le contrôle signale une zone
  trop petite. Elle disparaît du document produit ;
- une ligne produite a la hauteur de la ligne modèle, ou plus quand son texte passe sur
  plusieurs lignes : la génération l'estime d'après le texte, la largeur de la colonne et la
  **taille de police posée** sur la cellule. Une cellule dont la taille est héritée du thème ne
  s'estime pas : sa ligne garde au moins la hauteur de la ligne modèle ;
- avec peu de lignes, leur hauteur s'étire pour remplir la zone, jusqu'à deux fois la hauteur
  de la ligne modèle ;
- quand les lignes ne tiennent pas dans la zone, elles se **tassent** avant toute diapositive
  de suite : lignes produites et lignes fixes sont réduites ensemble, jusqu'à la hauteur de leur
  texte à la taille de leurs cellules, marges comprises (une ligne de texte à 10 pt en demande
  16,8 pt). L'en-tête garde sa hauteur. Donner au template des lignes plus hautes que leur texte
  ne coûte donc pas de place ;
- au-delà, la diapositive est dupliquée en **diapositive de suite**, en-tête repris, lignes
  réparties également ; les lignes fixes (le total) ne figurent que sur la dernière. Une ligne
  trop haute pour la zone, même seule, n'est pas coupée : la génération nomme sa diapositive à
  reprendre ;
- **un** tableau à lignes répétées par diapositive, pas de cellule fusionnée dans sa ligne
  modèle ;
- une ligne produite naît vide : la génération y écrit le texte de la cellule modèle, à sa taille
  de police. Les autres attributs (police, gras, couleur) sont ceux que Slides donne à une ligne
  insérée sous la ligne modèle : à vérifier sur chaque nouveau template (§4).

### 3.4 Échéancier

Notes : `{{#timeline}}`. La diapositive porte :

- un **tableau** : une ligne d'en-tête, et dessous une ligne modèle aux balises des phases
  (`{{phase.titre}}`, `Phase {{phase.numero}}`…). Les cellules de la ligne modèle qui portent du
  texte, en tête de ligne, sont les **colonnes de libellé** ; les suivantes, laissées vides, sont
  les **colonnes de temps**. Leur nombre dans le template est indifférent : la génération en
  ajoute (au style de la dernière) ou en retire, et leur donne une même largeur qui remplit la
  zone. Les unités de temps, « S1 », « S3–S4 » ou « M2 », et les dates (« 12/01 ») quand la
  signature est connue, s'écrivent dans la ligne d'en-tête, à la taille de police de ses
  cellules de temps ; ce que le template y écrit est remplacé ;
- la génération ajoute une ligne par phase, suivie de sa **recette** quand un livrable est
  rattaché à la phase : libellé « Recette », durée réglée dans les Paramètres — 2 semaines par
  défaut après la dernière phase non optionnelle (livrable final), 1 semaine après les autres.
  Toutes les lignes d'une diapositive ont la même hauteur : celle de la ligne modèle, ou, quand
  elles n'y tiennent pas, une hauteur tassée commune qui ne descend pas sous le libellé le plus
  haut, estimé à la taille **posée** des libellés et à la largeur de leurs colonnes, marges
  comprises (taille héritée du thème : pas de tassement). Un libellé long, qui passe à la ligne,
  tasse donc moins les lignes : le garder court. Les lignes sous la ligne modèle, s'il y en a, restent
  sur chaque diapositive ;
- une **zone** (texte alternatif `zone`) : le tableau garde sa place et s'étend au plus jusqu'au
  bord droit et au bas de la zone, qui disparaît du document. Elle doit tenir l'en-tête, une
  ligne et six colonnes de temps de 32 pt (la largeur minimale d'une colonne dans Slides) à
  droite des libellés ;
- une **légende** : des formes aux textes alternatifs `phase`, `acceptance` (la recette) et
  `option`, remplies d'une couleur pleine qui colore les barres — une phase optionnelle **et sa
  recette** prennent la couleur `option` —, et deux formes `milestone sent` (jalon envoyé) et
  `milestone validated` (jalon validé), **hors de tout groupe**, reproduites et centrées sur la fin de la semaine du jalon, au premier plan. La
  légende reste dans le document.

L'échelle (semaine, groupe de 2, 3 ou 4 semaines, mois) est la plus fine qui tienne dans la
largeur de la zone, entre 6 et 20 colonnes ; une étude courte est complétée de colonnes vides.
Une étude qui ne tient pas même au mois est refusée à la génération, en le disant. Au-delà de la
capacité de la zone, lignes tassées, l'échéancier continue sur une diapositive de suite, une phase restant avec
sa recette quand la place le permet. Écrire `{{#continued}}` à la fin du titre : il devient « (1/2) »,
« (2/2) », ou rien sur une seule diapositive.

Un livrable rattaché à aucune phase, ou à une phase que l'étude n'a pas, refuse la génération
d'un document à échéancier — et de lui seul : la recette en dépend.

**Lignes de recette en option.** La fenêtre de génération d'un document à échéancier demande
s'il dessine les recettes, pré-remplie avec le dernier choix fait pour l'étude (« avec » par
défaut). Sans recettes : une ligne par phase, aucune case de recette, pas de jalon « validé »
— la forme `milestone validated` est retirée de la diapositive —, le jalon « envoyé » reste ;
`{{etude.duree_semaines}}` s'arrête alors à la fin de la dernière phase non optionnelle. Pour
que la légende des recettes parte avec l'option, grouper la forme `acceptance` et les libellés
« Recette » et « Livrable validé » dans un groupe au texte alternatif
`{{#if etude.recettes_echeancier is Oui}}` (§3.5) ; la forme `milestone validated`, elle, reste
hors de tout groupe.

### 3.5 Diapositive, groupe ou ligne conditionnels

- Diapositive : `{{#if <condition>}}` dans ses notes. Fausse, la diapositive est supprimée.
  La liste qu'elle compose — sa liste répétée, celle de son tableau — devient facultative
  (§1.3) : vide, elle retire la diapositive au lieu de refuser la génération. Plusieurs
  conditions dans les mêmes notes doivent toutes être vraies.
- Groupe de formes : `{{#if <condition>}}` dans le **titre de son texte alternatif**. Faux, le
  groupe est supprimé, avec les groupes qu'il contient ; gardé, son texte alternatif garde la
  directive (invisible à l'impression).
- Ligne de tableau : `{{#if <condition>}}` en tête du texte de sa première cellule, comme en
  Docs (§2.3) — gardée, elle perd sa balise ; retirée, elle part entière. Pas de ligne
  conditionnelle dans un tableau à ligne modèle (§3.3) ni dans celui d'un échéancier (§3.4) ;
  sur une diapositive répétée, la ligne se règle sur chaque copie.
- Sur une diapositive répétée, la condition d'un groupe ou d'une ligne peut interroger
  l'élément de la copie (`{{#if phase.livrables not empty}}`) : elle est décidée copie par copie
  (§1.3, conditions par élément). Une forme seule n'est pas conditionnelle : la grouper avec une
  autre, ou écrire un bloc dans son texte. Dans un tableau d'une diapositive répétée, pas de
  bloc du texte : une ligne conditionnelle en tient lieu.

Exemple — la diapositive « Livrables clients », notes `{{#if elements_client not empty}}` : sans
élément à fournir, elle disparaît et la génération aboutit.

### 3.6 Sections et pagination

- `{{#section Budget}}` dans les notes d'une diapositive : la section « Budget » commence là ;
- `{{#appendix}}` : les annexes commencent là, jusqu'à la fin du document.

Dans le texte d'une diapositive (le sommaire, un pied de page), ces balises sont calculées
**après** la composition, quand le nombre de diapositives est connu :

| Balise | Valeur |
|---|---|
| `{{#page Budget}}` | numéro de la première diapositive de la section « Budget » |
| `{{#pages}}` | nombre total de diapositives |
| `{{#appendix_pages}}` | nombre de diapositives d'annexe |
| `{{#continued}}` | « (1/2) », « (2/2) »… sur les diapositives nées d'un même modèle (suite d'un tableau, d'une grille, d'un échéancier, copies d'une diapositive répétée) ; rien sur une diapositive seule |

- une diapositive dupliquée garde la section de son modèle : la section commence à la première
  d'entre elles. Les diapositives sont numérotées à partir de 1, page de garde comprise ;
- `{{#page X}}` sans diapositive qui ouvre la section « X » est signalé au contrôle. Si la seule
  diapositive qui l'ouvre est retirée par sa condition (§3.5), le numéro reste vide et la
  génération le signale : relire le sommaire.

### 3.7 Photo d'un membre

Une photo de la diapositive « Vos contacts » se remplace par celle de la fiche ETIC Members du
membre. Posez une image à sa place (n'importe laquelle : une photo de démonstration), à la taille
et au cadrage voulus, puis écrivez sa balise dans son **texte alternatif** (clic droit → *Texte
alternatif*) :

| Membre | Balise |
|---|---|
| Chef de projet | `{{contacts.chef_projet.photo}}` |
| Responsable suivi d'étude | `{{contacts.responsable_suivi.photo}}` |
| Président | `{{president.photo}}` |

- la balise est une balise ordinaire du référentiel, de source `contacts.chef_projet.photo`,
  `contacts.responsable_suivi.photo` ou `president.photo`, rattachée au type comme les autres ;
- la génération remplace l'image par la photo, à la même place et à la même taille, recadrée au
  centre ; le texte alternatif reste ;
- écrite dans le **texte** d'une forme, la balise est refusée : elle n'imprime rien ;
- un membre sans photo : la génération demande de confirmer, puis garde l'image du template —
  d'où l'intérêt d'une image neutre plutôt que la photo de quelqu'un d'autre ;
- une seule image par photo ; deux images empilées garderaient celle du dessous visible ;
- Google Slides seulement.

---

## 4. Avant de mettre un template en service

1. Ouvrir le type de document dans l'admin, onglet *Balises*, *Comparer au template* : la liste
   « à corriger » doit être vide.
2. Générer le document sur une étude de test aux listes courtes (1 élément) et longues
   (12 éléments et plus) : vérifier la pagination, l'en-tête répété, le style des lignes
   produites, et qu'aucune marque n'est restée en clair. En Slides, vérifier aussi qu'aucun
   tableau ne sort de sa zone, l'ordre et le style des cartes (une phase optionnelle comprise),
   la place des jalons de l'échéancier, les numéros du sommaire, et relire les diapositives
   qu'un avertissement nomme.
3. Tester chaque condition dans les deux sens (gardé, retiré).
4. Pour un type signable : vérifier que les deux directives de signature (§1.8) sont en blanc,
   une fois chacune, et ne disparaissent avec aucun bloc retiré.
