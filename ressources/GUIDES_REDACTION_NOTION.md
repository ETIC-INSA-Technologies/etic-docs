# Guides de rédaction à placer dans le Notion Commercial

**En attente.** Rien n'est écrit dans Notion : l'utilisateur mettra le Notion à jour d'un coup, quand ETIC
Docs sera plus avancé et que ses fonctionnalités bougeront moins (décision du 2026-10-21). Avant
d'insérer, relire les fiches (elles ont pu changer) et vérifier que les règles citées valent
toujours dans ETIC Docs.

Ces guides viennent de l'audit de contenu du 2026-10-20 (21 templates, 8 documents réels). Pour
chacun : l'emplacement proposé, la raison et le texte prêt à insérer, en Markdown Notion (syntaxe
relevée sur les fiches : `<callout>`, `<details>`, couleurs, tabulations pour l'imbrication).

## 0. Ce que montrent les fiches (lues le 2026-10-20)

| Page | Ce qui existe déjà | Conséquence |
|---|---|---|
| [PC \| Proposition Commerciale](https://app.notion.com/p/9305808ffb2e4cd9a00eed11e47175f9) | « Votre projet » : toggles contexte et objectifs (deux lignes), cahier des charges, méthodologie, échéancier, budget ; « Nos références » : une phrase | 4.19 **remplace** les deux lignes du toggle ; 4.21 **complète** « Nos références » |
| [CE \| Convention d'étude](https://app.notion.com/p/55e57fbea9164eb491bdfea0d54eba4b) | Toggles « Contexte et objectifs », « Champ de l'étude », « Frontières », « Démarche préconisée » (avec une liste « Règles »), « Budget et modalités de paiement » (frais ≥ 10 %, éco ≥ 1 %, JEH 80-450 €, concordance chiffres-lettres, règles des factures) | 4.20 se répartit dans ces toggles ; 4.22 renvoie aux règles du budget au lieu de les recopier |
| [BC \| Bon de Commande](https://app.notion.com/p/b882c6a9ee9244b486c6add40b5f0e98) | Renvoie à la fiche CE (« se rédigent à la manière d'une CE ») | Rien à ajouter : les guides placés dans la CE valent pour le BC |
| [Frontières-types](https://app.notion.com/p/ff76223bb088487685b39480749c6496) | Listes « La Junior-Entreprise n'assurera pas : » par prestation, où se mêlent exclusions et hypothèses | 4.20 y ajoute une section de tête : séparer les deux listes |
| [Relire un document contractuel](https://app.notion.com/p/2f8aea89befc4a29a692031bf653dfae) | Pièges par document : calculs et TVA, JEH ≤ 450 €, garantie, somme des JEH du RM, avenant qui reprend tout, facture intermédiaire ⇒ PVFR | 4.22 y devient une section transversale, sans répéter ces points |
| [Checklist Quali](https://app.notion.com/p/fb359598438647aca485f2ede0c57610) | Page de 2024 qui renvoie à l'extension Google Docs « ETIC Doc » | Pas d'emplacement pour la grille : un lien seulement (voir 4.22, C) |

**Tranché (2026-10-21)**

1. **Noms de clients réels** dans les exemples (Alcyon…) : **gardés**, les fiches sont internes.
2. **Formule des exclusions** : « **ETIC INSA Technologies** n'assurera pas », comme dans les
   documents réels.

**Points ouverts**

1. **Checklist Quali** : la page décrit l'extension « ETIC Doc » de l'ancien outil. Si elle n'est
   plus en usage depuis la génération par ETIC Docs, la page est à revoir à part.
2. **Libellé des JEH sur la facture de solde** : l'audit proposait "correspondant aux [17] JEH
   réalisés, dont [4] réglés par l'acompte". Il repose sur l'ancien modèle de la fiche CE (acompte =
   JEH des premières phases) ; depuis GEN-18, l'acompte est un pourcentage du total HT, et ETIC Docs
   n'imprime aucune phrase de solde (les factures sortent de Pennylane). Retiré de la grille ; à
   reprendre avec la trésorerie si besoin.
3. Les fiches citent encore le **PropalBot** et l'ancien ETIC Docs « à l'ancienne » : hors de cette
   tâche, non modifié.

**Décisions du 2026-10-20 appliquées dans les textes**

- Guillemets **droits** ("…") dans tout exemple de texte destiné à un document ; la prose des fiches
  garde leurs « » habituels. Règle rappelée en 4.20 et contrôlée en 4.22.
- Références `3732/CE`, `3732/CE/AV1`, `3732/CE/RU`, `3985/BC1`, `3985/BC1/RE1` (4.22, point 6).
- Montants en chiffres et en lettres écrits par ETIC Docs à la génération : les contrôles de format
  (4.22, points 1, 2 et 5) ne visent que les documents faits ou retouchés à la main.
- Plus de phrase « une réunion aura lieu… » après chaque phase : les réunions sont décrites une fois,
  dans « Suivi d'étude ».
- Pas de facture intermédiaire dans la PC : « 2 factures » (acompte, solde) ou « 1 facture » (solde).
- Phrase de recette seulement après une phase qui a un livrable, au texte du template
  (`docs/templates/GUIDE_MARQUEURS.md`, §1.3, conditions par élément) ; phase offerte : « OFFERT » au lieu de « N JEH ».
- Retirés des guides : numéros d'études d'origine (3973, 3645…), renvois aux balises et à l'audit.

---

## 1. Guide 4.19 : rédiger le contexte et les objectifs (PC, CE, BC)

### 1.A Emplacement principal

**Page** : [PC | Proposition Commerciale](https://app.notion.com/p/9305808ffb2e4cd9a00eed11e47175f9),
section « Votre projet », toggle **« Un rappel du contexte et des objectifs du projet »**.
**Action** : remplacer le contenu du toggle (la phrase « Interprète un maximum… » et les deux puces
« Contexte = … / Objectifs = … ») par le texte ci-dessous, qui les reprend.

**Raison** : la PC est le document où le contexte s'écrit en premier ; la CE et le BC le
récupèrent (« N'hésite pas à récupérer le contenu de la PC ! »). Le toggle existe et ne contient que
deux lignes : on le complète plutôt que de créer une page.

```markdown
<details>
<summary>Un rappel du **contexte** et des **objectifs** du projet</summary>
	Interprète un maximum en incluant les points de douleur que tu as réussi à identifier :
	- Contexte = sa situation, ses soucis
	- Objectifs = en quoi notre prestation va lui changer la vie
	**Le contexte : quatre à six phrases, dans cet ordre**
	1. **Qui est le client** : son activité, et le service qui fait la demande.
	2. **Sa situation actuelle** : ce qui ne va pas ou ce qui change, avec un chiffre si tu peux.
	3. **L'enjeu** : pourquoi maintenant (une échéance, un coût, un risque).
	4. **Ce qu'il attend d'ETIC**, en une phrase, sans outil ni technologie.
	5. **Les sources**, si le client t'a fourni un cahier des charges : "Cette proposition s'appuie sur…".
	**Les objectifs : deux ou trois puces**, à l'infinitif, chacune décrivant un **résultat pour le client**, pas une tâche :
	- ✅ "Disposer d'un référentiel de tests couvrant les processus Ventes, Finance, Supply Chain et Achat"
	- ❌ "Utiliser Copilot"
	<callout icon="⚠️" color="green_bg">
		**À éviter**
		- Les technologies dans le contexte : elles vont dans le cahier des charges
		- Recopier le contexte sur une autre slide (RSE, atouts…)
		- "Cette proposition" dans une CE ou un BC : écris "la présente convention", "le présent bon de commande"
		- L'élision oubliée dans les titres : "Contexte d'Alcyon", pas "Contexte de Alcyon"
		- Les guillemets courbes ou « » : dans le document, tous les guillemets sont droits ("…")
	</callout>
	<details>
	<summary>*Un exemple de contexte et d'objectifs de PC*</summary>
		> Alcyon renouvelle l'ensemble de son système d'information (CRM, ERP, WMS), sous la conduite de sa DSI. Le nouvel ERP, Microsoft Dynamics 365 Finance & Operations, doit entrer en service avec le CRM le 1er octobre 2027. D'ici là, chaque processus métier (Ventes, Finance, Supply Chain, Achat…) doit être couvert par des scénarios de test validés par les key users, soit une vingtaine de collaborateurs. Alcyon souhaite accélérer la production de ces scénarios et en suivre la couverture, en s'appuyant sur les WorkItems existants et sur une génération assistée par IA, toujours validée par un humain.
		> **Objectifs**
		> - Disposer, dans Azure DevOps, d'un référentiel complet de scénarios et de cas de test pour les processus métiers de l'ERP.
		> - Piloter l'avancement et la couverture des tests jusqu'à la mise en service.
	</details>
	<details>
	<summary>*Un exemple d'objectifs de bon de commande*</summary>
		> L'objectif du présent bon de commande est d'automatiser l'analyse documentaire des DCE. Il vise à :
		> - développer un pipeline d'analyse automatique des pièces écrites d'un DCE : import multiformat, extraction des exigences clés, détection des incohérences entre documents, synthèse exportable ;
		> - déployer cette solution sous forme d'application web sécurisée (HTTPS), conforme aux maquettes validées, et livrer sa documentation technique et utilisateur.
	</details>
</details>
```

### 1.B Renvoi depuis la CE

**Page** : [CE | Convention d'étude](https://app.notion.com/p/55e57fbea9164eb491bdfea0d54eba4b),
toggle **« Contexte et objectifs de l'étude »**, après la phrase rouge « Il faut que toute personne
extérieure soit capable de comprendre l'exactitude du projet… », avant le callout « N'hésite pas à
récupérer le contenu de la PC ! ».

**Raison** : le toggle fixe déjà ce qui est obligatoire (besoin général, société, service
demandeur : les points 1 et 4 du guide) ; une ligne suffit pour renvoyer à la méthode sans la
dupliquer. Le BC renvoie à la fiche CE : rien à ajouter sur sa page.

```markdown
	Pour l'ordre des phrases et la forme des objectifs, suis la méthode de la <mention-page url="https://app.notion.com/p/9305808ffb2e4cd9a00eed11e47175f9"/> (toggle « contexte et objectifs »). En reprenant le texte de la PC, remplace "cette proposition" par "la présente convention" (ou "le présent bon de commande").
```

---

## 2. Guide 4.20 : cahier des charges et démarche

Le guide couvre quatre sujets qui ont chacun déjà leur toggle dans la fiche CE : il s'y répartit,
plutôt que de devenir une page à part.

### 2.A Le livrable

**Page** : [CE | Convention d'étude](https://app.notion.com/p/55e57fbea9164eb491bdfea0d54eba4b),
toggle **« Champ de l'étude (cahier des charges, partie 1) »**, après le paragraphe « Pour donner un
ordre d'idée, cette partie doit faire au minimum une page… », avant « Un conseil : demander à
l'intervenant… ».

**Raison** : la fiche demande de « détailler tous les détails du service rendu » sans dire comment
décrire un livrable ; la PC (« voir tous les détails des livrables ») renvoie au même besoin.

```markdown
	<callout icon="📯" color="gray_bg">
		**Décrire un livrable** : pour chacun, cinq rubriques, aucune vide
		- **Contenu** : ce que contient le livrable
		- **Format** : fichier, support, langue (jamais "Format :" laissé vide)
		- **Ressources utilisées** : données, outils, documents du client
		- **Cas d'utilisation** : à quoi il servira chez le client
		- **Limites** : ce que le livrable n'est pas, par exemple "ne constitue pas un audit de conformité certifiant"
	</callout>
	**Listes longues : définis-les une fois.** Par exemple :
	> Les 10 typologies de documents traitées (ci-après "les Documents") sont : 1. Notices de vente ; 2. Étude thermique ; …
	Ensuite, écris "les Documents" ou "les documents 1 à 6", sans recopier la liste.
```

### 2.B Exclusions et hypothèses

**Page** : même fiche CE, toggle **« Frontières de l'étude (cahier des charges, partie 2) »**, après
la phrase rouge « Il faut y mettre toutes les fonctionnalités qui ne sont pas assurées par
l'intervenant ! (ex : …) ».

**Raison** : la fiche décrit les frontières, mais pas la séparation entre ce qu'on ne fait pas et
les conditions dans lesquelles on travaille ; c'est l'erreur la plus fréquente des documents relus.

```markdown
	**Deux listes séparées** : ce qu'on ne fait pas, et les conditions dans lesquelles on le fait. "Le coût des appels API est à la charge du client" n'est pas une prestation exclue, c'est une hypothèse.
	<callout icon="🦈" color="gray_bg">
		**Hors périmètre** : ETIC INSA Technologies n'assurera pas :
		- la maintenance évolutive après la période de garantie ;
		- l'hébergement de la solution ;
		- <span color="yellow">\[…\]</span>
		**Hypothèses et conditions**
		- Le coût des appels aux modèles d'IA est à la charge du Client, qui les souscrit directement.
		- Les résultats sont optimisés pour des DCE de structure proche des dossiers de référence.
	</callout>
	Chaque exclusion commence par un article ("la", "le", "les") et ne répète ni "non inclus" ni "exclu" : la phrase d'introduction porte déjà la négation.
	Pour des listes toutes prêtes par type de prestation : <mention-page url="https://app.notion.com/p/ff76223bb088487685b39480749c6496"/>
```

### 2.C Section de tête de « Frontières-types »

**Page** : [Frontières-types pour définir un cahier des charges](https://app.notion.com/p/ff76223bb088487685b39480749c6496),
nouvelle section **entre** la phrase d'introduction en italique et « Frontières classiques à mettre
quasiment partout ».

**Raison** : les listes de la page mêlent les deux natures (ex. « Conception d'un objet » : « La prise
en charge des frais d'achat de matériel » est une hypothèse, « La production de plus d'un prototype »
une exclusion). Une section de tête suffit ; réécrire chaque liste est hors de cette tâche.

```markdown
### **Avant de piocher : exclusions et hypothèses** {color="gray_bg"}
Une frontière dit ce qu'ETIC INSA Technologies **ne fera pas**. Une condition de travail (un coût à la charge du client, un format d'entrée attendu, des données fournies à une date) est une **hypothèse** : mets-la dans une seconde liste, "Hypothèses et conditions", juste après.
- Chaque ligne commence par un article ("la", "le", "les") : la négation est déjà dans "n'assurera pas".
- Les guillemets du document sont droits : "…".
```

### 2.D La démarche : modèle de phase et règles

**Page** : même fiche CE, toggle **« Démarche préconisée »**. Deux ajouts :
1. à la liste « Règles : » existante (après « Les phases contenant un livrable doivent l'indiquer
   clairement… »), les quatre puces ci-dessous ;
2. après le paragraphe « Les phases doivent être tarifées en nombres de JEH entiers, ou offertes
   entièrement. », le toggle « Modèle de phase ».

**Raison** : la fiche donne déjà les règles de fond (phase d'analyse d'abord, succession logique,
JEH entiers) ; il manque la forme d'une phase et la règle de la phrase de recette. Le point
« aucun descriptif de phase ne contredit le cahier des charges » est déjà dans « Relire un document
contractuel » : non répété.

Puces à ajouter à « Règles : » :

```markdown
	- La phrase de recette ne suit **que les phases qui remettent un livrable**, avec le bon numéro de phase. ETIC Docs l'écrit seul à la génération ; dans un document fait à la main, même règle 📯
	- Pas de phrase "une réunion aura lieu…" après chaque phase : les réunions sont décrites une fois, dans la slide "Suivi d'étude" 🗓️
	- Pas de phase de travail nommée "Recette" : la recette suit la remise d'un livrable, elle n'est pas une phase de l'intervenant 🚫
	- Une phase offerte de "tests et correctifs" après livraison est bornée dans le temps, pour ne pas recouvrir la garantie ⏳
```

Toggle à ajouter :

```markdown
	<details>
	<summary>*Modèle de phase*</summary>
		<callout icon="🦈" color="gray_bg">
			**Phase <span color="yellow">\[n\]</span> : <span color="yellow">\[titre\]</span>**
			L'objectif de cette phase est de <span color="yellow">\[résultat pour le client\]</span>.
			Nous réaliserons donc :
			- <span color="yellow">\[travail 1\]</span> ;
			- <span color="yellow">\[travail 2\]</span> ;
			- <span color="yellow">\[…\]</span>
			Sortie de phase : <span color="yellow">\[ce qui est produit ou validé\]</span>.
			*Seulement si la phase remet un livrable :* À l'issue de la phase <span color="yellow">\[n\]</span>, démarrera une phase de recette destinée à valider le livrable "<span color="yellow">\[nom\]</span>", nommé par la suite "Livrable L<span color="yellow">\[x\]</span>". Cette phase de recette se déroulera selon les modalités prévues dans la convention d'étude *(ou : le bon de commande)*.
			Estimation : <span color="yellow">\[x\]</span> JEH (ou OFFERT pour une phase offerte), <span color="yellow">\[y\]</span> semaines.
		</callout>
		Avec deux livrables ou plus : "…destinée à valider les livrables "A" et "B", nommés par la suite "Livrable L2" et "Livrable L3" respectivement."
	</details>
```

### 2.E Renvoi depuis la PC

**Page** : [PC | Proposition Commerciale](https://app.notion.com/p/9305808ffb2e4cd9a00eed11e47175f9),
toggles **« Un cahier des charges détaillant la prestation »** (après le callout « Ne laisse pas de
zone de flou ! ») et **« La méthodologie employée »** (après le callout « Commence toujours par une
phase d'analyse ! »). Une ligne chacun, pour ne pas dupliquer 2.A à 2.D.

```markdown
	Pour décrire un livrable et séparer exclusions et hypothèses : voir les toggles « Champ de l'étude » et « Frontières de l'étude » de la <mention-page url="https://app.notion.com/p/55e57fbea9164eb491bdfea0d54eba4b"/>.
```

```markdown
	Un modèle de phase et les règles de la phrase de recette sont dans le toggle « Démarche préconisée » de la <mention-page url="https://app.notion.com/p/55e57fbea9164eb491bdfea0d54eba4b"/>.
```

---

## 3. Guide 4.21 : slide « Nos références » (PC)

**Page** : [PC | Proposition Commerciale](https://app.notion.com/p/9305808ffb2e4cd9a00eed11e47175f9),
section **« Nos références »**, juste après le paragraphe « Utilise des exemples de projets proches
de la prestation… ».

**Raison** : la section dit quoi montrer (des projets proches) mais pas comment ; c'est le seul
endroit où la slide est décrite.

```markdown
Chaque référence a la même structure, en trois blocs :
<callout icon="🦈" color="gray_bg">
	**<span color="yellow">\[Titre court de l'étude\]</span> - <span color="yellow">\[Client\]</span>** · <span color="yellow">\[domaine\]</span>
	**Le besoin** : <span color="yellow">\[une à deux phrases\]</span>.
	**Ce que nous avons fait** : <span color="yellow">\[trois puces\]</span>.
	**Le résultat** : <span color="yellow">\[un bénéfice concret ou mesurable pour le client\]</span>.
</callout>
<callout icon="⚠️" color="green_bg">
	Vérifie que chaque client cité a **accepté d'être cité** ! Sinon, décris-le sans le nommer ("un industriel de l'agroalimentaire").
</callout>
```

---

## 4. Guide 4.22 : grille montants, JEH et dates avant envoi

### 4.A Emplacement principal

**Page** : [Relire un document contractuel (Les pièges classiques)](https://app.notion.com/p/2f8aea89befc4a29a692031bf653dfae),
nouvelle section **après le dernier point, « Procès Verbal de Fin d'Etude (PVF) »**.

**Raison** : la Checklist Quali n'est plus qu'un renvoi vers l'extension de l'ancien outil ; la page
de relecture des resps est celle qui liste déjà les pièges par document. La grille y est
transversale (CE, BC, RM, avenants, PV) : une section à la fin, plutôt qu'un ajout dans chaque puce.
Les seuils du budget (frais, éco-participation, JEH) et la règle de l'acompte sont déjà dans la
fiche CE : la grille y renvoie.

```markdown
---
## Avant envoi : montants, JEH et dates {color="blue_bg"}
*À passer sur chaque CE, BC, RM, avenant et rectificatif, en plus des points ci-dessus.*
<callout icon="💡" color="gray_bg">
	Un document **généré par ETIC Docs** écrit seul les montants en chiffres et en lettres, la TVA, le TTC, l'acompte et le solde, les numéros de phase et la phrase de recette. Les points marqués ✍️ ne se vérifient que sur un document **fait ou retouché à la main**.
</callout>
1. ✍️ **Chiffres** : `2 870,00 €`, `31,3 %`, avec une espace avant "€" et "%". Jamais `2870.0` ni `31.3`.
2. ✍️ **Lettres** :
	- les centimes s'écrivent "et soixante centimes" pour ,60 et "et six centimes" pour ,06, jamais "virgule six" ;
	- le trait d'union va entre tous les éléments du nombre ("quatre-vingt-dix-neuf") ;
	- chaque montant en lettres correspond à son montant en chiffres (voir la règle du chiffre-lettre dans la <mention-page url="https://app.notion.com/p/55e57fbea9164eb491bdfea0d54eba4b"/>, Budget > Modalités de paiement).
3. **JEH et factures** :
	- **PC** : "2 factures" (acompte, solde) ou "1 facture" (solde), **jamais de facture intermédiaire** ;
	- **CE et BC** : acompte + solde = total HT ; une facture intermédiaire ajoutée à la main entre dans la somme, et suppose un livrable intermédiaire et son PVFR ;
	- l'acompte n'indique aucun JEH ; les JEH des factures font, au total, les JEH facturés de la CE ou du BC (phases ni offertes ni optionnelles).
4. **Dates** :
	- la livraison de chaque livrable tombe après la fin de la phase qui le produit ;
	- le livrable final est remis au plus tard à la fin de l'étude ;
	- dans le RM et ses avenants, aucune fin de phase ne dépasse la fin d'étude du contrat client ;
	- la même date de fin figure dans le BC, son rectificatif et l'avenant au RM.
5. ✍️ **Phases** : vue d'ensemble, détail, budget et échéancier ont les mêmes numéros, dans le même ordre ; la phrase de recette ne suit que les phases qui livrent et cite la bonne phase.
6. **Identité du document** : un rectificatif ou un avenant le dit en couverture, avec sa référence et la mention "annule et remplace". Références : `3732/CE`, `3732/CE/AV1`, `3732/CE/RU` (une rupture n'a pas de numéro), `3732/RM2/AV1` ; sous une CC, `3985/BC1`, `3985/BC1/AV1`, `3985/BC1/RE1`, `3985/BC1/RM1`.
7. **Rien de surligné ni de vide** à l'envoi : nombre de pages, "Format :", motif d'avenant.
8. **Guillemets droits** partout ("…"), y compris dans ce que tu as retouché à la main.
9. **Règles internes** : rétribution de l'intervenant (50, 55 ou 60 %), frais de gestion, éco-participation et prix du JEH dans les bornes de la fiche CE (Budget et modalités de paiement).
```

### 4.B Complément dans la fiche CE

**Page** : [CE | Convention d'étude](https://app.notion.com/p/55e57fbea9164eb491bdfea0d54eba4b),
toggle **« Budget et modalités de paiement » > « Modalités de paiement »**, liste « Règles générales
sur les factures » : ajouter une puce après « Un contrat avec un montant chiffre-lettre ne
correspondant pas n'a aucune valeur légale… ».

**Raison** : la règle existe, mais ne dit pas que la génération s'en charge ; sans cette ligne, on
continue de recopier les montants à la main avec le site de conversion.

```markdown
		- Généré par ETIC Docs, le document écrit seul les montants en lettres (acompte, solde, TVA, TTC) : ne les retape pas. Le site de conversion ne sert que pour un document fait ou retouché à la main.
```

### 4.C Lien depuis la Checklist Quali

**Page** : [Checklist Quali](https://app.notion.com/p/fb359598438647aca485f2ede0c57610), après la
première ligne (« Sur chaque document que tu vas rédiger… »).

**Raison** : les fiches PC, CE, BC, CC et avenants renvoient toutes vers cette page (« Pense à
utiliser la Checklist Quali ») ; un lien y mène à la grille sans la dupliquer.

```markdown
<callout icon="📌" color="green_bg">
	Avant d'envoyer un document en relecture, passe aussi la grille **"Avant envoi : montants, JEH et dates"** de <mention-page url="https://app.notion.com/p/2f8aea89befc4a29a692031bf653dfae"/>.
</callout>
```
