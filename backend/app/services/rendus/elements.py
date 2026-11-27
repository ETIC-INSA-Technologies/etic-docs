"""Texte des éléments d'une liste, tel que les rendus le reçoivent (GEN-09, GEN-04).

Un rendu reproduit un modèle — ligne de tableau, carte, diapositive — pour chaque élément d'une
liste (`phases`, `livrables`, `elements_client`, `intervenants`), et remplit chaque copie avec
les **balises d'élément** du modèle (`{{livrable.nom}}`). Il ne sait pas d'où viennent ces
textes : il les demande à un `FournisseurElements`, que la résolution des balises implémente
(`services/resolution_balises.py`) avec les formats de GEN-02.

Module **sans dépendance** : la résolution l'importe pour lever `ElementManquantError`, et les
rendus pour typer leur fournisseur ; l'inverse ferait un import circulaire.
"""

from __future__ import annotations

from typing import Protocol


class ElementManquantError(LookupError):
    """La valeur d'un élément, ou une liste entière, manque : refus de la génération (GEN-04).

    `manquante` est une `resolution_balises.DonneeManquante` — sa balise, sa provenance et
    l'endroit où corriger —, que la génération rend telle quelle à l'utilisateur. Typée
    `object` ici pour garder ce module sans dépendance.
    """

    def __init__(self, manquante: object) -> None:
        super().__init__(getattr(manquante, "cle", str(manquante)))
        self.manquante = manquante


class FournisseurElements(Protocol):
    """Ce qu'un rendu demande des listes de l'étude.

    - `nombre(liste)` : éléments de la liste, `0` pour une liste vide — refuser une liste vide
      ou retirer son bloc (GEN-14) se décide chez l'appelant. Lève `ElementManquantError` si la
      liste ne peut pas être lue ;
    - `texte(liste, index, champ)` : texte imprimé du champ de l'élément de rang `index` (base
      0), au format de sa source. Lève `ElementManquantError` pour une valeur requise absente,
      `IndexError` hors de `[0, nombre)` — une faute de l'appelant, pas une donnée manquante ;
    - `nombre_champ(liste, index, champ)` : éléments du champ liste d'un élément (les livrables
      d'une phase, `phase.livrables`), `0` pour une liste vide — ce qu'une condition évaluée
      pour chaque élément compte (GEN-14). Mêmes erreurs que `texte` ;
    - `liste_vide(liste)` : une liste vide qu'aucun bloc conditionnel n'encadre — lève
      `ElementManquantError`, ou, en mode `tolerant`, relève la donnée manquante et rend la
      main : l'appelant laisse alors le modèle de la liste tel quel ;
    - `tolerant` : génération forcée (GEN-21). `texte` rend alors la balise d'élément au lieu
      de lever, et les exécuteurs gardent le bloc d'une condition qui ne se décide pas ;
    - `optionnel(liste, index)` : l'élément est-il optionnel ? Une phase optionnelle (GEN-16)
      prend le style « option » d'une grille ou d'un échéancier (GEN-11, GEN-13) ; aucun
      élément d'une autre liste ne l'est. Ce n'est pas un champ imprimé : aucune balise ne le
      lit.
    """

    def nombre(self, liste: str) -> int: ...

    def texte(self, liste: str, index: int, champ: str) -> str: ...

    def nombre_champ(self, liste: str, index: int, champ: str) -> int: ...

    def liste_vide(self, liste: str) -> None: ...

    @property
    def tolerant(self) -> bool: ...

    def optionnel(self, liste: str, index: int) -> bool: ...
