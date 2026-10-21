"""Géométrie des rendus de la génération composée (cahier §5.7).

Quatre modules lisent et exécutent ; les autres planifient :

| Module | Rôle |
|---|---|
| `marqueurs` | repère les rendus d'un template et le contrôle (GEN-09, guide des marqueurs) |
| `elements` | `FournisseurElements` : le texte des éléments des listes, que la résolution sert |
| `executeur_docs` | rendus d'un Google Docs → requêtes `batchUpdate` (GEN-10, GEN-14) |
| `executeur_slides` | rendus d'un Google Slides → requêtes `batchUpdate` (GEN-10 à GEN-15) |

« Le template porte le style et les variantes, le code porte la géométrie. » Chaque module de ce
paquet est un **planificateur pur** : des dataclasses figées en entrée, des dataclasses figées en
sortie, ni base, ni appel Google, ni syntaxe de template. Il calcule combien d'éléments vont sur
quelle diapositive, quelle variante retenir, quelle taille de texte, quelle échelle de temps —
jamais une couleur, une police ou un identifiant d'objet Google, qui restent au template et à
l'exécuteur.

| Module | Rendu |
|---|---|
| `tableau` | tableau à lignes répétées (GEN-10) |
| `grille` | grille de cartes paginée (GEN-11) |
| `diapositive` | diapositive répétée et taille du texte (GEN-12) |
| `echeancier` | échéancier, recettes et jalons (GEN-13, §15.18) |
| `conditions` | catalogue des conditions de bloc, décision par élément (GEN-14) |
| `texte_conditionnel` | blocs `{{#if}}…{{/if}}` du texte d'un modèle : ce qui part (GEN-14) |
| `sommaire` | sommaire et pagination après composition (GEN-15) |

**Unité** : toute longueur est en **points typographiques** (`float`). C'est l'unité que l'API
Docs emploie, et celle que l'API Slides accepte en écriture (`Dimension.unit = "PT"`) ; Slides
rend en revanche les tailles et positions de `presentations.get` en EMU, d'où les conversions
de `commun` (1 pt = 12 700 EMU). Les durées sont en **semaines** comptées depuis la signature.
"""
