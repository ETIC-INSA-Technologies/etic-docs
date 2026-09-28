"""Typographie française des valeurs affichées ou imprimées — une seule écriture par forme.

Deux services rendent des montants en euros : `services/resolution_balises.py`, qui remplit les
balises d'un document contractuel (GEN-02), et `services/redaction_incoherences.py`, qui rédige
les écrans de comparaison ETIC Docs / HubSpot. Le même montant doit s'y lire **exactement**
pareil : une convention d'étude et l'écran qui la contredit ne peuvent pas écrire le prix de deux
façons.

Le module vit dans `core` parce que `core` ne dépend d'aucun service : c'est le seul endroit d'où
les deux services peuvent lire la même fonction sans import croisé.

**Ce qui n'est pas ici** : le rendu des nombres nus. Les deux services n'en attendent pas la même
chose — un écran d'incohérence écrit `4` là où un document écrit `4,00` —, et les unifier
changerait le texte de documents déjà générés.
"""

from __future__ import annotations

from typing import Final

#: Séparateur des milliers : espace fine insécable (U+202F), comme l'usage typographique français.
FINE_INSECABLE: Final[str] = " "

#: Espace insécable (U+00A0) avant un symbole ou une unité : `1 800,00 €` et `4 JEH` ne se
#: coupent pas en fin de ligne.
INSECABLE: Final[str] = " "

#: Symbole monétaire de l'euro, précédé de son insécable : la forme française met le symbole
#: **après** le montant, contrairement à l'anglaise.
SYMBOLE_EURO: Final[str] = "€"


def nombre_francais(valeur: float, *, decimales: int) -> str:
    """`1800.0` → `1 800,00` : virgule décimale, milliers séparés d'une fine insécable."""
    brut = f"{valeur:,.{decimales}f}"
    return brut.replace(",", FINE_INSECABLE).replace(".", ",")


def montant_francais(valeur: float) -> str:
    """Montant en euros lisible : `1 800,00 €` — deux décimales, toujours.

    Les centimes sont écrits même nuls (`4,00 €`) : un prix contractuel s'écrit au centime, et
    un montant tronqué à l'euro dans une convention se lirait comme un arrondi consenti.
    """
    return f"{nombre_francais(float(valeur), decimales=2)}{INSECABLE}{SYMBOLE_EURO}"
