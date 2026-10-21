"""Taux : une **fraction** en base, un **pourcentage** à l'écran — une seule conversion.

Le JSON d'étude porte un taux de rétribution en fraction (`0.55`, §5.4.5) ; la fenêtre
« Rétribution », le journal d'audit et les documents l'écrivent en pourcentage entier (`55`).
La conversion vivait en trois endroits (la fenêtre, le journal, la résolution des balises) :
un arrondi qui divergerait ferait lire 55 % dans la fenêtre et 56 % dans le récapitulatif de
mission. Elle vit ici, dans `core`, que les services importent sans cycle.

L'arrondi est celui de `round()` : la fenêtre se règle par pas de 1 %, et un taux corrigé à la
main dans le JSON (MET-17) peut porter une fraction plus fine. C'est l'affichage qui arrondit,
jamais le JSON — la valeur persistée reste celle qui a été écrite.
"""

from __future__ import annotations


def en_pourcent(fraction: float) -> int:
    """Fraction du JSON (`0.55`) → pourcentage entier (`55`)."""
    return round(fraction * 100)


def en_fraction(pourcent: float) -> float:
    """Pourcentage de la fenêtre (`55`) → fraction du JSON (`0.55`)."""
    return pourcent / 100
